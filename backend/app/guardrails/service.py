"""The guardrails of one level (platform, tenant, organization): what applies, what differs from the level above, how
often each intervened, and changing one. A level keeps only the values it changes: the others follow the level above."""

import uuid
from collections import Counter
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, extract, func, literal_column, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import settings as ai_settings
from app.core.errors import Invalid, NotFound
from app.guardrails import rules
from app.guardrails.catalog import BY_KEY, FIXED, NUMBER, SWITCH, Guardrail, at_level
from app.models import AiSettings, Alarm, AuditRecord, GuardrailEvent, GuardrailRule, Organization, Tenant
from app.services import audit
from app.services.context import Actor

DAYS = 30
BARS = 15  # of the trend, two days each
CHANGED = "guardrail.changed"
RECENT = 5
# As the index of these records says it (ix_audit_log_guardrails), so that the whole audit log is never read.
GUARDRAILS = literal_column("audit_log.action LIKE 'guardrail.%'")


def _state(g: Guardrail, values: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """`value`: none for a switch, whose state says it all."""
    return {"active": g.is_active(values), "value": None if g.kind in (FIXED, SWITCH) else values[g.section][g.field]}


def _fields(g: Guardrail) -> list[str]:
    return [g.field, *([g.switch] if g.switch else [])]


def _target(tenant_id: uuid.UUID | None, organization_id: uuid.UUID | None) -> str:
    return str(organization_id or tenant_id or "platform")


async def _below(db: AsyncSession, level: str, tenant_id: uuid.UUID | None) -> list[tuple[str, str, dict[str, Any]]]:
    """The levels that inherit from this one and have values of their own: (id, name, values)."""
    if level == "tenant":
        q = select(Organization.id, Organization.name, AiSettings.data).join(
            AiSettings, AiSettings.organization_id == Organization.id).where(
            AiSettings.level == "organization", AiSettings.tenant_id == tenant_id).order_by(Organization.name)
    elif level == "platform":
        q = select(Tenant.id, Tenant.name, AiSettings.data).join(AiSettings, AiSettings.tenant_id == Tenant.id).where(
            AiSettings.level == "tenant").order_by(Tenant.name)
    else:
        return []
    return [(str(i), name, data) for i, name, data in (await db.execute(q)).all()]


def _differing(g: Guardrail, values: dict[str, dict[str, Any]], below: list[tuple[str, str, dict[str, Any]]],
               enforced: dict[str, Any]) -> list[dict]:
    """Who has another value in force: one the platform's rules bring back to this one does not differ."""
    if g.kind == FIXED:
        return []
    out = []
    for id_, name, data in below:
        own = {k: v for k, v in (data.get(g.section) or {}).items() if k in values[g.section]}
        theirs = ai_settings.enforce({**values, g.section: {**values[g.section], **own}}, enforced)
        if any(theirs[g.section][f] != values[g.section][f] for f in _fields(g)):
            out.append({"id": id_, "name": name, **_state(g, theirs)})
    return out


async def view(db: AsyncSession, level: str, tenant_id: uuid.UUID | None, organization_id: uuid.UUID | None) -> dict[str, Any]:
    levels = await ai_settings.level_view(db, level, tenant_id, organization_id)
    values = levels["effective"]
    above = levels["inherited"] if level != "platform" else ai_settings.enforce(ai_settings.DEFAULTS, levels["enforced"])
    hits: Counter[str] = Counter()
    trend: dict[str, list[int]] = {}  # by key, or by the id of a rule
    if organization_id is not None:
        now = datetime.now(UTC)
        ago = func.floor(extract("epoch", now - GuardrailEvent.created_at) * BARS / (DAYS * 86_400))
        bar = (BARS - 1 - func.least(BARS - 1, func.greatest(0, ago))).label("bar")
        rows = (await db.execute(select(GuardrailEvent.guardrail, GuardrailEvent.rule_id, bar, func.count()).where(
            GuardrailEvent.organization_id == organization_id,
            GuardrailEvent.created_at >= now - timedelta(days=DAYS)).group_by(
            GuardrailEvent.guardrail, GuardrailEvent.rule_id, "bar"))).all()
        for guardrail, rule_id, at, n in rows:
            key = str(rule_id) if rule_id else guardrail
            hits[key] += n
            trend.setdefault(key, [0] * BARS)[int(at)] += n
    below = await _below(db, level, tenant_id)
    items = []
    for g in at_level(level):
        default = _state(g, above)
        now_ = _state(g, values)
        items.append({
            "key": g.key, "group": g.group, "kind": g.kind, **now_, "default_active": default["active"],
            "default_value": default["value"],
            "custom": g.kind != FIXED and any(values[g.section][f] != above[g.section][f] for f in _fields(g)),
            "switchable": g.kind == SWITCH or bool(g.switch),
            "locked": g.key == "raw_logs" and level != "platform" and levels["enforced"]["no_raw_logs"],
            # 0 is "no limit", which a maximum of the platform rules out.
            "low": 1 if g.key == "tokens_per_day" and levels["enforced"]["max_tokens_per_day"] else g.low,
            "high": _high(g, levels["enforced"]), "unit": g.unit, "options": list(g.options),
            "hits": hits[g.key] if organization_id is not None and g.counted else None,
            "trend": trend.get(g.key, [0] * BARS) if organization_id is not None and g.counted else None,
            "differing": _differing(g, values, below, levels["enforced"])})
    own = [{"id": str(r.id), "name": r.name, "enabled": r.enabled, "conditions": r.conditions, "actions": r.actions,
            "version": r.version, "hits": hits[str(r.id)], "trend": trend.get(str(r.id), [0] * BARS)}
           for r in await rules.all_of(db, organization_id)] if organization_id is not None else []
    last = await db.scalar(_changes(tenant_id, _target(tenant_id, organization_id), rules_of=organization_id).limit(1))
    return {"level": level, "version": levels["version"], "items": items, "rules": own,
            "last_change": {"at": last.ts, "by": last.actor_label} if last else None}


def _high(g: Guardrail, enforced: dict[str, Any]) -> int:
    """The highest value the level may set: the platform has a maximum for the usage."""
    cap = {"analyses_per_hour": enforced["max_analyses_per_hour"], "tokens_per_day": enforced["max_tokens_per_day"]}.get(g.key)
    return min(g.high, cap) if cap else g.high


def _changes(tenant_id: uuid.UUID | None, target: str, rules_of: uuid.UUID | None = None):  # noqa: ANN202
    """`rules_of`: with the changes to this organization's rules."""
    which = and_(AuditRecord.action == CHANGED, AuditRecord.target_id == target)
    if rules_of is not None:
        which = or_(which, and_(AuditRecord.action.in_((rules.CREATED, rules.UPDATED, rules.DELETED)),
                                AuditRecord.changes["organization_id"].astext == str(rules_of)))
    return select(AuditRecord).where(
        AuditRecord.tenant_id.is_(None) if tenant_id is None else AuditRecord.tenant_id == tenant_id,
        which, GUARDRAILS).order_by(AuditRecord.id.desc())


def _get(key: str, level: str) -> Guardrail:
    g = BY_KEY.get(key)
    if g is None or g not in at_level(level):
        raise NotFound("guardrail_not_found", "Guardrail not found.")
    return g


async def detail(db: AsyncSession, level: str, tenant_id: uuid.UUID | None, organization_id: uuid.UUID | None,
                 key: str) -> dict[str, Any]:
    """What opens under a guardrail: its last interventions (of an organization) and its last changes."""
    g = _get(key, level)
    recent = []
    if organization_id is not None and g.counted:
        recent = await _recent(db, GuardrailEvent.organization_id == organization_id, GuardrailEvent.guardrail == key)
    q = _changes(tenant_id, _target(tenant_id, organization_id)).where(AuditRecord.changes["guardrail"].astext == key)
    changes = [{"at": r.ts, "by": r.actor_label, "before": r.changes["before"], "after": r.changes["after"]}
               for r in await db.scalars(q.limit(RECENT))]
    return {"recent": recent, "changes": changes}


async def _recent(db: AsyncSession, *where: Any) -> list[dict[str, Any]]:
    rows = await db.execute(select(Alarm.id, Alarm.external_ref, Alarm.title, GuardrailEvent.detail, GuardrailEvent.created_at)
                            .join(Alarm, Alarm.id == GuardrailEvent.alarm_id).where(*where)
                            .order_by(GuardrailEvent.created_at.desc()).limit(RECENT))
    return [{"alarm_id": str(a), "ref": ref, "title": title, "detail": what, "at": at} for a, ref, title, what, at in rows.all()]


async def rule_detail(db: AsyncSession, rule: GuardrailRule) -> dict[str, Any]:
    """The last interventions of a rule and who changed it."""
    changes = await db.scalars(select(AuditRecord).where(
        AuditRecord.tenant_id == rule.tenant_id, GUARDRAILS, AuditRecord.target_type == "guardrail_rule",
        AuditRecord.target_id == str(rule.id)).order_by(AuditRecord.id.desc()).limit(RECENT))
    return {"recent": await _recent(db, GuardrailEvent.rule_id == rule.id),
            "changes": [{"at": r.ts, "by": r.actor_label, "action": r.action.rsplit(".", 1)[-1],
                         "before": r.changes["before"], "after": r.changes["after"]} for r in changes]}


async def change(db: AsyncSession, actor: Actor, level: str, tenant_id: uuid.UUID | None,
                 organization_id: uuid.UUID | None, key: str, *, version: int, active: bool | None = None,
                 value: Any = None, reset: bool = False) -> None:
    """Set one guardrail at this level, or (`reset`) follow the level above again."""
    g = _get(key, level)
    if g.kind == FIXED:
        raise Invalid("guardrail_fixed", "This guardrail is always on.")
    fields: dict[str, Any] = {}
    if not reset:
        if active is not None and g.kind == SWITCH:
            fields[g.field] = g.on if active else g.off
        elif active is not None and g.switch:
            fields[g.switch] = active
        if value is not None and g.kind != SWITCH:
            if g.kind == NUMBER and (isinstance(value, bool) or not isinstance(value, int) or not g.low <= value <= g.high):
                raise Invalid("guardrail_value", f"From {g.low} to {g.high}.", low=g.low, high=g.high)
            fields[g.field] = value
        if not fields:
            raise Invalid("guardrail_value", "Nothing to change.", low=g.low, high=g.high)
    before = _state(g, (await ai_settings.level_view(db, level, tenant_id, organization_id))["effective"])
    await ai_settings.save_fields(db, level, tenant_id, organization_id, version=version, section=g.section,
                                  fields=fields or dict.fromkeys(_fields(g)))
    after = _state(g, (await ai_settings.level_view(db, level, tenant_id, organization_id))["effective"])
    name = await db.scalar(select(Organization.name).where(Organization.id == organization_id)) if organization_id else level
    await audit.record(db, actor, CHANGED, tenant_id=tenant_id, target_type="guardrails",
                       target_id=_target(tenant_id, organization_id), target_label=name,
                       changes={"guardrail": key, "before": before, "after": after, "restored": reset})


