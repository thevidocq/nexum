"""Sign-in (password, then TOTP), sessions, lockout.

Runs in platform scope: the tenant is not known before the user is. Every outcome is audited and
committed here, failures included, before the caller sees an error.
"""

import io
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import segno
from sqlalchemy import and_, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto, security
from app.core.config import get_settings
from app.core.errors import AppError, NotAuthenticated
from app.models import AuthSession, Tenant, User
from app.services import audit
from app.services.context import Actor

INVALID = ("invalid_credentials", "Invalid e-mail or password.")
LAST_SEEN_RESOLUTION = timedelta(minutes=5)


def now() -> datetime:
    return datetime.now(UTC)


@dataclass
class PasswordStep:
    challenge: str
    enroll: bool
    otpauth_uri: str | None = None
    secret: str | None = None
    qr_svg: str | None = None


@dataclass
class SignedIn:
    token: str
    user: User


def _actor_for(user: User, actor: Actor) -> Actor:
    return Actor(user_id=user.id, tenant_id=user.tenant_id, role=user.role, label=user.email, ip=actor.ip,
                 user_agent=actor.user_agent, request_id=actor.request_id)


async def _tenant_active(db: AsyncSession, user: User) -> bool:
    if user.tenant_id is None:
        return True
    tenant = (await db.execute(select(Tenant.status, Tenant.simulated).where(Tenant.id == user.tenant_id))).one_or_none()
    # The accounts of a simulation have no second factor: with the simulator off nobody signs in with them.
    return tenant is not None and tenant.status == "active" and (not tenant.simulated or get_settings().simulator_enabled)


async def register_failure(db: AsyncSession, user: User, actor: Actor, reason: str) -> None:
    s = get_settings()
    row = (await db.execute(
        update(User).where(User.id == user.id)
        .values(failed_logins=User.failed_logins + 1)
        .returning(User.failed_logins)
    )).one()
    a = _actor_for(user, actor)
    await audit.record(db, a, "auth.login.failed", tenant_id=user.tenant_id, outcome="failed",
                       target_type="user", target_id=user.id, target_label=user.email, changes={"reason": reason})
    if row.failed_logins >= s.max_failed_logins:
        await db.execute(update(User).where(User.id == user.id).values(
            locked_until=now() + timedelta(minutes=s.lockout_minutes), failed_logins=0))
        await audit.record(db, a, "auth.login.locked", tenant_id=user.tenant_id, outcome="denied",
                           target_type="user", target_id=user.id, target_label=user.email,
                           changes={"minutes": s.lockout_minutes})
    await db.commit()


def locked(user: User) -> bool:
    return user.locked_until is not None and user.locked_until > now()


def _qr_svg(uri: str) -> str:
    buf = io.BytesIO()
    segno.make(uri, error="m").save(buf, kind="svg", scale=4, border=2, dark="#0D1117", light="#FFFFFF",
                                    xmldecl=False, svgns=True)
    return buf.getvalue().decode()


async def password_step(db: AsyncSession, email: str, password: str, actor: Actor) -> PasswordStep | SignedIn:
    s = get_settings()
    user = await db.scalar(select(User).where(func.lower(User.email) == email.strip().lower()))
    if user is None or user.status != "active":
        security.verify_password(password, None)  # same cost as a real check
        raise AppError(*INVALID, status_code=401)
    if locked(user):
        # The password is checked anyway (same cost and answer as an unknown account): only who knows it learns
        # that the account is locked.
        right = security.verify_password(password, user.password_hash)
        await audit.record(db, _actor_for(user, actor), "auth.login.failed", tenant_id=user.tenant_id,
                           outcome="denied", target_type="user", target_id=user.id, target_label=user.email,
                           changes={"reason": "locked"})
        await db.commit()
        if not right:
            raise AppError(*INVALID, status_code=401)
        raise AppError("account_locked", "Too many failed attempts. Try again later.", 423)
    if not security.verify_password(password, user.password_hash):
        await register_failure(db, user, actor, "password")
        raise AppError(*INVALID, status_code=401)
    if not await _tenant_active(db, user):
        raise AppError("tenant_suspended", "Your tenant's access is suspended.", 403)

    if not user.mfa_required:
        return SignedIn(await _create_session(db, user, actor), user)

    mark = security.password_mark(s.secret_key, user.password_hash)
    if user.totp_enabled:
        challenge = security.sign_challenge(s.secret_key, str(user.id), "mfa", s.mfa_challenge_ttl_seconds, mark)
        return PasswordStep(challenge=challenge, enroll=False)

    # First sign-in: a new secret, stored encrypted, activated by the first valid code.
    secret = security.new_totp_secret()
    await db.execute(update(User).where(User.id == user.id).values(
        totp_secret_enc=crypto.encrypt(secret), totp_last_step=None))
    await db.commit()
    uri = security.totp_uri(secret, user.email, s.totp_issuer)
    challenge = security.sign_challenge(s.secret_key, str(user.id), "enroll", s.mfa_challenge_ttl_seconds, mark)
    return PasswordStep(challenge=challenge, enroll=True, otpauth_uri=uri, secret=secret, qr_svg=_qr_svg(uri))


async def mfa_step(db: AsyncSession, challenge: str, code: str, actor: Actor) -> SignedIn:
    s = get_settings()
    payload = security.read_challenge(s.secret_key, challenge)
    if payload is None or payload.get("p") not in ("mfa", "enroll"):
        raise AppError("challenge_expired", "The sign-in step expired. Start again.", 401)
    # Locked: a password reset at the same moment ends before (the challenge is refused) or after (it ends the session).
    # Without the key: records that name the user (a journal entry of theirs) do not wait on a sign-in.
    user = await db.get(User, uuid.UUID(payload["uid"]), with_for_update={"key_share": True})
    if (user is None or user.status != "active" or user.totp_secret_enc is None
            or payload.get("k") != security.password_mark(s.secret_key, user.password_hash)):
        raise AppError("challenge_expired", "The sign-in step expired. Start again.", 401)
    if locked(user):
        raise AppError("account_locked", "Too many failed attempts. Try again later.", 423)
    enrolling = payload["p"] == "enroll"
    if enrolling == user.totp_enabled:  # enrolment already done, or a normal challenge for a user without TOTP
        raise AppError("challenge_expired", "The sign-in step expired. Start again.", 401)

    step = security.totp_step(crypto.decrypt(user.totp_secret_enc), code)
    claimed = False
    if step is not None:
        res = await db.execute(
            update(User).where(User.id == user.id, or_(User.totp_last_step.is_(None), User.totp_last_step < step))
            .values(totp_last_step=step)
        )
        claimed = res.rowcount == 1
    if not claimed:
        await register_failure(db, user, actor, "totp_replay" if step is not None else "totp")
        raise AppError("invalid_code", "The code is not valid. Use the current code from your app.", 401)

    if enrolling:
        await db.execute(update(User).where(User.id == user.id).values(totp_enabled=True))
        await audit.record(db, _actor_for(user, actor), "auth.mfa.enrolled", tenant_id=user.tenant_id,
                           target_type="user", target_id=user.id, target_label=user.email)
    if not await _tenant_active(db, user):
        await db.commit()
        raise AppError("tenant_suspended", "Your tenant's access is suspended.", 403)
    return SignedIn(await _create_session(db, user, actor), user)


async def _create_session(db: AsyncSession, user: User, actor: Actor) -> str:
    s = get_settings()
    token = security.new_token()
    db.add(AuthSession(
        user_id=user.id, token_hash=security.hash_token(token), expires_at=now() + timedelta(hours=s.session_ttl_hours),
        last_seen_at=now(), ip=actor.ip, user_agent=(actor.user_agent or "")[:300] or None,
    ))
    await db.execute(update(User).where(User.id == user.id).values(
        failed_logins=0, locked_until=None, last_login_at=now()))
    a = _actor_for(user, actor)
    a = Actor(**{**a.__dict__, "session_ref": security.hash_token(token)[:12]})
    await audit.record(db, a, "auth.login.succeeded", tenant_id=user.tenant_id, target_type="user",
                       target_id=user.id, target_label=user.email)
    await db.commit()
    return token


async def resolve_session(db: AsyncSession, token: str) -> tuple[User, AuthSession]:
    """The signed-in user for a session token, or NotAuthenticated."""
    row = (await db.execute(
        select(User, AuthSession).join(AuthSession, AuthSession.user_id == User.id)
        .where(AuthSession.token_hash == security.hash_token(token), AuthSession.expires_at > now(),
               User.status == "active")
    )).first()
    if row is None:
        raise NotAuthenticated("session_expired", "Your session has ended. Sign in again.")
    user, sess = row
    if not await _tenant_active(db, user):
        raise NotAuthenticated("tenant_suspended", "Your tenant's access is suspended.")
    if sess.last_seen_at < now() - LAST_SEEN_RESOLUTION:
        await db.execute(update(AuthSession).where(AuthSession.id == sess.id).values(last_seen_at=now()))
        await db.commit()
    return user, sess


async def revoke_session_token(db: AsyncSession, token: str) -> None:
    await db.execute(delete(AuthSession).where(AuthSession.token_hash == security.hash_token(token)))


async def revoke_user_sessions(db: AsyncSession, user_id: uuid.UUID, except_session: uuid.UUID | None = None) -> int:
    cond = [AuthSession.user_id == user_id]
    if except_session is not None:
        cond.append(AuthSession.id != except_session)
    res = await db.execute(delete(AuthSession).where(and_(*cond)))
    return res.rowcount or 0


async def purge_expired(db: AsyncSession) -> int:
    res = await db.execute(delete(AuthSession).where(AuthSession.expires_at < now()))
    return res.rowcount or 0
