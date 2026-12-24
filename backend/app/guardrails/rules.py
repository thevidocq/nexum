"""The rules an organization adds to its guardrails: *when* (conditions on the alarm, app/guardrails/matching.py) and
*then* (actions). An action only makes Nexum more cautious: none approves, closes or sends anything.

- ANALYST: a verdict on the alarm (its series and its case included) always needs an analyst;
- MIN_SEVERITY: the alarm is imported with at least this severity, in Nexum only;
- NO_AUTOMATIC: no investigation starts on its own (an analyst can start one). In a case, only when every open alarm of
  the case is held: a known scanner never hides the others;
- NO_DUPLICATE: the alarm never joins a series, so it is never closed with another.

Severity and duplicates are decided at the import, the others at the investigation: a new rule applies from then on."""

import uuid
from typing import Any

from sqlalchemy import and_, delete, exists, func, not_, or_, select, true, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Conflict, Invalid, NotFound
from app.domain.alarm_states import OPEN_STATES
from app.guardrails import events, matching
from app.guardrails.matching import Facts
from app.models import Alarm, GuardrailEvent, GuardrailRule, Organization
from app.models.connectors import SEVERITIES
from app.services import audit
from app.services.context import Actor

ANALYST, MIN_SEVERITY, NO_AUTOMATIC, NO_DUPLICATE = "analyst", "min_severity", "no_automatic", "no_duplicate"
ACTIONS = (ANALYST, MIN_SEVERITY, NO_AUTOMATIC, NO_DUPLICATE)
MAX_RULES = 100
CREATED, UPDATED, DELETED = "guardrail.rule.created", "guardrail.rule.updated", "guardrail.rule.deleted"


# --- What the rules decide ----------------------------------------------------------------------------------

def applies(rule: GuardrailRule, facts: Facts) -> bool:
    """Its conditions are prepared once for as long as the rule is held in memory."""
    matcher = rule.__dict__.get("_matcher")
    if matcher is None:
        matcher = rule.__dict__["_matcher"] = matching.Matcher(rule.conditions)
    return matcher(facts)


def _in_force(*where: Any):  # noqa: ANN202
    """The rules turned on (one being deleted is already gone); they cannot be deleted until
    the caller's transaction records what they did."""
    return select(GuardrailRule).where(GuardrailRule.enabled.is_(True), *where).order_by(GuardrailRule.created_at) \
        .with_for_update(read=True, key_share=True, skip_locked=True)


def _does(rule: GuardrailRule, action: str) -> dict[str, Any] | None:
    return next((a for a in rule.actions if a["type"] == action), None)


async def active(db: AsyncSession, organization_id: uuid.UUID, action: str) -> list[GuardrailRule]:
    rows = await db.scalars(_in_force(GuardrailRule.organization_id == organization_id))
    return [r for r in rows if _does(r, action)]


async def active_by_organization(db: AsyncSession, action: str) -> dict[uuid.UUID, list[GuardrailRule]]:
    """Scheduler (platform scope): every organization's."""
    out: dict[uuid.UUID, list[GuardrailRule]] = {}
    for r in await db.scalars(_in_force()):
        if _does(r, action):
            out.setdefault(r.organization_id, []).append(r)
    return out


def raised(rules: list[GuardrailRule], facts: Facts) -> tuple[str, GuardrailRule | None]:
    """The severity with the rules applied, and the rule that raised it."""
    severity, by = facts.severity, None
    for rule in rules:
        floor = (_does(rule, MIN_SEVERITY) or {})["value"]
        if SEVERITIES.index(floor) < SEVERITIES.index(severity) and applies(rule, facts):
            severity, by = floor, rule
    return severity, by


async def first_match(db: AsyncSession, rules: list[GuardrailRule], alarm: Alarm) -> GuardrailRule | None:
    if not rules:
        return None
    facts = (await matching.facts_of(db, [alarm]))[alarm.id]
    return next((r for r in rules if applies(r, facts)), None)


async def for_analyst(db: AsyncSession, alarm: Alarm, outcome: str | None) -> list[tuple[GuardrailRule, Alarm]]:
    """The rules that leave a verdict on this alarm to an analyst, each with the alarm it applies to: this one, one that
    repeats it, or one of its case (an approval acts on them too)."""
    rules = await active(db, alarm.organization_id, ANALYST)
    if not rules:
        return []
    family = [Alarm.duplicate_of == alarm.id]
    if alarm.case_id is not None:
        family.append(Alarm.case_id == alarm.case_id)
    others = (await db.scalars(select(Alarm).where(Alarm.id != alarm.id, Alarm.organization_id == alarm.organization_id,
                                                   Alarm.state.in_(OPEN_STATES), or_(*family)))).all()
    alarms = [alarm, *others]
    facts = await matching.facts_of(db, alarms, {a.id: outcome for a in alarms})
    found = []
    for rule in rules:
        on = next((a for a in alarms if applies(rule, facts[a.id])), None)
        if on is not None:
            found.append((rule, on))
    return found


def not_held(rules: dict[uuid.UUID, list[GuardrailRule]]):  # noqa: ANN201
    """SQL: leaves out the alarms already held by a rule still active, so that they never fill the scheduler's batch.
    Not those in a case, where another alarm may join."""
    ids = [r.id for group in rules.values() for r in group]
    if not ids:
        return true()
    return not_(and_(Alarm.case_id.is_(None), exists().where(
        GuardrailEvent.alarm_id == Alarm.id, GuardrailEvent.rule_id.in_(ids), _held_by_it())))


def _held_by_it():  # noqa: ANN202
    """An alarm held by a rule as the rule is now: what it held before a change is looked at again."""
    return and_(GuardrailEvent.detail == NO_AUTOMATIC, GuardrailRule.id == GuardrailEvent.rule_id,
                GuardrailEvent.created_at >= GuardrailRule.updated_at)


async def hold_automatic(db: AsyncSession, rules: list[GuardrailRule], alarm_id: uuid.UUID, case_id: uuid.UUID | None) -> bool:
    """Whether no investigation of this alarm may start on its own; recorded once per alarm and rule."""
    if not rules:
        return False
    which = Alarm.id == alarm_id if case_id is None else and_(
        Alarm.case_id == case_id, Alarm.state.in_(OPEN_STATES), Alarm.duplicate_of.is_(None))
    alarms = list((await db.scalars(select(Alarm).where(which))).all())
    facts = await matching.facts_of(db, alarms)
    held = {a.id: next((r for r in rules if applies(r, facts[a.id])), None) for a in alarms}
    if not held or not all(held.values()):
        return False
    rule = held.get(alarm_id)
    alarm = next((a for a in alarms if a.id == alarm_id), None)
    if rule is not None and alarm is not None and not await db.scalar(select(exists().where(
            GuardrailEvent.alarm_id == alarm_id, GuardrailEvent.rule_id == rule.id, _held_by_it()))):
        record_on(db, rule, NO_AUTOMATIC, alarm)
    return True


def record(db: AsyncSession, rule: GuardrailRule, action: str, *, tenant_id: uuid.UUID, organization_id: uuid.UUID,
           alarm_id: uuid.UUID) -> None:
    events.record(db, events.RULE, tenant_id=tenant_id, organization_id=organization_id, alarm_id=alarm_id, detail=action,
                  rule_id=rule.id)


def record_on(db: AsyncSession, rule: GuardrailRule, action: str, alarm: Alarm) -> None:
    record(db, rule, action, tenant_id=alarm.tenant_id, organization_id=alarm.organization_id, alarm_id=alarm.id)


# --- Managing them ------------------------------------------------------------------------------------------

def _actions(actions: list[dict[str, Any]], conditions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for a in actions:
        kind, value = a.get("type"), a.get("value")
        if kind not in ACTIONS or any(kind == x["type"] for x in out):
            raise Invalid("guardrail_rule_action", "Action not valid or given twice.")
        if kind == MIN_SEVERITY and value not in SEVERITIES:
            raise Invalid("guardrail_rule_action", "Choose the severity.")
        out.append({"type": kind, **({"value": value} if kind == MIN_SEVERITY else {})})
    if not out:
        raise Invalid("guardrail_rule_action", "Choose what the rule does.")
    if any(c["field"] == "outcome" for c in conditions) and any(a["type"] != ANALYST for a in out):
        # The outcome exists only after the investigation; the other actions come before it.
        raise Invalid("guardrail_rule_outcome", "A condition on the verdict's outcome only goes with the analyst's decision.")
    return out


def _state(rule: GuardrailRule) -> dict[str, Any]:
    return {"name": rule.name, "enabled": rule.enabled, "conditions": rule.conditions, "actions": rule.actions}


async def _audit(db: AsyncSession, actor: Actor, action: str, rule: GuardrailRule, before: dict | None,
                 after: dict | None) -> None:
    await audit.record(db, actor, action, tenant_id=rule.tenant_id, target_type="guardrail_rule", target_id=rule.id,
                       target_label=(after or before or {}).get("name"),
                       changes={"organization_id": str(rule.organization_id), "before": before, "after": after})


async def all_of(db: AsyncSession, organization_id: uuid.UUID) -> list[GuardrailRule]:
    return list((await db.scalars(select(GuardrailRule).where(GuardrailRule.organization_id == organization_id)
                                  .order_by(func.lower(GuardrailRule.name)))).all())


async def get(db: AsyncSession, tenant_id: uuid.UUID, organization_id: uuid.UUID, rule_id: uuid.UUID) -> GuardrailRule:
    rule = await db.scalar(select(GuardrailRule).where(GuardrailRule.id == rule_id, GuardrailRule.tenant_id == tenant_id,
                                                       GuardrailRule.organization_id == organization_id))
    if rule is None:
        raise NotFound("guardrail_not_found", "Guardrail not found.")
    return rule


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not 1 <= len(name) <= 120:
        raise Invalid("guardrail_rule_name", "Give the rule a name of at most 120 characters.")
    return name


TAKEN = Conflict("guardrail_rule_name_taken", "This organization already has a rule with this name.")


async def create(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, organization_id: uuid.UUID, *, name: str,
                 conditions: list[dict[str, Any]], actions: list[dict[str, Any]]) -> GuardrailRule:
    # One creation at a time in an organization: the count holds.
    await db.execute(select(Organization.id).where(Organization.id == organization_id).with_for_update(key_share=True))
    if (await db.scalar(select(func.count(GuardrailRule.id)).where(
            GuardrailRule.organization_id == organization_id)) or 0) >= MAX_RULES:
        raise Invalid("guardrail_rule_limit", f"At most {MAX_RULES} rules for an organization.", max=MAX_RULES)
    checked = matching.clean(conditions)
    rule = GuardrailRule(id=uuid.uuid4(), tenant_id=tenant_id, organization_id=organization_id, name=_name(name), enabled=True,
                         conditions=checked, actions=_actions(actions, checked), version=1)
    try:
        async with db.begin_nested():
            db.add(rule)
            await db.flush()
    except IntegrityError as exc:
        raise TAKEN from exc
    await _audit(db, actor, CREATED, rule, None, _state(rule))
    return rule


async def change(db: AsyncSession, actor: Actor, rule: GuardrailRule, *, version: int, name: str, enabled: bool,
                 conditions: list[dict[str, Any]], actions: list[dict[str, Any]]) -> None:
    before = _state(rule)
    checked = matching.clean(conditions)
    after = {"name": _name(name), "enabled": enabled, "conditions": checked, "actions": _actions(actions, checked)}
    try:
        async with db.begin_nested():
            res = await db.execute(update(GuardrailRule).where(GuardrailRule.id == rule.id, GuardrailRule.version == version)
                                   .values(**after, version=GuardrailRule.version + 1, updated_at=func.now())
                                   .execution_options(synchronize_session=False))
    except IntegrityError as exc:
        raise TAKEN from exc
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This rule was changed by someone else. Reload and try again.")
    await _audit(db, actor, UPDATED, rule, before, after)


async def remove(db: AsyncSession, actor: Actor, rule: GuardrailRule, version: int) -> None:
    """With its interventions."""
    before = _state(rule)
    res = await db.execute(delete(GuardrailRule).where(GuardrailRule.id == rule.id, GuardrailRule.version == version)
                           .execution_options(synchronize_session=False))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This rule was changed by someone else. Reload and try again.")
    await _audit(db, actor, DELETED, rule, before, None)
