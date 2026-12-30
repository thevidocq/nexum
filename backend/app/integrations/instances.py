"""Integration instances: plugins enabled by the Super Admin, secrets, and running operations with the core's guards
(ported from Mentis, app/services/integrations/instances.py, to async sessions; same rules).

Guards on every call: the instance belongs to the organization of the request (callers check it), the plugin is
installed and enabled, arguments match the operation's declared parameters, the HTTP client only reads from the
instance's origins, results are capped, and an `integration.called` event goes to the logs (which integration,
which operation, which object; never search words or results). Plugins are synchronous: they run in a worker
thread, with no database session.
"""

import asyncio
import hashlib
import json
import re
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.connectors.contract import (
    ACTION_CONTEXT,
    PLAYBOOK,
    Action,
    Connector,
    ConnectorError,
    Context,
    Operation,
    Record,
)
from app.core import crypto
from app.core.logging import emit, emit_error
from app.core.storable import storable
from app.integrations import health, registry
from app.integrations.http import SafeHttp
from app.integrations.public_values import NotPublic, only_public, shortened
from app.models import Integration, PlatformSetting

KEY = "integrations"          # platform setting: {"enabled": ["servicenow", ...], "allow_private": false}
MAX_RECORDS = 10              # per operation
MAX_PLAYBOOKS = 100           # the list an analyst chooses from (never given to a model)
MAX_TEXT = 3000               # characters of long text per record
MAX_FIELDS = 30

# OAuth tokens and similar per instance, dropped when the configuration changes.
_state: dict[uuid.UUID, tuple[str, dict]] = {}

# Plugin calls running at once in this process: a slow or hostile server cannot take every thread.
MAX_CONCURRENT = 6
_slots = threading.BoundedSemaphore(MAX_CONCURRENT)
SLOT_WAIT = 10  # seconds


class IntegrationFailed(Exception):
    """An operation failed. `public` is a plain message for the analyst; `detail` goes to the logs. `code`: what
    failed (docs/LOGGING.md); `unknown_outcome` for an action that left without a readable answer, `busy` for a call that
    never left."""

    def __init__(self, public: str, detail: str, code: str = "failed"):
        super().__init__(detail)
        self.public = public
        self.detail = detail
        self.code = code


class _Busy(ConnectorError):
    """No free place: nothing was sent."""


# --- Plugins enabled by the Super Admin -----------------------------------------------------

async def setting(db: AsyncSession) -> tuple[dict, int]:
    row = await db.get(PlatformSetting, KEY)
    return (dict(row.value or {}), row.version) if row else ({}, 0)


async def enabled_plugins(db: AsyncSession) -> set[str]:
    value, _ = await setting(db)
    return {n for n in value.get("enabled", []) if isinstance(n, str)}


async def allow_private(db: AsyncSession) -> bool:
    """Private network addresses and plain HTTP for integrations (on-premise systems): off by default."""
    value, _ = await setting(db)
    return value.get("allow_private") is True


async def save_setting(db: AsyncSession, value: dict, version: int) -> None:
    """Saved with optimistic locking (version 0: not yet stored)."""
    from app.core.errors import Conflict

    if version == 0:
        if await db.get(PlatformSetting, KEY) is not None:
            raise Conflict("version_conflict", "Changed by someone else. Reload and try again.")
        db.add(PlatformSetting(key=KEY, value=value, version=1))
        await db.flush()
        return
    res = await db.execute(update(PlatformSetting).where(PlatformSetting.key == KEY, PlatformSetting.version == version)
                           .values(value=value, version=PlatformSetting.version + 1))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "Changed by someone else. Reload and try again.")


async def usable_connector(db: AsyncSession, plugin: str) -> Connector | None:
    """The plugin, if it is installed and enabled."""
    c = registry.get(plugin)
    return c if c is not None and plugin in await enabled_plugins(db) else None


# --- Secrets --------------------------------------------------------------------------------

def secrets_of(inst: Integration) -> dict:
    if not inst.secrets_enc:
        return {}
    raw = crypto.decrypt(inst.secrets_enc)
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    return data if isinstance(data, dict) else {}


def readable_secrets(inst: Integration) -> dict:
    """The secrets, or none when the server's key no longer opens them: the form then asks for them again."""
    try:
        return secrets_of(inst)
    except crypto.SecretUnreadable:
        return {}


def _secrets_for(inst: Integration, label: str) -> dict:
    try:
        return secrets_of(inst)
    except crypto.SecretUnreadable:
        raise IntegrationFailed(f"{label}: the stored credentials cannot be read, enter them again",
                                "secret unreadable", "credentials_unreadable") from None


def store_secrets(inst: Integration, secrets: dict) -> None:
    inst.secrets_enc = crypto.encrypt(json.dumps(secrets)) if secrets else None
    if inst.id is not None:
        _state.pop(inst.id, None)


def _redact(text: str, secrets: dict) -> str:
    for v in secrets.values():
        if isinstance(v, str) and len(v) >= 4:
            text = text.replace(v, "[redacted]")
    return text


# --- Which instances an investigation may use ---------------------------------------------

async def usable(db: AsyncSession, organization_id: uuid.UUID) -> list[tuple[Integration, Connector]]:
    """The organization's instances that can be used now (enabled, plugin installed and enabled)."""
    on = await enabled_plugins(db)
    out = []
    for inst in await db.scalars(select(Integration).where(Integration.organization_id == organization_id,
                                                           Integration.enabled.is_(True)).order_by(Integration.name)):
        c = registry.get(inst.plugin)
        if c is not None and inst.plugin in on:
            out.append((inst, c))
    return out


# --- Running operations ---------------------------------------------------------------------

def check_args(op: Operation | Action, args: dict) -> dict:
    """Only declared parameters, as text, matching their pattern. Raises ValueError."""
    if not isinstance(args, dict):
        raise ValueError("arguments must be an object")
    clean = {}
    for name, spec in op.params.items():
        value = args.get(name)
        if value is None or (isinstance(value, str) and not value.strip()):
            if spec.required:
                raise ValueError(f"missing {name}")
            continue
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise ValueError(f"{name} must be text")
        value = " ".join(str(value).replace("\x00", "").split())
        if len(value) > spec.max_length:
            raise ValueError(f"{name} too long")
        if spec.pattern and not re.fullmatch(spec.pattern, value):
            raise ValueError(f"{name} has an invalid format")
        clean[name] = value
    return clean


def _fingerprint(inst: Integration) -> str:
    return hashlib.sha256(json.dumps([inst.plugin, inst.config, inst.secrets_enc], sort_keys=True,
                                     default=str).encode()).hexdigest()


def _context(inst: Integration, c: Connector, secrets: dict, timeout: float, private: bool,
             writes: bool = False) -> tuple[Context, SafeHttp]:
    fp = _fingerprint(inst)
    saved = _state.get(inst.id)
    state = saved[1] if saved and saved[0] == fp else {}
    _state[inst.id] = (fp, state)
    config = inst.config or {}
    http = SafeHttp(c.manifest.label, c.origins(config), c.read_posts(config), timeout=timeout,
                    deadline=2 * timeout, allow_private=private, write_posts=c.write_posts(config) if writes else None)
    return Context(config=dict(inst.config or {}), secrets=secrets, http=http, state=state), http


def _web(url: Any) -> bool:
    """A link the analyst may open: http(s), no spaces or brackets that would break Markdown."""
    return (isinstance(url, str) and len(url) <= 1000 and url.lower().startswith(("https://", "http://"))
            and not any(ch in url for ch in " \t\r\n<>()[]\"'`\\"))


def _clean(records: list[Record], limit: int = MAX_RECORDS) -> list[Record]:
    out = []
    records = list(records or [])
    for r in records[:limit]:
        if not isinstance(r, Record):
            continue
        fields = {str(k)[:60]: storable(str(v)[:500]) + ("…" if len(str(v)) > 500 else "")
                  for k, v in list((r.fields or {}).items())[:MAX_FIELDS] if v not in (None, "")}
        text = storable(r.text or "")
        links = {str(k)[:80]: v for k, v in list((r.links or {}).items())[:5] if _web(v)}
        out.append(Record(kind=r.kind, id=storable(str(r.id)[:200]), title=storable(str(r.title or "")[:300]), fields=fields,
                          text=text[:MAX_TEXT] + ("…" if len(text) > MAX_TEXT else "") if text else None,
                          url=r.url if _web(r.url) else None, links=links,
                          updated=str(r.updated)[:40] if r.updated else None))
    more = len(records) > limit or any(getattr(r, "more", False) for r in records[:limit])
    if more and out:  # the model must not count a cut list as complete, nor the analyst
        last = out[-1]
        last.more = True
        last.text = (last.text or "") + f"\n(Only the first {len(out)} results were read; there are more.)"
    return out


def _public(e: Exception, label: str, product: str = "", otherwise: str = "could not be read right now") -> str:
    if isinstance(e, ConnectorError) and e.public:
        text = str(e)
        if product and text.startswith(product) and not text.startswith(label):
            return label + text[len(product):]
        return text if text.startswith(label) else f"{label}: {text}"
    return f"{label} {otherwise}"


def _code(e: Exception, http: SafeHttp | None) -> str:
    """What failed, from what the client saw: a plugin's words are its own."""
    if isinstance(e, _Busy):
        return "busy"
    if http is not None and http.unsure and not getattr(e, "not_started", False):
        return "unknown_outcome"
    if http is None or not isinstance(e, ConnectorError):
        return "failed"
    if http.last_status in (401, 403):
        return "permission_denied"
    if http.last_status == 429:
        return "rate_limited"
    return "unreachable" if http.last_status is None and http.requests else "failed"


@dataclass
class _Call:
    """The client of one call, kept to know afterwards what left and what came back."""

    http: SafeHttp | None = None


def record_dict(r: Record) -> dict[str, Any]:
    return {"kind": r.kind, "id": r.id, "title": r.title, "url": r.url, "fields": r.fields, "text": r.text,
            "updated": r.updated, "links": r.links, "more": r.more}


def _run_sync(call: _Call, inst: Integration, c: Connector, operation: str, clean: dict, secrets: dict, private: bool,
              timeout: float) -> tuple[list[Record], int]:
    if not _slots.acquire(timeout=SLOT_WAIT):
        raise _Busy(f"{c.manifest.label}: too many lookups running, try again in a moment", public=True)
    try:
        ctx, call.http = _context(inst, c, secrets, timeout, private)  # an address the plugin cannot read raises too
        op = c.operation(operation)
        limit = MAX_PLAYBOOKS if op is not None and op.returns == PLAYBOOK else MAX_RECORDS
        return _clean(c.run(ctx, operation, clean), limit), call.http.requests
    finally:
        _slots.release()


async def run(db: AsyncSession, inst: Integration, c: Connector, operation: str, args: dict, *,
              purpose: str = "investigation", seconds: float = 15) -> list[Record]:
    """Runs one read operation. Raises IntegrationFailed (with a public message)."""
    op = c.operation(operation)
    label = f"{c.manifest.label} ({inst.name})"
    if op is None:
        raise IntegrationFailed(f"{label}: unknown operation", f"unknown operation {operation}")
    try:
        clean = check_args(op, args)
    except ValueError as e:
        raise IntegrationFailed(f"{label}: {e}", f"invalid arguments: {e}", "invalid_arguments") from None
    if c.manifest.external:
        try:
            clean = only_public(clean)
        except NotPublic:
            raise IntegrationFailed(f"{label} is outside the organization: internal names and addresses are not sent to it",
                                    "internal value", "internal_value") from None
    secrets = _secrets_for(inst, label)
    private = await allow_private(db)
    t0 = time.perf_counter()
    call = _Call()
    fields = {"integration_id": str(inst.id), "plugin": inst.plugin, "operation": operation, "purpose": purpose,
              "object": {k: v for k, v in clean.items() if op.params[k].identifier}}
    try:
        records, requests = await asyncio.to_thread(_run_sync, call, inst, c, operation, clean, secrets, private, seconds)
    except Exception as e:  # noqa: BLE001 - a plugin error must never break the investigation
        cause = _redact(str(e), secrets)[:300]
        code = _code(e, call.http)
        emit("integration.called", outcome="failed", cause=cause, error_code=code,
             latency_ms=round((time.perf_counter() - t0) * 1000), **fields)
        _unexpected(e, "integration.called", fields)
        await health.failed(inst, c, code)
        raise IntegrationFailed(_public(e, label, c.manifest.label), cause, code) from None
    emit("integration.called", outcome="succeeded", records=len(records), requests=requests,
         latency_ms=round((time.perf_counter() - t0) * 1000), **fields)
    await health.answered(inst)
    return records


def notice(c: Connector, operation: str, args: dict) -> str:
    """Said beside the answer, also an empty one, when what was asked is not what was sent."""
    op = c.operation(operation)
    if op is None or not c.manifest.external:
        return ""
    clean = check_args(op, args)
    return shortened(clean, only_public(clean))


def _unexpected(e: Exception, event: str, fields: dict) -> None:
    """A fault of the plugin's code, with its trace; a failure of the product has its line already."""
    if not isinstance(e, ConnectorError):
        emit_error(event, e, **{k: v for k, v in fields.items() if k != "object"})


def _test_sync(call: _Call, inst: Integration, c: Connector, secrets: dict, private: bool, timeout: float) -> str:
    if not _slots.acquire(timeout=SLOT_WAIT):
        raise _Busy(f"{c.manifest.label}: too many lookups running, try again in a moment", public=True)
    try:
        ctx, call.http = _context(inst, c, secrets, timeout, private)
        return str(c.test_connection(ctx))[:200]
    finally:
        _slots.release()


async def test(db: AsyncSession, inst: Integration, c: Connector, seconds: float = 15) -> tuple[bool, str]:
    """(ok, detail) for the admin: a public message on failure, never secrets or reply bodies."""
    try:
        secrets = _secrets_for(inst, c.manifest.label)
    except IntegrationFailed as e:
        return False, e.public
    call = _Call()
    try:
        detail = await asyncio.to_thread(_test_sync, call, inst, c, secrets, await allow_private(db), seconds)
    except Exception as e:  # noqa: BLE001 - said to the administrator
        _unexpected(e, "integration.called", {"integration_id": str(inst.id), "plugin": inst.plugin, "purpose": "test"})
        await health.failed(inst, c, _code(e, call.http))
        # Internal and private destinations are refused before any request, so the detail is safe to show.
        return False, (_redact(str(e), secrets)[:300] if isinstance(e, ConnectorError)
                       else f"{c.manifest.label}: the plugin failed (see the API logs)")
    await health.answered(inst)
    return True, detail


# --- Approved actions (Nexum: SOAR playbooks) ------------------------------------------------

def _act_sync(call: _Call, inst: Integration, c: Connector, action: str, args: dict, secrets: dict, private: bool,
              timeout: float) -> Record:
    if not _slots.acquire(timeout=SLOT_WAIT):
        raise _Busy(f"{c.manifest.label}: too many calls running, try again in a moment", public=True)
    try:
        ctx, call.http = _context(inst, c, secrets, timeout, private, writes=True)
        result = c.act(ctx, action, args)
        if not isinstance(result, Record):
            raise ConnectorError(f"{c.manifest.label}: the plugin returned no run", retryable=False)
        [clean] = _clean([result]) or [Record(kind="run", id="", title="")]
        return clean
    finally:
        _slots.release()


async def act(db: AsyncSession, inst: Integration, c: Connector, action: str, args: dict, context: dict,
              *, seconds: float = 30) -> Record:
    """Runs one approved action (the caller is the outbox: once, never retried on its own). `args` are the
    action's declared parameters, `context` the alarm's (ACTION_CONTEXT). Raises IntegrationFailed: code
    `unknown_outcome` when the request left and no refusal came back, `busy` when nothing left."""
    spec = c.action(action)
    label = f"{c.manifest.label} ({inst.name})"
    if spec is None:
        raise IntegrationFailed(f"{label}: unknown action", f"unknown action {action}")
    try:
        clean = check_args(spec, args)
    except ValueError as e:
        raise IntegrationFailed(f"{label}: {e}", f"invalid arguments: {e}", "invalid_arguments") from None
    clean.update({k: str(context.get(k) or "")[:2000] for k in ACTION_CONTEXT})
    secrets = _secrets_for(inst, label)
    private = await allow_private(db)
    t0 = time.perf_counter()
    call = _Call()
    fields = {"integration_id": str(inst.id), "plugin": inst.plugin, "action": action,
              "object": {k: v for k, v in clean.items() if k in spec.params and spec.params[k].identifier}}
    try:
        result = await asyncio.to_thread(_act_sync, call, inst, c, action, clean, secrets, private, seconds)
    except Exception as e:  # noqa: BLE001 - reported to the analyst, never raised further
        cause = _redact(str(e), secrets)[:300]
        code = _code(e, call.http)
        emit("integration.action", outcome="failed", cause=cause, error_code=code,
             latency_ms=round((time.perf_counter() - t0) * 1000), **fields)
        _unexpected(e, "integration.action", fields)
        raise IntegrationFailed(_public(e, label, c.manifest.label, "did not start the playbook"), cause, code) from None
    emit("integration.action", outcome="succeeded", run_id=result.id[:80],
         latency_ms=round((time.perf_counter() - t0) * 1000), **fields)
    return result
