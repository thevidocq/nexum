"""Idempotency keys for creating requests (docs/RELIABILITY.md, *User interface*).

A client sends `Idempotency-Key: <uuid>` on a creating POST. The first request stores its result in the
same transaction as what it created; a replay (network retry, double click) gets the stored result back
instead of creating a second object. The same key with other content is refused (422): the answer would be about
something else. Keys are kept 24 hours.
"""

import hashlib
import hmac
import json
import re
import uuid
from typing import Any

from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import Invalid
from app.models import IdempotencyKey

_KEY = re.compile(r"^[A-Za-z0-9._:-]{16,80}$")


def check_key(key: str | None) -> str | None:
    if key is None:
        return None
    if not _KEY.match(key):
        raise Invalid("invalid_idempotency_key", "The Idempotency-Key header is not valid.")
    return key


def signature(method: str, path: str, body: BaseModel) -> str:
    """What a key belongs to: the route and the content, as a keyed digest (a connector's holds its secrets)."""
    content = json.dumps(body.model_dump(), default=str)  # ASCII: a text that cannot be stored is refused later, in words
    digest = hmac.new(("nexum-idempotency:" + get_settings().secret_key).encode(), content.encode(),
                      hashlib.sha256).hexdigest()
    return f"{method} {path} {digest[:32]}"


async def lookup(db: AsyncSession, user_id: uuid.UUID, key: str, request: str) -> tuple[int, Any] | None:
    """The stored answer. The key is the caller's until its transaction ends: a second request with it, sent while the
    first is under way (a double click), waits here and finds the first one's answer."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"idempotency:{user_id}:{key}"})
    rec = await db.scalar(select(IdempotencyKey).where(IdempotencyKey.key == key, IdempotencyKey.user_id == user_id))
    if rec is None:
        return None
    if rec.request != request:
        raise Invalid("idempotency_key_reused", "This Idempotency-Key was used for another request.")
    return rec.status_code, rec.response


async def store(db: AsyncSession, user_id: uuid.UUID, tenant_id: uuid.UUID | None, key: str, request: str,
                status_code: int, response: Any) -> None:
    db.add(IdempotencyKey(key=key, user_id=user_id, tenant_id=tenant_id, request=request, status_code=status_code,
                          response=json.loads(json.dumps(response, default=str))))
