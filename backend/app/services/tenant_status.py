"""System status of a tenant: the whole Nexum stack as it serves the tenant (GET /api/v1/status).

Platform services (API, workers, scheduler, database, Redis, job queue), the AI services the tenant's settings use
(every model in use, by default, for the verdict check or for an organization, and Mentis), the integrations, and
the processing (investigations, grouping into cases, updates to the sources, playbooks, quarantine). Sources are
read by the page from /connectors. Nothing here names another tenant or carries a secret.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import providers
from app.ai import settings as ai_settings
from app.ai.engine import NOT_COUNTED
from app.core.config import get_settings
from app.core.db import session_scope
from app.integrations import registry as integration_registry
from app.models import (
    AiRequest,
    AiRun,
    Alarm,
    Connector,
    ConnectorState,
    IngestQuarantine,
    Integration,
    Organization,
    OutboxItem,
)
from app.services import system_status

# How long work may wait before its activity is degraded, then failing.
WAIT_LIMITS = {
    "analyses": (timedelta(minutes=10), timedelta(minutes=60)),
    "grouping": (timedelta(minutes=5), timedelta(minutes=30)),
    "source_updates": (timedelta(minutes=30), timedelta(hours=2)),
    "playbooks": (timedelta(minutes=10), timedelta(hours=1)),
}


async def tenant_status(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None) -> dict[str, Any]:
    """`db` is the request's tenant session; `scope`: the organizations the user sees (None: all of the tenant). What
    belongs to an organization (its model, integrations, work) is limited to the scope."""
    now = datetime.now(UTC)
    since = now - timedelta(hours=24)
    platform = await _platform()
    ai = await _ai(db, tenant_id, scope, now, since)
    integrations = await _integrations(db, tenant_id, scope, since)
    pipeline = await _pipeline(db, tenant_id, scope, now, since)
    sources = (await db.execute(select(ConnectorState.health, func.count())
                                .select_from(Connector).outerjoin(ConnectorState)
                                .where(Connector.tenant_id == tenant_id, Connector.enabled.is_(True),
                                       *_in(Connector.organization_id, scope))
                                .group_by(ConnectorState.health))).all()
    if any(c["status"] != "ok" for c in platform):
        overall = "failing"
    elif (any(s["status"] not in ("ok", "idle") for s in ai + integrations)
          or any(p["status"] != "ok" for p in pipeline)
          or any(h in ("degraded", "failing") and n for h, n in sources)):
        overall = "degraded"
    else:
        overall = "ok"
    return {"generated_at": now, "overall": overall, "platform": platform, "ai": ai, "integrations": integrations,
            "pipeline": pipeline}


async def _platform() -> list[dict[str, Any]]:
    """The platform's components, without instance names (those are the super admin's)."""
    async with session_scope("platform") as pdb:
        p = await system_status.platform_status(pdb, with_tenants=False)
    by = {c["name"]: c for c in p["components"]}
    out: list[dict[str, Any]] = [{"name": "api", "status": "ok", "detail": get_settings().version}]
    for name in ("worker", "scheduler"):
        c = by.get(name, {"status": "failing", "detail": "0"})
        out.append({"name": name, "status": c["status"], "count": int(c["detail"] or 0)})
    db = by["database"]
    out.append({"name": "database", "status": db["status"], "detail": db["detail"]})
    redis = by["redis"]
    out.append({"name": "redis", "status": redis["status"], "detail": redis["detail"]})
    jobs = p["jobs"]
    out.append({"name": "queue", "status": "ok" if jobs["queued"] is not None else "failing",
                "queued": jobs["queued"], "pending": jobs["pending"]})
    return out


def _in(column: Any, scope: frozenset[uuid.UUID] | None) -> list[Any]:
    return [] if scope is None else [column.in_(list(scope))]


def _service_state(requests: int, errors: int, last_ok: datetime | None, last_error: datetime | None) -> str:
    if not requests:
        return "idle"
    if last_error and (last_ok is None or last_error > last_ok):
        return "failing"  # its latest request failed
    return "errors" if errors else "ok"


async def _ai(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None, now: datetime,
              since: datetime) -> list[dict[str, Any]]:
    conf = await ai_settings.resolve(db, tenant_id)
    uses: dict[str, list[str]] = {}  # provider id -> what it is used for

    def use(pid: Any, what: str) -> None:
        if pid and what not in uses.setdefault(str(pid), []):
            uses[str(pid)].append(what)

    default = conf.values["provider"]["provider_id"]
    use(default, "default")
    check = conf.values["verdict_check"]
    if check["mode"] != "off":
        use(check["provider_id"] or default, "verdict_check")
    for org_id, org_name in (await db.execute(select(Organization.id, Organization.name).where(
            Organization.tenant_id == tenant_id, Organization.active.is_(True), *_in(Organization.id, scope))
            .order_by(Organization.name))).all():
        oc = await ai_settings.resolve(db, tenant_id, org_id)
        pid = oc.values["provider"]["provider_id"]
        if pid and str(pid) != str(default) and not oc.values["data"]["exclude_llm"]:
            use(pid, f"organization:{org_name}")

    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    ok = AiRequest.outcome == "succeeded"
    rows = (await db.execute(
        select(AiRequest.service, AiRequest.provider_id, func.count(), func.count().filter(~ok),
               func.percentile_cont(0.95).within_group(AiRequest.duration_ms),
               func.coalesce(func.sum(AiRequest.input_tokens + AiRequest.output_tokens)
                             .filter(AiRequest.created_at >= day_start), 0))
        .where(AiRequest.tenant_id == tenant_id, AiRequest.created_at >= since)
        .group_by(AiRequest.service, AiRequest.provider_id))).all()
    stats = {(s, str(p) if p else ""): (n, e, p95, tok) for s, p, n, e, p95, tok in rows}
    lasts = (await db.execute(
        select(AiRequest.service, AiRequest.provider_id, func.max(AiRequest.created_at).filter(ok),
               func.max(AiRequest.created_at).filter(~ok))
        .where(AiRequest.tenant_id == tenant_id).group_by(AiRequest.service, AiRequest.provider_id))).all()
    last = {(s, str(p) if p else ""): (lo, le) for s, p, lo, le in lasts}
    codes = {}
    for service, pid, at in [(s, p, le) for (s, p), (_, le) in last.items() if le]:
        codes[(service, pid)] = await db.scalar(select(AiRequest.error_code).where(
            AiRequest.tenant_id == tenant_id, AiRequest.service == service, AiRequest.created_at == at).limit(1))
    tokens_limit = conf.values["limits"]["tokens_per_day"]

    out: list[dict[str, Any]] = []
    if not uses:
        out.append(_row("llm:", "llm", ["default"], "", "unconfigured", None, None, None, (0, 0, None, 0), tokens_limit))
    for pid, what in uses.items():
        acc = await providers.access(db, tenant_id, pid)
        n, e, p95, tok = stats.get(("llm", pid), (0, 0, None, 0))
        lo, le = last.get(("llm", pid), (None, None))
        state = "unconfigured" if acc is None else _service_state(n, e, lo, le)
        label = f"{acc.name} · {acc.model}" if acc else ""
        out.append(_row(f"llm:{pid}", "llm", what, label, state, lo, le, codes.get(("llm", pid)),
                        (n, e, p95, tok), tokens_limit))
    url = conf.values["mentis"]["url"]
    if url or ("mentis", "") in stats:
        n, e, p95, _ = stats.get(("mentis", ""), (0, 0, None, 0))
        lo, le = last.get(("mentis", ""), (None, None))
        state = _service_state(n, e, lo, le) if url else "unconfigured"
        out.append(_row("mentis:", "mentis", ["knowledge"], url or "", state, lo, le, codes.get(("mentis", "")),
                        (n, e, p95, 0), None))
    return out


def _row(key: str, kind: str, uses: list[str], label: str, status: str, last_ok: datetime | None,
         last_error: datetime | None, code: str | None, stats: tuple, tokens_limit: int | None) -> dict[str, Any]:
    n, e, p95, tok = stats
    return {"key": key, "kind": kind, "uses": uses, "label": label, "status": status, "last_ok_at": last_ok,
            "last_error_at": last_error, "last_error_code": code, "requests_24h": n, "errors_24h": e,
            "p95_ms": round(p95) if p95 is not None else None, "tokens_today": int(tok),
            "tokens_limit": tokens_limit if kind == "llm" else None}


async def _integrations(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None,
                        since: datetime) -> list[dict[str, Any]]:
    """Each enabled integration, by what Nexum sent through it (its playbook runs)."""
    rows = (await db.execute(select(Integration, Organization.name).join(Organization)
                             .where(Integration.tenant_id == tenant_id, Integration.enabled.is_(True),
                                    *_in(Integration.organization_id, scope))
                             .order_by(Organization.name, Integration.name))).all()
    out = []
    for inst, org_name in rows:
        sent = OutboxItem.status == "sent"
        dead = OutboxItem.status == "dead"
        n_sent, n_dead, last_sent, last_dead = (await db.execute(
            select(func.count().filter(sent, OutboxItem.sent_at >= since),
                   func.count().filter(dead, OutboxItem.created_at >= since),
                   func.max(OutboxItem.sent_at), func.max(OutboxItem.created_at).filter(dead))
            .where(OutboxItem.integration_id == inst.id))).one()
        code = None
        if last_dead:
            code = await db.scalar(select(OutboxItem.last_error_code).where(
                OutboxItem.integration_id == inst.id, OutboxItem.status == "dead")
                .order_by(OutboxItem.created_at.desc()).limit(1))
        if not (n_sent or n_dead):
            state = "idle"
        elif last_dead and (last_sent is None or last_dead > last_sent):
            state = "failing"
        else:
            state = "errors" if n_dead else "ok"
        plugin = integration_registry.get(inst.plugin)
        out.append({"id": inst.id, "name": inst.name, "organization": {"id": inst.organization_id, "name": org_name},
                    "plugin_label": plugin.manifest.label if plugin else inst.plugin, "status": state,
                    "last_action_at": max([x for x in (last_sent, last_dead) if x], default=None),
                    "sent_24h": n_sent, "failed_24h": n_dead, "last_error_code": code if state != "ok" else None})
    return out


def _waiting_state(name: str, now: datetime, oldest: datetime | None, failed: int) -> str:
    degraded_after, failing_after = WAIT_LIMITS[name]
    if oldest and now - oldest > failing_after:
        return "failing"
    if failed or (oldest and now - oldest > degraded_after):
        return "degraded"
    return "ok"


async def _pipeline(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None, now: datetime,
                    since: datetime) -> list[dict[str, Any]]:
    out = []
    queued, running, failed, last, oldest = (await db.execute(
        select(func.count().filter(AiRun.status == "queued"), func.count().filter(AiRun.status == "running"),
               func.count().filter(AiRun.status == "failed", AiRun.finished_at >= since,
                                   AiRun.error_code.not_in(NOT_COUNTED)),
               func.max(AiRun.finished_at), func.min(AiRun.created_at).filter(AiRun.status == "queued"))
        .where(AiRun.tenant_id == tenant_id, *_in(AiRun.organization_id, scope)))).one()
    out.append({"name": "analyses", "status": _waiting_state("analyses", now, oldest, failed), "waiting": queued,
                "running": running, "failed_24h": failed, "last_at": last, "oldest_at": oldest})

    pending, oldest, last = (await db.execute(
        select(func.count().filter(Alarm.grouping_checked_at.is_(None)),
               func.min(Alarm.created_at).filter(Alarm.grouping_checked_at.is_(None)),
               func.max(Alarm.grouping_checked_at))
        .where(Alarm.tenant_id == tenant_id, Alarm.created_at >= now - timedelta(days=7),
               *_in(Alarm.organization_id, scope)))).one()
    out.append({"name": "grouping", "status": _waiting_state("grouping", now, oldest, 0), "waiting": pending,
                "running": None, "failed_24h": 0, "last_at": last, "oldest_at": oldest})

    for name, kind in (("source_updates", "source_update"), ("playbooks", "playbook_run")):
        waiting, sending, dead, last, oldest = (await db.execute(
            select(func.count().filter(OutboxItem.status == "pending"),
                   func.count().filter(OutboxItem.status == "sending"),
                   func.count().filter(OutboxItem.status == "dead", OutboxItem.created_at >= since),
                   func.max(OutboxItem.sent_at),
                   func.min(OutboxItem.created_at).filter(OutboxItem.status.in_(("pending", "sending"))))
            .where(OutboxItem.tenant_id == tenant_id, OutboxItem.kind == kind,
                   *([] if scope is None else [OutboxItem.alarm_id.in_(
                       select(Alarm.id).where(Alarm.organization_id.in_(list(scope))))])))).one()
        out.append({"name": name, "status": _waiting_state(name, now, oldest, dead), "waiting": waiting,
                    "running": sending, "failed_24h": dead, "last_at": last, "oldest_at": oldest})

    new, last = (await db.execute(
        select(func.count().filter(IngestQuarantine.ts >= since), func.max(IngestQuarantine.last_seen_at))
        .where(IngestQuarantine.tenant_id == tenant_id,
               *([] if scope is None else [IngestQuarantine.connector_id.in_(
                   select(Connector.id).where(Connector.organization_id.in_(list(scope))))])))).one()
    out.append({"name": "quarantine", "status": "degraded" if new else "ok", "waiting": 0, "running": None,
                "failed_24h": new, "last_at": last, "oldest_at": None})
    return out
