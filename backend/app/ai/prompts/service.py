"""Versions of the prompts on two levels (platform, tenant) and the texts in force for a run.

The text in force: the tenant's active version, else the platform's, else the original of the release. A version is
never changed or deleted: saving adds one and makes it active, restoring makes an earlier one (or none) active."""

import json
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.prompts import template, tool_text
from app.ai.prompts.catalog import CATALOG, MAX_CHARS, Prompt, digest
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.errors import Conflict, Invalid, NotFound
from app.models import PromptVersion
from app.services import audit
from app.services.context import Actor

NOTE_MAX = 300


@dataclass(frozen=True)
class Prompts:
    """The texts in force for a run: the customized ones, over the originals."""

    custom: Mapping[str, PromptVersion] = field(default_factory=dict)

    def text(self, key: str) -> str:
        return self.custom[key].text if key in self.custom else CATALOG[key].original

    def render(self, key: str, values: Mapping[str, Any] | None = None, conditions: Collection[str] = ()) -> str:
        """What is sent: the text filled in, then the security rules of this prompt."""
        locked = CATALOG[key].locked
        return template.render(self.text(key), values or {}, conditions) + (f"\n\n{locked}" if locked else "")

    def tool(self, tool: dict[str, Any], values: Mapping[str, Any] | None = None) -> dict[str, Any]:
        texts = {path: template.render(t, values or {}) for path, t in tool_text.parse(self.text(f"tool.{tool['name']}")).items()}
        return tool_text.describe(tool, texts)

    def record(self) -> dict[str, Any]:
        """For the run: which prompts were customized, and with which version."""
        return {"release": get_settings().version,
                "custom": [{"key": k, "level": "tenant" if v.tenant_id else "platform", "version": v.number}
                           for k, v in sorted(self.custom.items())]}


ORIGINAL = Prompts()


def _owned(tenant_id: uuid.UUID | None):
    return PromptVersion.tenant_id.is_(None) if tenant_id is None else PromptVersion.tenant_id == tenant_id


async def _active(db: AsyncSession, tenant_id: uuid.UUID | None) -> dict[str, PromptVersion]:
    rows = (await db.scalars(select(PromptVersion).where(_owned(tenant_id), PromptVersion.active))).all()
    return {r.key: r for r in rows if r.key in CATALOG}  # a prompt a later release dropped is left aside


async def _platform_active() -> dict[str, PromptVersion]:
    async with session_scope("platform") as pdb:
        return await _active(pdb, None)


async def load(db: AsyncSession, tenant_id: uuid.UUID) -> Prompts:
    """The texts in force for a tenant. `db` is in that tenant's scope."""
    return Prompts({**await _platform_active(), **await _active(db, tenant_id)})


def find(key: str) -> Prompt:
    if key not in CATALOG:
        raise NotFound("prompt_not_found", "Prompt not found.")
    return CATALOG[key]


def _tool_of(prompt: Prompt) -> dict[str, Any]:
    from app.investigation.tools import TOOLS  # the investigation builds on this package
    return TOOLS[prompt.tool or ""]


def check(prompt: Prompt, value: str) -> str:
    value = value.replace("\r\n", "\n").strip()
    if not value or len(value) > MAX_CHARS:
        raise Invalid("invalid_prompt_text", f"The text must be 1 to {MAX_CHARS} characters.", field="text")
    template.check(value, prompt.variables, prompt.conditions, prompt.required)
    if prompt.tool:
        tool_text.check(value, _tool_of(prompt))
    return value


async def _inherited(tenant_id: uuid.UUID | None) -> dict[str, PromptVersion]:
    """What a level gets when it has no version of its own active: nothing above the platform but the originals."""
    return await _platform_active() if tenant_id else {}


def _base_text(prompt: Prompt, above: Mapping[str, PromptVersion]) -> str:
    return above[prompt.key].text if prompt.key in above else prompt.original


async def overview(db: AsyncSession, tenant_id: uuid.UUID | None) -> list[dict[str, Any]]:
    """Every prompt with the text in force at this level: whose it is, its version, date and author."""
    own, above = await _active(db, tenant_id), await _inherited(tenant_id)
    out = []
    for p in CATALOG.values():
        v = own.get(p.key) or above.get(p.key)
        out.append({"key": p.key, "group": p.group,
                    "source": "own" if p.key in own else "platform" if p.key in above else "original",
                    "version": v.number if v else None, "changed_at": v.created_at if v else None,
                    "author": v.author_label if v else None,
                    "base_changed": p.key in own and own[p.key].base_hash != digest(_base_text(p, above))})
    return out


def _revision(versions: list[PromptVersion]) -> str:
    """What the page saw: a save or a restore made on an older view is refused."""
    active = next((v.number for v in versions if v.active), 0)
    return f"{max((v.number for v in versions), default=0)}.{active}"


async def _versions(db: AsyncSession, tenant_id: uuid.UUID | None, key: str) -> list[PromptVersion]:
    return list((await db.scalars(select(PromptVersion).where(_owned(tenant_id), PromptVersion.key == key)
                                  .order_by(PromptVersion.number.desc()))).all())


async def detail(db: AsyncSession, tenant_id: uuid.UUID | None, key: str) -> dict[str, Any]:
    p = find(key)
    versions, above = await _versions(db, tenant_id, key), await _inherited(tenant_id)
    active = next((v for v in versions if v.active), None)
    base = _base_text(p, above)
    return {"key": p.key, "group": p.group, "text": active.text if active else base,
            "base": {"level": "platform" if key in above else "original", "text": base,
                     "version": above[key].number if key in above else None},
            "release": get_settings().version,
            "active": active.number if active else None, "revision": _revision(versions),
            "base_changed": bool(active and active.base_hash != digest(base)),
            "locked": p.locked, "variables": list(p.variables), "conditions": list(p.conditions),
            "versions": [{"number": v.number, "text": v.text, "note": v.note, "author": v.author_label,
                          "created_at": v.created_at, "active": v.active} for v in versions]}


async def _lock(db: AsyncSession, tenant_id: uuid.UUID | None, key: str, revision: str) -> list[PromptVersion]:
    """One change of a prompt at a time per owner, and only on the versions its author saw."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                     {"k": f"prompt:{tenant_id or 'platform'}:{key}"})
    versions = await _versions(db, tenant_id, key)
    if _revision(versions) != revision:
        raise Conflict("version_conflict", "This prompt was changed by someone else. Reload and try again.")
    return versions


async def _deactivate(db: AsyncSession, tenant_id: uuid.UUID | None, key: str) -> None:
    await db.execute(update(PromptVersion).where(_owned(tenant_id), PromptVersion.key == key, PromptVersion.active)
                     .values(active=False))


async def save(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID | None, key: str, *, value: str,
               note: str | None, revision: str) -> None:
    """A new version, in force from the next investigation."""
    p = find(key)
    value, note = check(p, value), (note or "").strip()[:NOTE_MAX] or None
    versions = await _lock(db, tenant_id, key, revision)
    base = _base_text(p, await _inherited(tenant_id))
    before = next((v for v in versions if v.active), None)
    if value == (before.text if before else base):
        raise Invalid("prompt_unchanged", "The text is the one already in use.", field="text")
    number = max((v.number for v in versions), default=0) + 1
    await _deactivate(db, tenant_id, key)
    row = PromptVersion(tenant_id=tenant_id, key=key, number=number, text=value, note=note, active=True,
                        base_hash=digest(base), author_id=actor.user_id, author_label=actor.name or actor.label or "user")
    db.add(row)
    await db.flush()
    await audit.record(db, actor, "ai.prompt.saved", tenant_id=tenant_id, target_type="prompt", target_id=row.id,
                       target_label=key, changes={"version": [before.number if before else None, number], "note": note,
                                                  "digest": digest(value)})


async def activate(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID | None, key: str, *, number: int | None,
                   revision: str) -> None:
    """An earlier version back in force, or (None) the text of the level above."""
    find(key)
    versions = await _lock(db, tenant_id, key, revision)
    before = next((v.number for v in versions if v.active), None)
    target = next((v for v in versions if v.number == number), None)
    if number is not None and target is None:
        raise NotFound("prompt_version_not_found", "Version not found.")
    if number == before:
        return
    if target is not None:
        check(CATALOG[key], target.text)  # an old text may not suit this release any more
    await _deactivate(db, tenant_id, key)
    if target is not None:
        await db.execute(update(PromptVersion).where(PromptVersion.id == target.id).values(active=True))
    await db.flush()
    await audit.record(db, actor, "ai.prompt.activated", tenant_id=tenant_id, target_type="prompt",
                       target_id=target.id if target else None, target_label=key, changes={"version": [before, number]})


EXAMPLES: dict[str, str] = {
    "organization": "Example Bank", "language": "English", "source": "EXAMPLE-SENTINEL (sentinel)",
    "query_language": "KQL", "query_example": '<table> | where <column> == "value" | take 50',
    "allowed_tables": "any table of the source", "max_window_hours": "72", "max_rows": "100",
    "max_queries": "10", "tables": "SigninLogs, DeviceProcessEvents, SecurityEvent",
    "tools": "query_source, describe_table, integration_lookup, related_alarms, threat_guidance, propose_verdict",
    "request": "Check whether the same file ran on other hosts.", "questions": '["Which process started the file?"]',
    "title": "Unsigned binary executed from %TEMP%", "category": "malware_execution",
    "hypothesis": "A user may have run a malicious file.", "items": "host WS-0012; account m.rossi",
    "draft": "An unsigned file ran once on WS-0012.", "integrations": "- EDR: CrowdStrike (edr). Operations: get_device",
}
PREVIEW_CONDITIONS = {"knowledge", "source_queryable", "tables_known", "integrations", "mentis"}


def preview(key: str, value: str) -> str:
    """The text as it is sent, with example values: the security rules in it, the tool as the model receives it."""
    p = find(key)
    row = PromptVersion(key=key, number=0, text=check(p, value))
    prompts = Prompts({key: row})
    if p.tool:
        return json.dumps(prompts.tool(_tool_of(p), EXAMPLES), ensure_ascii=False, indent=2)
    return prompts.render(key, EXAMPLES, PREVIEW_CONDITIONS)
