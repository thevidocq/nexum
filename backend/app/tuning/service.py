"""Detection tuning proposals (docs/DESIGN.md, *Detection tuning*).

`scan` (worker, asked for by the scheduler every hour): for each organization, the rules (or the alarm title when the
source gives no rule name) whose alarms were closed as false positive at least
`min_false_positives` times in `window_days` days (organization settings, section `tuning`) get one open proposal:
what those alarms have in common (entity values present in most of them) and the exclusion to add to the rule's
query, drafted by the organization's language model when one is configured, by rules otherwise. A rule is not
proposed again while a proposal is open, nor within the window after one was decided.

An analyst accepts it (and applies it in the SIEM: Nexum does not change detection rules) or dismisses it. Confirmed
false positives also reach the investigation: `known_false_positives` gives the agent the recent ones of the rule.
"""

import asyncio
import json
import re
import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import llm, usage
from app.ai import settings as ai_settings
from app.ai.providers import access
from app.connectors import registry
from app.core.db import session_scope
from app.core.errors import Conflict, Invalid, NotFound
from app.core.logging import emit_error
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import AiRequest, Alarm, AlarmEntity, Connector, JournalEntry, Organization, TuningProposal
from app.services import audit, working
from app.services.context import Actor, system_actor

# The detection of an alarm: its rule, or its title when the source gives no rule name.
DETECTION = func.coalesce(Alarm.rule_name, Alarm.title)
MAX_ALARMS = 50
QUEUED_KEY, LOCK_KEY, QUEUED_TTL = "tuning:queued", "tuning:lock", 7200
LOCK_TTL = 180
COLUMNS = {  # field names suggested by type, per query language (the analyst adapts them to the rule's tables)
    "kql": {"account": "UserPrincipalName", "user": "UserPrincipalName", "host": "DeviceName", "device": "DeviceName",
            "ip": "IPAddress", "process": "ProcessCommandLine", "file": "FileName", "domain": "DomainName",
            "url": "Url", "mailbox": "RecipientEmailAddress"},
    "spl": {"account": "user", "user": "user", "host": "host", "device": "host", "ip": "src_ip", "process": "process",
            "file": "file_name", "domain": "domain", "url": "url", "mailbox": "recipient"},
}


def _quote(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def rules_draft(language: str | None, common: list[dict[str, Any]]) -> str:
    """A deterministic exclusion from the common values, in the rule's query language (KQL by default)."""
    lang = language if language in COLUMNS else "kql"
    by_type: dict[str, list[str]] = {}
    for c in common:
        by_type.setdefault(c["type"], []).append(c["value"])
    parts = []
    for type_, values in by_type.items():
        field = COLUMNS[lang].get(type_, type_)
        listed = ", ".join(_quote(v) for v in values[:10])
        parts.append(f"| where not({field} in~ ({listed}))" if lang == "kql" else f"NOT {field} IN ({listed})")
    return "\n".join(parts) if lang == "kql" else "| search " + " ".join(parts)


async def _common(db: AsyncSession, alarm_ids: list[uuid.UUID], share: int) -> list[dict[str, Any]]:
    """The entity values that at least `share` % of the alarms have."""
    rows = (await db.execute(select(AlarmEntity.alarm_id, AlarmEntity.type, AlarmEntity.value)
                             .where(AlarmEntity.alarm_id.in_(alarm_ids)))).all()
    seen: Counter[tuple[str, str]] = Counter()
    for key in {(r.alarm_id, r.type, r.value.lower()) for r in rows}:
        seen[(key[1], key[2])] += 1
    out = [{"type": t, "value": v, "share": round(n / len(alarm_ids), 2)}
           for (t, v), n in seen.most_common() if n * 100 >= share * len(alarm_ids)]
    return out[:8]


async def _model_draft(db: AsyncSession, tenant_id: uuid.UUID, org_id: uuid.UUID, conf, rule: str, language: str | None,
                       common: list[dict[str, Any]], samples: list[Alarm]) -> tuple[str, str] | None:
    """The model's exclusion and rationale, or None (no provider, excluded organization, failure)."""
    if conf.values["data"]["exclude_llm"] or not common:
        return None
    provider = await access(db, tenant_id, conf.values["provider"]["provider_id"])
    if provider is None or await usage.exceeded(db, tenant_id, org_id, analyses=False):
        return None
    prompt = (
        f"You tune a SIEM detection rule that produces false positives. Rule: {rule!r}. Query language: "
        f"{(language or 'kql').upper()}. These {len(samples)} recent alarms of the rule were all closed by analysts as "
        "false positives. Values present in most of them (type, value, share of alarms):\n"
        + json.dumps(common, ensure_ascii=False) + "\nSample alarm titles:\n"
        + "\n".join(f"- {a.title[:200]}" for a in samples[:8])
        + "\nWrite the narrowest exclusion clause to append to the rule's query so that these false positives stop "
        "and real attacks are still detected (never exclude a whole host or account if a narrower condition works). "
        'Answer with JSON only: {"exclusion": "<clause>", "rationale": "<two sentences: what is excluded and the '
        'residual risk>"}')
    try:
        reply = await llm.chat(provider, [{"role": "user", "content": prompt}], [])
    except llm.LlmError as exc:
        db.add(AiRequest(tenant_id=tenant_id, organization_id=org_id, service="llm", provider_id=provider.id,
                         model=provider.model, purpose="tuning", outcome="failed", error_code=exc.code))
        return None
    db.add(AiRequest(tenant_id=tenant_id, organization_id=org_id, service="llm", provider_id=provider.id,
                     model=provider.model, purpose="tuning", input_tokens=reply.input_tokens,
                     output_tokens=reply.output_tokens, duration_ms=reply.duration_ms, outcome="succeeded"))
    m = re.search(r"\{.*\}", reply.text or "", re.DOTALL)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    exclusion, rationale = str(data.get("exclusion") or "").strip(), str(data.get("rationale") or "").strip()
    return (exclusion[:2000], rationale[:1000]) if exclusion else None


async def queue_scan() -> dict[str, bool]:
    """Scheduler: one scan at a time."""
    r = get_redis()
    if not await r.set(QUEUED_KEY, "1", nx=True, ex=QUEUED_TTL):
        return {"queued": False}
    await queue.enqueue_tuning(r)
    return {"queued": True}


async def run_job() -> None:
    """Worker: a scan handed over twice is made once, and the next can be asked for when it ends."""
    r, holder = get_redis(), uuid.uuid4().hex
    if not await r.set(LOCK_KEY, holder, nx=True, ex=LOCK_TTL):
        return

    async def keep() -> None:  # short, so that a worker killed leaves no lock behind
        while True:
            await asyncio.sleep(LOCK_TTL / 3)
            try:
                if await r.get(LOCK_KEY) == holder:
                    await r.expire(LOCK_KEY, LOCK_TTL)
            except RedisError as exc:
                emit_error("system.dependency.unavailable", exc, dependency="redis")
    keeping = asyncio.create_task(keep())
    try:
        await scan()
    finally:
        keeping.cancel()
        await queue.release(r, LOCK_KEY, holder)
        await r.delete(QUEUED_KEY)


async def scan() -> dict[str, int]:
    """Create the due proposals of every tenant (a job of the worker: the scheduler has no way out to a model)."""
    since = datetime.now(UTC) - timedelta(days=180)
    async with session_scope("platform") as pdb:
        groups = (await pdb.execute(
            select(Alarm.tenant_id, Alarm.organization_id, Alarm.connector_id, DETECTION.label("rule_name"))
            .where(Alarm.outcome == "false_positive", Alarm.closed_at >= since,
                   Alarm.organization_id.in_(working.organizations()))
            .group_by(Alarm.tenant_id, Alarm.organization_id, Alarm.connector_id, DETECTION)
            .having(func.count(Alarm.id) >= 2))).all()
    created = failed = 0
    for g in groups:
        try:
            async with session_scope("tenant", g.tenant_id) as db:
                if await _propose(db, g.tenant_id, g.organization_id, g.connector_id, g.rule_name):
                    created += 1
                await db.commit()
        except Exception as exc:  # noqa: BLE001 - one rule's failure never stops the others
            failed += 1
            emit_error("tuning.run.failed", exc, organization_id=str(g.organization_id))
    return {"rules": len(groups), "created": created, "failed": failed}


async def _propose(db: AsyncSession, tenant_id: uuid.UUID, org_id: uuid.UUID, connector_id: uuid.UUID,
                   rule: str) -> bool:
    conf = await ai_settings.resolve(db, tenant_id, org_id)
    t = conf.values["tuning"]
    if not t["enabled"]:
        return False
    window = datetime.now(UTC) - timedelta(days=t["window_days"])
    recent = await db.scalar(select(func.count(TuningProposal.id)).where(
        TuningProposal.organization_id == org_id, TuningProposal.connector_id == connector_id,
        TuningProposal.rule_name == rule[:300],  # as stored: a title can be longer
        (TuningProposal.status == "open") | (TuningProposal.decided_at >= window)))
    if recent:
        return False
    closed = (Alarm.organization_id == org_id, Alarm.connector_id == connector_id, DETECTION == rule,
              Alarm.outcome == "false_positive", Alarm.closed_at >= window)
    total = await db.scalar(select(func.count(Alarm.id)).where(*closed)) or 0
    if total < t["min_false_positives"]:
        return False
    # The newest ones say what they have in common.
    alarms = list((await db.scalars(select(Alarm).where(*closed).order_by(Alarm.closed_at.desc()).limit(MAX_ALARMS))).all())
    connector = await db.get(Connector, connector_id)
    plugin = registry.get(connector.type) if connector else None
    language = plugin.capabilities.query_language if plugin else None
    common = await _common(db, [a.id for a in alarms], conf.values["guardrails"]["common_share"])
    drafted = await _model_draft(db, tenant_id, org_id, conf, rule, language, common, alarms)
    if drafted:
        exclusion, rationale, by = *drafted, "model"
    else:
        exclusion = rules_draft(language, common) if common else ""
        rationale = (f"{total} alarms of this rule were closed as false positive in {t['window_days']} days. "
                     + ("Most of them share the values excluded here; adapt the field names to the rule's tables."
                        if common else "They share no entity value: review the rule's logic or thresholds."))
        by = "rules"
    p = TuningProposal(tenant_id=tenant_id, organization_id=org_id, connector_id=connector_id, rule_name=rule[:300],
                       status="open", false_positives=total, window_days=t["window_days"],
                       alarm_ids=[a.id for a in alarms], common=common, query_language=language,
                       exclusion=exclusion, rationale=rationale, drafted_by=by)
    db.add(p)
    await db.flush()
    await audit.record(db, system_actor(), "tuning.proposal.created", tenant_id=tenant_id, target_type="tuning",
                       target_id=p.id, target_label=rule[:200],
                       changes={"false_positives": total, "window_days": t["window_days"], "drafted_by": by},
                       log_fields={"proposal_id": str(p.id), "false_positives": total})
    return True


def _scoped(actor: Actor, q):
    q = q.where(TuningProposal.tenant_id == actor.tenant_id)
    scope = actor.organization_scope()
    return q if scope is None else q.where(TuningProposal.organization_id.in_(scope))


def view(p: TuningProposal, organization: str | None, connector: str | None) -> dict[str, Any]:
    return {"id": str(p.id), "organization": organization, "organization_id": str(p.organization_id),
            "connector": connector, "rule_name": p.rule_name, "status": p.status, "false_positives": p.false_positives,
            "window_days": p.window_days, "alarm_ids": [str(a) for a in p.alarm_ids], "common": p.common,
            "query_language": p.query_language, "exclusion": p.exclusion, "rationale": p.rationale,
            "drafted_by": p.drafted_by, "decided_label": p.decided_label, "decided_at": p.decided_at, "note": p.note,
            "version": p.version, "created_at": p.created_at}


async def list_proposals(db: AsyncSession, actor: Actor, status: str = "open") -> list[dict[str, Any]]:
    q = _scoped(actor, select(TuningProposal, Organization.name, Connector.name)
                .join(Organization, Organization.id == TuningProposal.organization_id)
                .join(Connector, Connector.id == TuningProposal.connector_id))
    if status != "all":
        q = q.where(TuningProposal.status == status)
    rows = (await db.execute(q.order_by(TuningProposal.created_at.desc()).limit(200))).all()
    return [view(p, o, c) for p, o, c in rows]


async def decide(db: AsyncSession, actor: Actor, proposal_id: uuid.UUID, decision: str, version: int,
                 note: str | None, exclusion: str | None) -> TuningProposal:
    if decision not in ("accepted", "dismissed"):
        raise Invalid("invalid_decision", "Accept or dismiss.")
    p = await db.scalar(_scoped(actor, select(TuningProposal).where(TuningProposal.id == proposal_id)))
    if p is None:
        raise NotFound("tuning_not_found", "Proposal not found.")
    values: dict[str, Any] = {"status": decision, "decided_label": actor.label, "decided_at": datetime.now(UTC),
                              "note": (note or "").strip()[:2000] or None, "version": TuningProposal.version + 1}
    if decision == "accepted" and exclusion and exclusion.strip() != p.exclusion:
        values["exclusion"] = exclusion.strip()[:4000]
    res = await db.execute(update(TuningProposal).where(TuningProposal.id == p.id, TuningProposal.status == "open",
                                                        TuningProposal.version == version).values(**values))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This proposal was decided or changed meanwhile. Reload.")
    await audit.record(db, actor, f"tuning.proposal.{decision}", tenant_id=p.tenant_id, target_type="tuning",
                       target_id=p.id, target_label=p.rule_name[:200],
                       changes={"edited": "exclusion" in values, "note": bool(values["note"])})
    await db.refresh(p)
    return p


async def known_false_positives(db: AsyncSession, alarm: Alarm, days: int, limit: int = 5) -> list[dict[str, Any]]:
    """For the investigation: recent alarms of the same detection in the organization that analysts closed as false
    positive, with their entities and the closing note, newest first."""
    since = datetime.now(UTC) - timedelta(days=days)
    rows = list((await db.scalars(select(Alarm).where(
        Alarm.organization_id == alarm.organization_id, DETECTION == (alarm.rule_name or alarm.title), Alarm.id != alarm.id,
        Alarm.outcome == "false_positive", Alarm.closed_at >= since).order_by(Alarm.closed_at.desc()).limit(limit))).all())
    if not rows:
        return []
    ents: dict[uuid.UUID, list[str]] = {}
    for e in (await db.scalars(select(AlarmEntity).where(AlarmEntity.alarm_id.in_([a.id for a in rows])))).all():
        ents.setdefault(e.alarm_id, []).append(f"{e.type}: {e.value[:200]}")
    notes: dict[uuid.UUID, str] = {}
    for j in (await db.scalars(select(JournalEntry).where(JournalEntry.alarm_id.in_([a.id for a in rows]),
                                                          JournalEntry.type == "state_change")
                               .order_by(JournalEntry.created_at, JournalEntry.seq))).all():
        if j.body and (j.details or {}).get("event") == "closed":  # the note is the entry's text; the last closure's
            notes[j.alarm_id] = j.body[:500]
    return [{"ref": a.external_ref, "closed_at": a.closed_at.isoformat() if a.closed_at else None,
             "entities": ents.get(a.id, [])[:12], "closing_note": notes.get(a.id)} for a in rows]
