"""AI analysis settings on three levels: platform → tenant → organization (docs/DESIGN.md, *Configuration levels*).

A level stores only the sections it customizes; a missing section is inherited from the level above.
The platform's enforced rules apply after resolution: a lower level can only make them stricter.
"""

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto, outbound
from app.core.db import session_scope
from app.core.errors import Conflict, Invalid
from app.domain.severity import SEVERITIES
from app.models import AiSettings, Organization
from app.services import audit
from app.services.context import Actor

# How long an analysis waits for one Mentis answer, in minutes. Mentis itself gives up on an answer
# still being written after 15 minutes (an interrupted one), so waiting longer is pointless.
MENTIS_MINUTES = (1, 15)
# Questions to Mentis during one investigation's screening, on what the queries bring up (the final one aside).
MENTIS_CONSULTATIONS = (0, 20)
QUERY_BOUNDS = {"max_window_hours": (1, 24 * 90), "max_rows": (1, 50_000), "max_queries": (1, 200),
                "max_queries_follow_up": (1, 200), "max_queries_check": (0, 200)}
CORRELATION_BOUNDS = {"duplicate_window_hours": (1, 168), "idle_hours": (1, 168), "max_age_days": (1, 30),
                      "ip_window_hours": (1, 168), "host_window_hours": (1, 168), "max_alarms": (2, 200),
                      "hub_threshold": (2, 100), "max_candidates": (1, 50), "case_analyses": (0, 15)}
GUARDRAIL_BOUNDS = {"min_confidence": (1, 100), "model_rows": (5, 50), "max_turns": (10, 100), "related_days": (1, 180),
                    "known_fp_days": (1, 365), "common_share": (30, 100)}
GROUP_ENTITIES = ("account", "host", "ip", "mailbox")
TABLE_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,99}")

DEFAULTS: dict[str, dict[str, Any]] = {
    "provider": {"provider_id": None},
    "mentis": {"url": None, "answer_minutes": 10, "max_consultations": 5},
    "knowledge_base": {"customer_id": None, "name": None},
    # An investigation starts on its own for a new alarm of at least `min_severity`.
    "automatic": {"enabled": False, "min_severity": "high"},
    "data": {"raw_logs": False, "exclude_llm": False},
    # tokens_per_day 0: no daily token limit (the default: the model is often the organization's own).
    "limits": {"analyses_per_hour": 30, "tokens_per_day": 0},
    # Queries the investigation may run on the organization's source (app.investigation.source_query).
    # Inside these limits a query runs on its own; outside them it waits for an analyst's approval.
    # `allowed_tables` empty: any table of the source.
    "queries": {"allowed_tables": [], "max_window_hours": 168, "max_rows": 5000, "max_queries": 10,
                "max_queries_follow_up": 10,
                # Set aside for what the verdict check asks nobody looked for, whatever the investigation used before.
                "max_queries_check": 10},
    # The organization's own instructions for the investigation: what to always check, what is normal for it
    # (given to the model with the guidance for the alarm's category; the most specific level wins).
    "investigation": {"instructions": ""},
    # Approval policy (docs/DESIGN.md, *Approval policy*). source_updates: "approval" (sent after an analyst's
    # approval), "automatic" (also sent without one for benign or false-positive verdicts with confidence at least
    # `auto_min_confidence` %), "never" (the analyst updates the source; approval only records the verdict).
    # queries: "within_limits" (run on their own inside the limits) or "approval" (every query waits).
    "approval": {"source_updates": "approval", "auto_min_confidence": 90, "queries": "within_limits"},
    # Duplicates and cases (app.cases; docs/DESIGN.md, *Cases: grouped at arrival*). `enabled`: duplicates are
    # detected at ingestion (same detection, all the same entities, within `duplicate_window_hours`) and closed with the
    # approval of the alarm they repeat. `grouping`: alarms that share one of `group_entities` join an open case at
    # arrival (or form one) as to verify; times on the event time: a case accepts alarms within `idle_hours` of its
    # last alarm and while younger than `max_age_days`, public IPs only within `ip_window_hours`, hosts within
    # `host_window_hours` (a server is in the alarms of many people: days apart it links nothing); at most
    # `max_alarms` per case; a value in more than `hub_threshold` detections in `idle_hours` never groups; at most
    # `max_candidates` chain candidates for the investigation. `case_analyses`: the most investigations of the
    # case's other alarms made before its own (0: none, they are only assessed with it). `closed_case`: an alarm for a
    # closed, old or full case opens a case linked to it ("linked") or reopens a closed one ("reopen").
    # `apply_verdict_to_case`: an approved verdict's source update goes to the alarms the analyst confirmed in the case.
    "correlation": {"enabled": True, "duplicate_window_hours": 24, "grouping": True,
                    "group_entities": ["account", "host", "ip"], "idle_hours": 24, "max_age_days": 7,
                    "ip_window_hours": 6, "host_window_hours": 6, "max_alarms": 30, "hub_threshold": 15, "max_candidates": 15,
                    "case_analyses": 8,
                    "closed_case": "linked", "apply_verdict_to_case": True},
    # Detection tuning (app.tuning): at least `min_false_positives` alarms of one rule closed as false positive in
    # `window_days` days give a proposal to exclude what they have in common.
    # Off: no page shows the proposals yet.
    "tuning": {"enabled": False, "min_false_positives": 5, "window_days": 30},
    # SOAR playbooks (app.soar): analysts may start the organization's playbooks on an alarm.
    "playbooks": {"enabled": True},
    # Verdict check (app.investigation.verdict_check): "warn" shows the verdict with the issues, "block" sends a verdict
    # with issues back to the model once and makes approving it need an acknowledgement, "off" keeps the rules only.
    # `provider_id`: the checker model; none: the investigation's. `correct`: in "warn" too, the verdict goes back to the
    # model once to be corrected before the analyst sees it.
    "verdict_check": {"mode": "warn", "provider_id": None, "correct": True},
    # The guardrails with no other section (app/guardrails/catalog.py). The first three: the rules of the verdict check.
    # `confidence_check`, `open_questions`: an analyst takes over below `min_confidence` %, or with a question left open.
    # `close_on_approval`: an approved verdict closes its alarm, and the case's confirmed ones for a case, with its outcome:
    # also in the source, only in Nexum, or not.
    # `close_duplicates`: at an approval, the alarms that repeat the approved one are closed also in the source, only in
    # Nexum, or not. `case_left_out`: the case alarms the verdict assessed and left out leave the case at the approval.
    # `finished_verdict`: a verdict that says the work goes on is asked for again, and never replaces one that was final.
    # `proven_links`: an alarm is linked to the attack only by a step of the investigation that shows the tie.
    # `duplicate_address`: the same detection on the same entities from another public IP address is no duplicate.
    # `case_main_threat`: the verdict of a case is about the most serious threat found, not about the one it began with.
    # `auto_needs_data`, `auto_needs_check`: no automatic approval of a verdict reached without reading any log, or whose
    # check by the checker model could not run. `auto_needs_analyses`: nor of a case with an alarm that nobody analysed, or
    # that its analysis found to be something else.
    "guardrails": {"invented_values": True, "main_alarm": True, "evidence_steps": True, "proven_links": True,
                   "finished_verdict": True, "confidence_check": True,
                   "min_confidence": 50, "open_questions": True, "close_on_approval": "source", "close_duplicates": "source",
                   "case_left_out": True, "duplicate_address": True, "case_main_threat": True,
                   "auto_needs_data": True, "auto_needs_check": True, "auto_needs_analyses": True,
                   "model_rows": 50, "max_turns": 40, "related_days": 30, "known_fp_days": 90, "common_share": 60},
    # Platform only. max_analyses_per_hour, max_tokens_per_day 0: no maximum.
    # max_parallel_runs: AI investigations running at the same time
    # on the whole platform (every worker); the others wait in the queue.
    "enforced": {"no_raw_logs": False, "max_analyses_per_hour": 120,
                 "max_tokens_per_day": 0, "max_parallel_runs": 2},
}

# Which sections each level may customize.
LEVEL_SECTIONS: dict[str, tuple[str, ...]] = {
    # Mentis is the tenant's own connection (URL and key), never inherited from the platform: one tenant must never
    # reach another tenant's knowledge base. A provider shares one key across tenants on purpose; Mentis does not.
    "platform": ("provider", "automatic", "data", "limits", "queries", "approval", "investigation",
                 "correlation", "tuning", "playbooks", "verdict_check", "guardrails", "enforced"),
    "tenant": ("provider", "mentis", "automatic", "data", "limits", "queries", "approval", "investigation",
               "correlation", "tuning", "playbooks", "verdict_check", "guardrails"),
    "organization": ("provider", "knowledge_base", "automatic", "data", "limits", "queries", "approval",
                     "investigation", "correlation", "tuning", "playbooks", "verdict_check", "guardrails"),
}
# Fields set on the Guardrails page although the rest of their section is on the AI analysis page: saving or restoring the
# section there leaves them as they are.
ON_GUARDRAILS = {"correlation": ("hub_threshold", "max_alarms", "case_analyses")}


def analyses_limit(own: int, maximum: int) -> int:
    """The analyses per hour in force: 0 is none at all for a level, no maximum for the platform's (as for the tokens)."""
    return min(own, maximum) if maximum else own


def token_limit(own: int, maximum: int) -> int:
    """The daily token limit in force; 0 is none. A platform maximum caps a level with no limit too."""
    if not maximum:
        return own
    return min(own, maximum) if own else maximum


PARALLEL_BOUNDS = (1, 100)
WITHIN_IDLE = ("ip_window_hours", "host_window_hours")


@dataclass
class Resolved:
    values: dict[str, dict[str, Any]]
    source: dict[str, str]  # section -> "default" | "platform" | "tenant" | "organization"
    enforced: dict[str, Any]
    mentis_key: str | None = None
    notes: list[str] = field(default_factory=list)

    @property
    def mode(self) -> str:
        """How an investigation runs: with the organization's knowledge (Mentis configured) or with the model alone."""
        return "hybrid" if self.values["mentis"]["url"] else "llm"


def _check(section: str, value: dict[str, Any]) -> dict[str, Any]:
    """Validate one section; returns it normalized (only known keys)."""
    base = DEFAULTS[section]
    out: dict[str, Any] = {}
    for key, default in base.items():
        v = value.get(key, default)
        if isinstance(default, bool) and not isinstance(v, bool):
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
        if isinstance(default, str) and not isinstance(v, str):
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
        if isinstance(default, list):
            if not isinstance(v, list) or len(v) > 100 or not all(isinstance(x, str) for x in v):
                raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
            v = sorted({x.strip() for x in v if x.strip()})
            if section == "correlation":
                if any(x not in GROUP_ENTITIES for x in v):
                    raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
            elif any(not TABLE_NAME.fullmatch(x) for x in v):
                raise Invalid("invalid_ai_setting", "Use table names only.", section=section, field=key)
        is_int = isinstance(default, int) and not isinstance(default, bool)
        if is_int and (not isinstance(v, int) or isinstance(v, bool) or v < 0):
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
        out[key] = v
    if section == "queries":
        for key, (low, high) in QUERY_BOUNDS.items():
            if not low <= out[key] <= high:
                raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
    if section == "investigation" and len(out["instructions"]) > 4000:
        raise Invalid("invalid_ai_setting", "Up to 4,000 characters.", section=section, field="instructions")
    if section == "approval":
        if out["source_updates"] not in ("approval", "automatic", "never"):
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="source_updates")
        if out["queries"] not in ("within_limits", "approval"):
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="queries")
        if not 50 <= out["auto_min_confidence"] <= 100:
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="auto_min_confidence")
    if section == "correlation":
        for key, (low, high) in CORRELATION_BOUNDS.items():
            if not low <= out[key] <= high:
                raise Invalid("invalid_ai_setting", f"From {low} to {high}.", section=section, field=key)
        if out["closed_case"] not in ("linked", "reopen"):
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="closed_case")
        if out["grouping"] and not out["group_entities"]:
            raise Invalid("invalid_ai_setting", "Choose at least one entity.", section=section, field="group_entities")
        for key in WITHIN_IDLE:
            if out[key] > out["idle_hours"]:
                raise Invalid("invalid_ai_setting", "At most the case idle time.", section=section, field=key)
    if section == "tuning":
        if not 2 <= out["min_false_positives"] <= 100:
            raise Invalid("invalid_ai_setting", "From 2 to 100.", section=section, field="min_false_positives")
        if not 1 <= out["window_days"] <= 180:
            raise Invalid("invalid_ai_setting", "From 1 to 180 days.", section=section, field="window_days")
    if section == "guardrails":
        for key, (low, high) in GUARDRAIL_BOUNDS.items():
            if not low <= out[key] <= high:
                raise Invalid("invalid_ai_setting", f"From {low} to {high}.", section=section, field=key)
        for key in ("close_on_approval", "close_duplicates"):
            if out[key] not in ("source", "nexum", "off"):
                raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field=key)
    if section == "automatic":
        if out["min_severity"] not in SEVERITIES:
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="min_severity")
    if section == "enforced" and not PARALLEL_BOUNDS[0] <= out["max_parallel_runs"] <= PARALLEL_BOUNDS[1]:
        raise Invalid("invalid_ai_setting", f"From {PARALLEL_BOUNDS[0]} to {PARALLEL_BOUNDS[1]}.", section=section,
                      field="max_parallel_runs")
    if section == "verdict_check" and out["mode"] not in ("warn", "block", "off"):
        raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="mode")
    if section in ("provider", "verdict_check") and out["provider_id"] is not None:
        try:
            out["provider_id"] = str(uuid.UUID(str(out["provider_id"])))
        except ValueError as exc:
            raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="provider_id") from exc
    if section == "mentis" and not MENTIS_MINUTES[0] <= out["answer_minutes"] <= MENTIS_MINUTES[1]:
        raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="answer_minutes")
    if section == "mentis" and not MENTIS_CONSULTATIONS[0] <= out["max_consultations"] <= MENTIS_CONSULTATIONS[1]:
        raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="max_consultations")
    if section == "mentis" and out["url"] is not None:
        url = str(out["url"]).strip().rstrip("/")
        if len(url) > 300 or not outbound.valid_address(url):
            raise Invalid("invalid_ai_setting", "Use an http(s) address.", section=section, field="url")
        out["url"] = url or None
    if section == "knowledge_base":
        if out["customer_id"] is not None:
            try:
                out["customer_id"] = str(uuid.UUID(str(out["customer_id"])))
            except ValueError as exc:
                raise Invalid("invalid_ai_setting", "Value not valid.", section=section, field="customer_id") from exc
        out["name"] = (str(out["name"]).strip()[:120] or None) if out["name"] else None
    return out


def _stored(section: str, value: dict[str, Any], above: dict[str, Any] | None = None) -> dict[str, Any]:
    """A stored section as read today: known keys only; a key it does not have (one guardrail changed at this level, or a
    setting added after it was saved) follows the level above."""
    out = {key: value.get(key, inherited) for key, inherited in (above or DEFAULTS[section]).items()}
    if section == "correlation":  # one of the two may be another level's: never longer than the case's idle time
        for key in WITHIN_IDLE:
            out[key] = min(out[key], out["idle_hours"])
    return out


async def _platform_row() -> AiSettings | None:
    async with session_scope("platform", aside=True) as pdb:
        return await pdb.scalar(select(AiSettings).where(AiSettings.level == "platform"))


async def parallel_runs() -> int:
    """How many AI investigations may run at the same time on the platform (Platform › AI analysis)."""
    return resolve_rows(await _platform_row(), None, None).enforced["max_parallel_runs"]


async def _row(db: AsyncSession, level: str, tenant_id: uuid.UUID | None,
               organization_id: uuid.UUID | None) -> AiSettings | None:
    q = select(AiSettings).where(AiSettings.level == level)
    q = q.where(AiSettings.tenant_id.is_(None) if tenant_id is None else AiSettings.tenant_id == tenant_id)
    q = q.where(AiSettings.organization_id.is_(None) if organization_id is None
                else AiSettings.organization_id == organization_id)
    return await db.scalar(q)


def resolve_rows(platform: AiSettings | None, tenant: AiSettings | None, org: AiSettings | None) -> Resolved:
    values = {k: dict(v) for k, v in DEFAULTS.items()}
    source = {k: "default" for k in DEFAULTS}
    mentis_key: str | None = None
    keys: list[tuple[str | None, str]] = []  # (the URL the key was saved with, encrypted key)
    for level, row in (("platform", platform), ("tenant", tenant), ("organization", org)):
        if row is None:
            continue
        for section in LEVEL_SECTIONS[level]:
            if section in row.data:
                values[section] = _stored(section, row.data[section], values[section])
                source[section] = level
        if row.mentis_key_enc and "mentis" in row.data and "mentis" in LEVEL_SECTIONS[level]:
            keys.append((_stored("mentis", row.data["mentis"])["url"], row.mentis_key_enc))
    # A Mentis key goes only to the URL it was saved with: a level that sets another URL without its own key gets
    # no key, so a lower level can never send a higher level's key to an address of its choice.
    url = values["mentis"]["url"]
    for key_url, enc in reversed(keys):
        if url and key_url == url:
            mentis_key = crypto.decrypt(enc)
            break
    enforced = values["enforced"]
    notes = ["raw_logs_forbidden"] if enforced["no_raw_logs"] and values["data"]["raw_logs"] else []
    return Resolved(enforce(values, enforced), source, enforced, mentis_key, notes)


def enforce(values: dict[str, dict[str, Any]], enforced: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """The values within the platform's rules: what applies, whatever a level has stored."""
    data, limits = values["data"], values["limits"]
    return {**values, "data": {**data, "raw_logs": data["raw_logs"] and not enforced["no_raw_logs"]},
            "limits": {"analyses_per_hour": analyses_limit(limits["analyses_per_hour"], enforced["max_analyses_per_hour"]),
                       "tokens_per_day": token_limit(limits["tokens_per_day"], enforced["max_tokens_per_day"])}}


async def resolve(db: AsyncSession, tenant_id: uuid.UUID | None, organization_id: uuid.UUID | None = None) -> Resolved:
    """Effective settings for a tenant (and one of its organizations). `db` is in that tenant's scope."""
    platform = await _platform_row()
    tenant = await _row(db, "tenant", tenant_id, None) if tenant_id else None
    org = await _row(db, "organization", tenant_id, organization_id) if organization_id else None
    return resolve_rows(platform, tenant, org)


async def resolve_organizations(db: AsyncSession, tenant_id: uuid.UUID,
                                organization_ids: list[uuid.UUID]) -> tuple[Resolved, dict[uuid.UUID, Resolved]]:
    """`resolve` of the tenant and of these organizations of its, all with two queries."""
    platform = await _platform_row()
    rows = {r.organization_id: r for r in (await db.scalars(select(AiSettings).where(
        AiSettings.tenant_id == tenant_id, AiSettings.level.in_(("tenant", "organization"))))).all()}
    tenant = rows.get(None)
    return resolve_rows(platform, tenant, None), {i: resolve_rows(platform, tenant, rows.get(i)) for i in organization_ids}


async def level_view(db: AsyncSession, level: str, tenant_id: uuid.UUID | None,
                     organization_id: uuid.UUID | None) -> dict[str, Any]:
    """What a settings page shows: the level's own sections, the effective values and where each comes from."""
    row = await _row(db, level, tenant_id, organization_id)  # the platform's too: with what this transaction changed
    # `inherited`: what each section would be without this level's own value (shown when a section is restored
    # before saving).
    if level == "platform":
        effective = inherited = resolve_rows(row, None, None)
    elif level == "tenant":
        platform = await _platform_row()
        effective, inherited = resolve_rows(platform, row, None), resolve_rows(platform, None, None)
    else:
        platform, tenant = await _platform_row(), await _row(db, "tenant", tenant_id, None)
        effective, inherited = resolve_rows(platform, tenant, row), resolve_rows(platform, tenant, None)
    return {
        "level": level,
        "version": row.version if row else 0,
        "sections": list(LEVEL_SECTIONS[level]),
        "own": {k: _stored(k, v, inherited.values[k] if level != "platform" else None)
                for k, v in (row.data if row else {}).items()
                if k in LEVEL_SECTIONS[level] and set(v) - set(ON_GUARDRAILS.get(k, ()))},
        "effective": effective.values,
        "source": effective.source,
        "inherited": inherited.values,
        "inherited_source": inherited.source,
        "enforced": effective.enforced,
        "mentis_key_set": bool(row and row.mentis_key_enc),
        "mentis_key_hint": crypto.hint(crypto.decrypt(row.mentis_key_enc)) if row and row.mentis_key_enc else None,
        "notes": effective.notes,
    }


async def save_level(db: AsyncSession, actor: Actor, level: str, tenant_id: uuid.UUID | None,
                     organization_id: uuid.UUID | None, *, version: int, sections: dict[str, dict | None],
                     mentis_key: str | None = None) -> None:
    """Customize (dict) or restore to inherited (None) the given sections of one level.

    `db` must be in platform scope for the platform level, in the tenant's scope otherwise.
    `mentis_key`: None keeps the stored key, "" removes it, a value replaces it.
    """
    allowed = LEVEL_SECTIONS[level]
    unknown = sorted(set(sections) - set(allowed))
    if unknown:
        raise Invalid("invalid_ai_setting", "These settings cannot be set at this level.", sections=unknown)
    row = await _row(db, level, tenant_id, organization_id)
    before = dict(row.data) if row else {}
    data = dict(before)
    for section, value in sections.items():
        kept = {k: v for k, v in (before.get(section) or {}).items() if k in ON_GUARDRAILS.get(section, ())}
        if value is None:
            data.pop(section, None)
            if kept:
                data[section] = kept
        else:
            checked = _check(section, value)
            # The page sends the whole section: the values it shows elsewhere would be fixed here instead of inherited.
            data[section] = {k: v for k, v in checked.items() if k not in ON_GUARDRAILS.get(section, ())} | kept
    if level != "platform":
        # Only what is being saved: a stored value the platform has since tightened past never blocks other
        # sections (it is clamped when resolved).
        await _check_limits({k: v for k, v in data.items() if sections.get(k) is not None})
    old_url = ((before.get("mentis") or {}).get("url"))
    new_url = ((data.get("mentis") or {}).get("url"))
    if row is not None and row.mentis_key_enc and mentis_key is None and new_url and new_url != old_url:
        # The stored key was given for the old address: a new address needs the key again (or none).
        raise Invalid("mentis_key_required", "Enter the Mentis API key again for the new address.",
                      field="mentis_key")
    key_change: dict[str, Any] = {}
    if row is None:
        if version != 0:
            raise Conflict("version_conflict", "These settings were changed by someone else. Reload and try again.")
        row = AiSettings(level=level, tenant_id=tenant_id, organization_id=organization_id, data=data, version=1)
        if mentis_key:
            row.mentis_key_enc = crypto.encrypt(mentis_key)
            key_change = {"mentis_key": ["", "set"]}
        await _insert(db, row)
    else:
        values: dict[str, Any] = {"data": data, "version": AiSettings.version + 1}
        if mentis_key is not None:
            values["mentis_key_enc"] = crypto.encrypt(mentis_key) if mentis_key else None
            key_change = {"mentis_key": ["set" if row.mentis_key_enc else "", "set" if mentis_key else ""]}
        res = await db.execute(update(AiSettings).where(AiSettings.id == row.id, AiSettings.version == version)
                               .values(**values))
        if res.rowcount != 1:
            raise Conflict("version_conflict", "These settings were changed by someone else. Reload and try again.")
    changes = {**audit.diff(before, data), **key_change}
    if changes:
        name = await db.scalar(select(Organization.name).where(Organization.id == organization_id)) if organization_id else level
        await audit.record(db, actor, "ai.settings.updated", tenant_id=tenant_id, target_type="ai_settings",
                           target_id=organization_id or tenant_id or "platform", target_label=name, changes=changes)


async def _insert(db: AsyncSession, row: AiSettings) -> None:
    """The first settings of a level; someone else's saved meanwhile is a conflict, as for a change."""
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError as exc:
        raise Conflict("version_conflict", "These settings were changed by someone else. Reload and try again.") from exc


async def save_fields(db: AsyncSession, level: str, tenant_id: uuid.UUID | None, organization_id: uuid.UUID | None, *,
                      version: int, section: str, fields: dict[str, Any]) -> None:
    """Set single values of a section at this level (None: the level above's again); the others stay as they are. The
    caller writes the audit record."""
    row = await _row(db, level, tenant_id, organization_id)
    current = (await level_view(db, level, tenant_id, organization_id))["effective"][section]
    given = {k: v for k, v in fields.items() if v is not None}
    checked = _check(section, {**current, **given})
    if given:
        await _check_limits({section: checked}, set(given))
    own = {k: v for k, v in ((row.data if row else {}).get(section) or {}).items() if k not in fields}
    own |= {k: checked[k] for k in given}
    data = {k: v for k, v in (row.data if row else {}).items() if k != section} | ({section: own} if own else {})
    conflict = Conflict("version_conflict", "These settings were changed by someone else. Reload and try again.")
    if row is None:
        if version != 0:
            raise conflict
        await _insert(db, AiSettings(level=level, tenant_id=tenant_id, organization_id=organization_id, data=data, version=1))
        return
    res = await db.execute(update(AiSettings).where(AiSettings.id == row.id, AiSettings.version == version)
                           .values(data=data, version=AiSettings.version + 1)
                           .execution_options(synchronize_session="fetch"))
    if res.rowcount != 1:
        raise conflict


async def _check_limits(data: dict[str, Any], given: set[str] | None = None) -> None:
    """A tenant or organization cannot set limits above the platform's maximums. `given`: only the values being set."""
    platform = await _platform_row()
    enforced = resolve_rows(platform, None, None).enforced
    limits = data.get("limits")
    over_tokens = bool(enforced["max_tokens_per_day"]) and (
        not limits["tokens_per_day"] or limits["tokens_per_day"] > enforced["max_tokens_per_day"]) if limits else False
    over_analyses = bool(limits and enforced["max_analyses_per_hour"]) and (
        limits["analyses_per_hour"] > enforced["max_analyses_per_hour"])
    if given is not None:
        over_tokens, over_analyses = over_tokens and "tokens_per_day" in given, over_analyses and "analyses_per_hour" in given
    if over_analyses or over_tokens:
        raise Invalid("ai_limit_above_platform", "A limit is above the platform maximum.",
                      max_analyses_per_hour=enforced["max_analyses_per_hour"],
                      max_tokens_per_day=enforced["max_tokens_per_day"])
    data_section = data.get("data")
    if data_section and enforced["no_raw_logs"] and data_section["raw_logs"]:
        raise Invalid("ai_rule_enforced", "The platform does not allow raw logs.", rule="no_raw_logs")
