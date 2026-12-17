"""Single-use links: invitations and password resets."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.config import get_settings
from app.core.errors import AppError
from app.models import User, UserToken

PATHS = {"invite": "/invite", "reset": "/reset-password"}


def _ttl(purpose: str) -> timedelta:
    s = get_settings()
    return timedelta(hours=s.invitation_ttl_hours) if purpose == "invite" else timedelta(minutes=s.password_reset_ttl_minutes)


async def issue(db: AsyncSession, user: User, purpose: str, created_by: uuid.UUID | None) -> tuple[str, datetime]:
    """Create a link (older unused links of the same purpose stop working). Returns (url, expires_at)."""
    await db.execute(delete(UserToken).where(UserToken.user_id == user.id, UserToken.purpose == purpose,
                                             UserToken.used_at.is_(None)))
    token = security.new_token()
    expires = datetime.now(UTC) + _ttl(purpose)
    db.add(UserToken(user_id=user.id, tenant_id=user.tenant_id, purpose=purpose,
                     token_hash=security.hash_token(token), expires_at=expires, created_by=created_by))
    await db.flush()
    return f"{get_settings().public_url.rstrip('/')}{PATHS[purpose]}#token={token}", expires


async def consume(db: AsyncSession, token: str, purpose: str) -> User:
    """Mark the link used and return its user. Atomic: a link works once even under concurrent use."""
    row = (await db.execute(
        update(UserToken)
        .where(UserToken.token_hash == security.hash_token(token), UserToken.purpose == purpose,
               UserToken.used_at.is_(None), UserToken.expires_at > datetime.now(UTC))
        .values(used_at=datetime.now(UTC))
        .returning(UserToken.user_id)
    )).first()
    if row is None:
        raise AppError("link_invalid", "This link is not valid or has expired. Ask an administrator for a new one.", 400)
    user = await db.scalar(select(User).where(User.id == row.user_id))
    if user is None or user.status == "disabled":
        raise AppError("link_invalid", "This link is not valid or has expired. Ask an administrator for a new one.", 400)
    return user


async def peek(db: AsyncSession, token: str, purpose: str) -> User | None:
    """The user of a valid link, without using it (to show who is being invited)."""
    tok = await db.scalar(select(UserToken).where(
        UserToken.token_hash == security.hash_token(token), UserToken.purpose == purpose,
        UserToken.used_at.is_(None), UserToken.expires_at > datetime.now(UTC)))
    if tok is None:
        return None
    return await db.get(User, tok.user_id)


async def withdraw(db: AsyncSession, user_id: uuid.UUID, purpose: str) -> None:
    """Unused links of the user for this purpose stop working (a password changed, an account disabled)."""
    await db.execute(delete(UserToken).where(UserToken.user_id == user_id, UserToken.purpose == purpose,
                                             UserToken.used_at.is_(None)))
