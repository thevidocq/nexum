"""Audit log: append-only records, hash-chained per tenant, written in the caller's transaction.

`record()` is called inside the same transaction as the change it describes, so a change without
its audit record cannot be committed. The chain per tenant (NULL = platform) is serialised with a
transaction-level advisory lock: concurrent writers wait for each other only within one tenant.
"""

import hashlib
import json
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import events
from app.core.logging import emit
from app.models import AuditRecord
from app.services.context import Actor

LABEL_MAX = 254  # characters of audit_log.target_label
SECRET_FIELDS = frozenset({"password", "password_hash", "totp_secret_enc", "token", "token_hash", "secret"})


def _chain_key(tenant_id: uuid.UUID | None) -> str:
    return f"audit:{tenant_id or 'platform'}"


def _canonical(rec: dict[str, Any]) -> bytes:
    return json.dumps(rec, sort_keys=True, separators=(",", ":"), default=str).encode()


def compute_hash(fields: dict[str, Any], prev_hash: str | None) -> str:
    return hashlib.sha256((prev_hash or "").encode() + b"|" + _canonical(fields)).hexdigest()


def hashed_fields(r: AuditRecord) -> dict[str, Any]:
    """The fields covered by the hash (everything except id, hash and prev_hash)."""
    return {
        "ts": r.ts.astimezone(UTC).isoformat(timespec="microseconds"),
        "tenant_id": str(r.tenant_id) if r.tenant_id else None,
        "actor_type": r.actor_type, "actor_id": str(r.actor_id) if r.actor_id else None,
        "actor_label": r.actor_label, "actor_ip": str(r.actor_ip) if r.actor_ip else None,
        "user_agent": r.user_agent, "session_ref": r.session_ref, "action": r.action,
        "target_type": r.target_type, "target_id": r.target_id, "target_label": r.target_label,
        "outcome": r.outcome, "changes": r.changes, "request_id": r.request_id,
    }


def diff(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    """Changed fields as {field: [old, new]}; secrets reported as [SET]/[CHANGED], never their value."""
    out: dict[str, Any] = {}
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        if key in SECRET_FIELDS:
            out[key] = "[CHANGED]" if old is not None else "[SET]"
        else:
            out[key] = [old, new]
    return out


async def record(
    db: AsyncSession,
    actor: Actor,
    action: str,
    *,
    tenant_id: uuid.UUID | None,
    outcome: str = "succeeded",
    target_type: str | None = None,
    target_id: object | None = None,
    target_label: str | None = None,
    changes: dict[str, Any] | None = None,
    log_fields: dict[str, Any] | None = None,
) -> AuditRecord:
    ev = events.get(action)
    if not ev.audit:
        raise ValueError(f"event {action} is not an audit event")
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": _chain_key(tenant_id)})
    prev = await db.scalar(
        select(AuditRecord.hash)
        .where(AuditRecord.tenant_id.is_(None) if tenant_id is None else AuditRecord.tenant_id == tenant_id)
        .order_by(AuditRecord.id.desc()).limit(1)
    )
    rec = AuditRecord(
        ts=datetime.now(UTC), tenant_id=tenant_id, actor_type=actor.actor_type, actor_id=actor.user_id,
        actor_label=actor.label, actor_ip=actor.ip, user_agent=(actor.user_agent or None) and actor.user_agent[:300],
        session_ref=actor.session_ref, action=action, target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        target_label=target_label[:LABEL_MAX] if target_label else target_label, outcome=outcome,
        changes=json.loads(json.dumps(changes, default=str)) if changes else None,
        request_id=actor.request_id, prev_hash=prev,
    )
    rec.hash = compute_hash(hashed_fields(rec), prev)
    db.add(rec)
    await db.flush()
    emit(action, tenant_id=tenant_id, actor_id=actor.user_id, target_type=target_type,
         target_id=rec.target_id, outcome=outcome, **(log_fields or {}))
    return rec


async def verify_chain(db: AsyncSession, tenant_id: uuid.UUID | None, batch: int = 5000) -> tuple[bool, int, int | None]:
    """Walk one chain. Returns (ok, records checked, id of the first broken record)."""
    prev: str | None = None
    last_id = 0
    checked = 0
    cond = AuditRecord.tenant_id.is_(None) if tenant_id is None else AuditRecord.tenant_id == tenant_id
    while True:
        rows = (await db.scalars(
            select(AuditRecord).where(cond, AuditRecord.id > last_id).order_by(AuditRecord.id).limit(batch)
        )).all()
        if not rows:
            return True, checked, None
        for r in rows:
            if r.prev_hash != prev or compute_hash(hashed_fields(r), prev) != r.hash:
                return False, checked, r.id
            prev = r.hash
            last_id = r.id
            checked += 1
