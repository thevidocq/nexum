"""System status of a tenant: the whole Nexum stack as it serves the tenant (GET /api/v1/status).

Platform services (API, workers, scheduler, database, Redis, job queue), the AI services the tenant's settings use
(every model in use, by default, for the verdict check or for an organization, and Mentis), the integrations, and
the processing (investigations, grouping into cases, updates to the sources, playbooks, quarantine). Sources are
read by the page from /connectors. Nothing here names another tenant or carries a secret.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import providers, turns
from app.ai import settings as ai_settings
from app.ai.usage import NOT_COUNTED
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

LAST_SEEN = timedelta(days=30)  # how far back the last answer and last error of a service are looked for

# A service that answers again is operational once it has had no error for this long; the errors of the day stay counted.
RECOVERED_AFTER = timedelta(hours=1)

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
    ai, tokens = await _ai(db, tenant_id, scope, now, since)
    integrations = await _integrations(db, tenant_id, scope, now, since)
    pipeline = await _pipeline(db, tenant_id, scope, now, since)
    sources = (await db.execute(select(ConnectorState.health, func.count())
                                .select_from(Connector).outerjoin(ConnectorState)
                                .where(Connector.tenant_id == tenant_id, Connector.enabled.is_(True),
                                       Connector.organization_id.in_(select(Organization.id).where(Organization.active.is_(True))),
                                       *_in(Connector.organization_id, scope))
                                .group_by(ConnectorState.health))).all()
    if any(c["status"] != "ok" for c in platform):
        overall = "failing"
    elif (any(s["status"] not in ("ok", "idle", "off") for s in ai + integrations)
          # work waiting too long degrades the stack; failures alone mark their own row (shown there)
          or any(p.pop("_late") for p in pipeline)
          or any(h in ("degraded", "failing") and n for h, n in sources)):
        overall = "degraded"
    else:
        overall = "ok"
    for p in pipeline:
        p.pop("_late", None)
    return {"generated_at": now, "overall": overall, "platform": platform, "ai": ai, "tokens": tokens,
            "integrations": integrations, "pipeline": pipeline}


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


def _service_state(requests: int, now: datetime, last_ok: datetime | None, last_error: datetime | None) -> str:
    if not requests:
        return "idle"
    if last_error and (last_ok is None or last_error > last_ok):
        return "failing"  # its latest request failed
    return "errors" if last_error and now - last_error < RECOVERED_AFTER else "ok"


async def _ai(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None, now: datetime,
              since: datetime) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Every model in use (by default, for the verdict check, for an organization, at its level) and Mentis; usage
    limited to the user's organizations. Returns the rows and the tenant's tokens today against its daily limit
    (the limit applies to all models together)."""
    organizations = (await db.execute(select(Organization.id, Organization.name).where(
        Organization.tenant_id == tenant_id, Organization.active.is_(True), *_in(Organization.id, scope))
        .order_by(Organization.name))).all()
    conf, by_organization = await ai_settings.resolve_organizations(db, tenant_id, [o.id for o in organizations])
    uses: dict[str, list[str]] = {}  # provider id -> what it is used for

    def use(pid: Any, what: str) -> None:
        if pid and what not in uses.setdefault(str(pid), []):
            uses[str(pid)].append(what)

    default = conf.values["provider"]["provider_id"]
    use(default, "default")
    check = conf.values["verdict_check"]
    if check["mode"] != "off":
        use(check["provider_id"] or default, "verdict_check")
    automatic = conf.values["automatic"]["enabled"]
    for org_id, org_name in organizations:
        oc = by_organization[org_id]
        automatic = automatic or oc.values["automatic"]["enabled"]
        if oc.values["data"]["exclude_llm"]:
            continue
        pid = oc.values["provider"]["provider_id"]
        if pid and str(pid) != str(default):
            use(pid, f"organization:{org_name}")
        oc_check = oc.values["verdict_check"]
        if oc_check["mode"] != "off" and oc_check["provider_id"] and \
                str(oc_check["provider_id"]) != str(check["provider_id"] or default):
            use(oc_check["provider_id"], f"organization:{org_name}")

    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    ok = AiRequest.outcome == "succeeded"
    mine = [AiRequest.tenant_id == tenant_id, *_in(AiRequest.organization_id, scope)]
    rows = (await db.execute(
        select(AiRequest.service, AiRequest.provider_id, func.count(), func.count().filter(~ok),
               func.percentile_cont(0.95).within_group(AiRequest.duration_ms),
               func.coalesce(func.sum(AiRequest.input_tokens + AiRequest.output_tokens)
                             .filter(AiRequest.created_at >= day_start), 0))
        .where(*mine, AiRequest.created_at >= since)
        .group_by(AiRequest.service, AiRequest.provider_id))).all()
    stats = {(s, str(p) if p else ""): (n, e, p95, tok) for s, p, n, e, p95, tok in rows}
    lasts = (await db.execute(
        select(AiRequest.service, AiRequest.provider_id, func.max(AiRequest.created_at).filter(ok),
               func.max(AiRequest.created_at).filter(~ok))
        .where(*mine, AiRequest.created_at >= now - LAST_SEEN)
        .group_by(AiRequest.service, AiRequest.provider_id))).all()
    last = {(s, str(p) if p else ""): (lo, le, p) for s, p, lo, le in lasts}
    codes = {}
    for (service, key), (_, le, pid) in last.items():
        if le:
            codes[(service, key)] = await db.scalar(select(AiRequest.error_code).where(
                *mine, AiRequest.service == service, ~ok, AiRequest.created_at == le,
                AiRequest.provider_id.is_(None) if pid is None else AiRequest.provider_id == pid).limit(1))
    # The daily limit is the tenant's, for all models together (as check_limits counts it).
    tokens_today = int(await db.scalar(select(func.coalesce(func.sum(
        AiRequest.input_tokens + AiRequest.output_tokens), 0)).where(
        AiRequest.tenant_id == tenant_id, AiRequest.service == "llm", AiRequest.created_at >= day_start)) or 0)

    out: list[dict[str, Any]] = []
    if not uses:
        # No model set: a fault only if something needs one (automatic investigations); otherwise not in use.
        out.append(_row("llm:", "llm", ["default"], "", "unconfigured" if automatic else "off", None, None, None,
                        (0, 0, None, 0)))
    for pid, what in uses.items():
        acc = await providers.access(db, tenant_id, pid)
        n, e, p95, tok = stats.get(("llm", pid), (0, 0, None, 0))
        lo, le, _ = last.get(("llm", pid), (None, None, None))
        state = "unconfigured" if acc is None else _service_state(n, now, lo, le)  # set but gone or disabled
        label = f"{acc.name} · {acc.model}" if acc else ""
        out.append(_row(f"llm:{pid}", "llm", what, label, state, lo, le, codes.get(("llm", pid)), (n, e, p95, tok)))
    url = conf.values["mentis"]["url"]
    if url:
        n, e, p95, _ = stats.get(("mentis", ""), (0, 0, None, 0))
        lo, le, _ = last.get(("mentis", ""), (None, None, None))
        out.append(_row("mentis:", "mentis", ["knowledge"], url, _service_state(n, now, lo, le), lo, le,
                        codes.get(("mentis", "")), (n, e, p95, 0)))
    return out, {"today": tokens_today, "limit": conf.values["limits"]["tokens_per_day"]}


def _row(key: str, kind: str, uses: list[str], label: str, status: str, last_ok: datetime | None,
         last_error: datetime | None, code: str | None, stats: tuple) -> dict[str, Any]:
    n, e, p95, tok = stats
    return {"key": key, "kind": kind, "uses": uses, "label": label, "status": status, "last_ok_at": last_ok,
            "last_error_at": last_error, "last_error_code": code, "requests_24h": n, "errors_24h": e,
            "p95_ms": round(p95) if p95 is not None else None, "tokens_today": int(tok)}


async def _integrations(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None,
                        now: datetime, since: datetime) -> list[dict[str, Any]]:
    """Each enabled integration, by its latest answer: a read or a test (app/integrations/health.py), or a playbook run.
    The counts are of the playbook runs, what Nexum changes through it."""
    rows = (await db.execute(select(Integration, Organization.name).join(Organization)
                             .where(Integration.tenant_id == tenant_id, Integration.enabled.is_(True),
                                    *_in(Integration.organization_id, scope))
                             .order_by(Organization.name, Integration.name))).all()
    ids = [inst.id for inst, _ in rows]
    sent, dead = OutboxItem.status == "sent", OutboxItem.status == "dead"
    stats = {r[0]: r[1:] for r in (await db.execute(
        select(OutboxItem.integration_id, func.count().filter(sent, OutboxItem.sent_at >= since),
               func.count().filter(dead, OutboxItem.failed_at >= since),
               func.max(OutboxItem.sent_at), func.max(OutboxItem.failed_at).filter(dead))
        .where(OutboxItem.integration_id.in_(ids)).group_by(OutboxItem.integration_id))).all()} if ids else {}
    out = []
    for inst, org_name in rows:
        n_sent, n_dead, last_sent, last_dead = stats.get(inst.id, (0, 0, None, None))
        code = None
        if last_dead:
            code = await db.scalar(select(OutboxItem.last_error_code).where(
                OutboxItem.integration_id == inst.id, OutboxItem.status == "dead")
                .order_by(OutboxItem.failed_at.desc().nulls_last()).limit(1))
        if inst.last_error_at and (last_dead is None or inst.last_error_at > last_dead):
            code = inst.last_error_code
        last_ok = max([x for x in (last_sent, inst.last_ok_at) if x], default=None)
        last_error = max([x for x in (last_dead, inst.last_error_at) if x], default=None)
        state = _service_state(1 if last_ok or last_error else 0, now, last_ok, last_error)
        plugin = integration_registry.get(inst.plugin)
        out.append({"id": inst.id, "name": inst.name, "organization": {"id": inst.organization_id, "name": org_name},
                    "plugin_label": plugin.manifest.label if plugin else inst.plugin, "status": state,
                    "last_action_at": max([x for x in (last_ok, last_error) if x], default=None),
                    "sent_24h": n_sent, "failed_24h": n_dead, "last_error_code": code if state != "ok" else None})
    return out


def _activity(name: str, now: datetime, oldest: datetime | None, failed: int, moving: bool = False,
              **values: Any) -> dict[str, Any]:
    """failing / degraded when its work waits too long (that degrades the stack); degraded when something failed
    in 24 h (shown on its own row only). `moving`: a long queue that goes on is not late."""
    degraded_after, failing_after = WAIT_LIMITS.get(name, (None, None))
    waited = now - oldest if oldest and not moving else None
    if waited and failing_after and waited > failing_after:
        state, late = "failing", True
    elif waited and degraded_after and waited > degraded_after:
        state, late = "degraded", True
    else:
        state, late = ("degraded" if failed else "ok"), False
    return {"name": name, "status": state, "_late": late, "failed_24h": failed, "oldest_at": oldest, **values}


async def _pipeline(db: AsyncSession, tenant_id: uuid.UUID, scope: frozenset[uuid.UUID] | None, now: datetime,
                    since: datetime) -> list[dict[str, Any]]:
    recent = now - timedelta(days=7)  # 'last completed' is looked for in the last week
    out = []
    queued, running, failed, last, oldest = (await db.execute(
        select(func.count().filter(AiRun.status == "queued"), func.count().filter(AiRun.status == "running"),
               func.count().filter(AiRun.status == "failed", AiRun.finished_at >= since,
                                   or_(AiRun.error_code.is_(None), AiRun.error_code.not_in(NOT_COUNTED))),
               func.max(AiRun.finished_at).filter(AiRun.finished_at >= recent),
               # A case's investigation that waits for those of its alarms is not late, nor is what waits for its
               # organization to be turned on again.
               func.min(func.greatest(AiRun.created_at, AiRun.not_before)).filter(
                   AiRun.status == "queued", func.coalesce(AiRun.case_analyses, 0) == 0,
                   or_(AiRun.not_before.is_(None), AiRun.not_before <= now),  # nor what waits for room in the limits
                   or_(~turns.on_its_own(), AiRun.organization_id.in_(
                       select(Organization.id).where(Organization.active.is_(True))))))
        .where(AiRun.tenant_id == tenant_id, *_in(AiRun.organization_id, scope),
               or_(AiRun.status.in_(("queued", "running")), AiRun.finished_at >= recent)))).one()
    out.append(_activity("analyses", now, oldest, failed, moving=running > 0, waiting=queued, running=running, last_at=last))

    pending, oldest, last = (await db.execute(
        select(func.count().filter(Alarm.grouping_checked_at.is_(None)),
               func.min(Alarm.created_at).filter(Alarm.grouping_checked_at.is_(None)),
               func.max(Alarm.grouping_checked_at))
        .where(Alarm.tenant_id == tenant_id, Alarm.created_at >= recent, *_in(Alarm.organization_id, scope)))).one()
    out.append(_activity("grouping", now, oldest, 0, waiting=pending, running=None, last_at=last))

    for name, kind in (("source_updates", "source_update"), ("playbooks", "playbook_run")):
        # Waiting is counted from when the item became due (a resent item is due again now), failures by when
        # they went to the dead letter.
        waiting, sending, dead, last, oldest = (await db.execute(
            select(func.count().filter(OutboxItem.status == "pending"),
                   func.count().filter(OutboxItem.status == "sending"),
                   func.count().filter(OutboxItem.status == "dead", OutboxItem.failed_at >= since),
                   func.max(OutboxItem.sent_at).filter(OutboxItem.sent_at >= recent),
                   func.min(OutboxItem.next_attempt_at).filter(OutboxItem.status.in_(("pending", "sending")),
                                                               OutboxItem.next_attempt_at <= now))
            .where(OutboxItem.tenant_id == tenant_id, OutboxItem.kind == kind,
                   *([] if scope is None else [OutboxItem.alarm_id.in_(
                       select(Alarm.id).where(Alarm.organization_id.in_(list(scope))))])))).one()
        out.append(_activity(name, now, oldest, dead, waiting=waiting, running=sending, last_at=last))

    new, last = (await db.execute(
        select(func.count().filter(IngestQuarantine.ts >= since), func.max(IngestQuarantine.last_seen_at))
        .where(IngestQuarantine.tenant_id == tenant_id,
               *([] if scope is None else [IngestQuarantine.connector_id.in_(
                   select(Connector.id).where(Connector.organization_id.in_(list(scope))))])))).one()
    out.append(_activity("quarantine", now, None, new, waiting=0, running=None, last_at=last))
    return out
