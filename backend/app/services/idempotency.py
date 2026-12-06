"""Idempotency keys for creating requests (docs/RELIABILITY.md, *User interface*).

A client sends `Idempotency-Key: <uuid>` on a creating POST. The first request stores its result in the
same transaction as what it created; a replay (network retry, double click) gets the stored result back
instead of creating a second object. Keys are kept 24 hours.
"""

import json
import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import Invalid
from app.models import IdempotencyKey

_KEY = re.compile(r"^[A-Za-z0-9._:-]{16,80}$")


def check_key(key: str | None) -> str | None:
    if key is None:
        return None
    if not _KEY.match(key):
        raise Invalid("invalid_idempotency_key", "The Idempotency-Key header is not valid.")
    return key


async def lookup(db: AsyncSession, user_id: uuid.UUID, key: str, request: str) -> tuple[int, Any] | None:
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
