"""User management (tenant users by tenant managers; super admins on the platform side) and account actions."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import security
from app.core.errors import AppError, Conflict, Forbidden, Invalid, NotFound
from app.core.permissions import TENANT_ROLES, Role, is_tenant_wide
from app.models import Organization, User, UserOrganization
from app.services import audit, auth, tokens
from app.services.alarms import release_alarms_of
from app.services.context import Actor


@dataclass
class UserView:
    user: User
    organization_ids: list[uuid.UUID]


async def organization_ids_of(db: AsyncSession, user_id: uuid.UUID) -> list[uuid.UUID]:
    return list((await db.scalars(select(UserOrganization.organization_id).where(UserOrganization.user_id == user_id))).all())


def _snapshot(u: User, organization_ids: list[uuid.UUID]) -> dict:
    return {"display_name": u.display_name, "role": u.role, "status": u.status, "language": u.language,
            "all_organizations": u.all_organizations, "mfa_required": u.mfa_required,
            "organization_ids": sorted(str(c) for c in organization_ids)}


async def _check_organizations(db: AsyncSession, tenant_id: uuid.UUID, ids: list[uuid.UUID]) -> None:
    if not ids:
        return
    found = set((await db.scalars(select(Organization.id).where(Organization.tenant_id == tenant_id,
                                                            Organization.id.in_(ids)))).all())
    missing = [str(i) for i in ids if i not in found]
    if missing:
        raise Invalid("unknown_organization", "One or more organizations do not exist.", organization_ids=missing)


def _check_role(role: str) -> None:
    if role not in {r.value for r in TENANT_ROLES}:
        raise Invalid("invalid_role", "This role cannot be assigned here.", role=role)


async def _set_organizations(db: AsyncSession, user: User, ids: list[uuid.UUID]) -> None:
    await db.execute(delete(UserOrganization).where(UserOrganization.user_id == user.id))
    for cid in dict.fromkeys(ids):
        db.add(UserOrganization(user_id=user.id, organization_id=cid, tenant_id=user.tenant_id))


async def list_tenant_users(db: AsyncSession, tenant_id: uuid.UUID) -> list[UserView]:
    users = (await db.scalars(select(User).where(User.tenant_id == tenant_id).order_by(func.lower(User.display_name)))).all()
    links = (await db.execute(select(UserOrganization.user_id, UserOrganization.organization_id)
                              .where(UserOrganization.tenant_id == tenant_id))).all()
    by_user: dict[uuid.UUID, list[uuid.UUID]] = {}
    for uid, cid in links:
        by_user.setdefault(uid, []).append(cid)
    return [UserView(u, by_user.get(u.id, [])) for u in users]


async def get_tenant_user(db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID) -> User:
    user = await db.scalar(select(User).where(User.id == user_id, User.tenant_id == tenant_id))
    if user is None:
        raise NotFound("user_not_found", "User not found.")
    return user


async def invite(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID | None, *, email: str, display_name: str,
                 role: str, all_organizations: bool = False, organization_ids: list[uuid.UUID] | None = None,
                 language: str | None = None) -> tuple[User, str, datetime]:
    """Create an invited user and its invitation link. tenant_id None = a platform super admin."""
    organization_ids = organization_ids or []
    if tenant_id is None:
        if role != Role.SUPER_ADMIN:
            raise Invalid("invalid_role", "Platform users are super admins.")
    else:
        _check_role(role)
        await _check_organizations(db, tenant_id, organization_ids)
    if is_tenant_wide(role) or role == Role.SUPER_ADMIN:
        all_organizations, organization_ids = False, []
    user = User(tenant_id=tenant_id, email=email.strip(), display_name=display_name.strip(), role=role,
                status="invited", all_organizations=all_organizations, language=language)
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict("email_taken", "A user with this e-mail already exists.") from exc
    if tenant_id is not None:
        await _set_organizations(db, user, organization_ids)
    url, expires = await tokens.issue(db, user, "invite", actor.user_id)
    await audit.record(db, actor, "user.invited", tenant_id=tenant_id, target_type="user", target_id=user.id,
                       target_label=user.email, changes=_snapshot(user, organization_ids))
    return user, url, expires


async def update_user(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, user_id: uuid.UUID, *, version: int,
                      **changes) -> UserView:
    return await _update(db, actor, await get_tenant_user(db, tenant_id, user_id), version, changes)


async def get_administrator(db: AsyncSession, user_id: uuid.UUID) -> User:
    """A tenant admin or a super admin: whom the platform looks after. The other users are their tenant's."""
    user = await db.get(User, user_id)
    if user is None or user.role not in (Role.TENANT_ADMIN.value, Role.SUPER_ADMIN.value):
        raise NotFound("user_not_found", "User not found.")
    return user


async def set_administrator_status(db: AsyncSession, actor: Actor, user_id: uuid.UUID, *, version: int, status: str) -> User:
    """Disable an administrator, or enable them again. One super admin stays active whatever two of them do at once."""
    user = await get_administrator(db, user_id)
    if user.role == Role.SUPER_ADMIN.value and status == "disabled":
        active = (await db.scalars(select(User.id).where(User.tenant_id.is_(None), User.status == "active")
                                   .order_by(User.id).with_for_update())).all()
        if not [i for i in active if i != user.id]:
            raise Conflict("last_super_admin", "This is the last active super admin.")
    return (await _update(db, actor, user, version, {"status": status})).user


async def _update(db: AsyncSession, actor: Actor, user: User, version: int, changes: dict) -> UserView:
    tenant_id = user.tenant_id
    if user.version != version:
        raise Conflict("version_conflict", "This user was changed by someone else. Reload and try again.",
                       current_version=user.version)
    if user.id == actor.user_id and ({"role", "all_organizations", "organization_ids", "status", "mfa_required"} & {
            k for k, v in changes.items() if v is not None}):
        raise Forbidden("cannot_change_self", "You cannot change your own role, scope, status or second factor.")
    before_ids = await organization_ids_of(db, user.id)
    before = _snapshot(user, before_ids)

    role = changes.get("role") or user.role
    if tenant_id is not None:  # a super admin has no other role, and no organizations
        _check_role(role)
    new_ids = before_ids if changes.get("organization_ids") is None else list(changes["organization_ids"])
    if tenant_id is not None:
        await _check_organizations(db, tenant_id, new_ids)
    all_organizations = user.all_organizations if changes.get("all_organizations") is None else changes["all_organizations"]
    if is_tenant_wide(role):
        all_organizations, new_ids = False, []

    values: dict = {"role": role, "all_organizations": all_organizations}
    for key in ("display_name", "language", "mfa_required"):
        if changes.get(key) is not None:
            values[key] = changes[key]
    if changes.get("status") is not None:
        if changes["status"] not in ("active", "disabled") or (changes["status"] == "active" and user.status == "invited"):
            raise Invalid("invalid_status", "Status can be set to active or disabled (invited users accept their invitation).")
        # Active needs a password: a user whose invitation was withdrawn is invited again instead (with a new link).
        values["status"] = "invited" if changes["status"] == "active" and user.password_hash is None else changes["status"]

    res = await db.execute(update(User).where(User.id == user.id, User.version == version)
                           .values(**values, version=User.version + 1))
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This user was changed by someone else. Reload and try again.")
    if values.get("status") == "disabled":
        for purpose in tokens.PATHS:
            await tokens.withdraw(db, user.id, purpose)  # never usable again after a re-enable
    if new_ids != before_ids:
        await _set_organizations(db, user, new_ids)
    await db.refresh(user)
    after = _snapshot(user, new_ids)
    diff = audit.diff(before, after)

    revoke = any(k in diff for k in ("role", "all_organizations", "organization_ids", "status"))
    if "role" in diff:
        await audit.record(db, actor, "user.role.changed", tenant_id=tenant_id, target_type="user", target_id=user.id,
                           target_label=user.email, changes={"role": diff["role"]})
    if "all_organizations" in diff or "organization_ids" in diff:
        await audit.record(db, actor, "user.scope.changed", tenant_id=tenant_id, target_type="user", target_id=user.id,
                           target_label=user.email,
                           changes={k: diff[k] for k in ("all_organizations", "organization_ids") if k in diff})
    if diff.get("status", [None, None])[1] == "disabled":
        await audit.record(db, actor, "user.disabled", tenant_id=tenant_id, target_type="user", target_id=user.id,
                           target_label=user.email)
    rest = {k: v for k, v in diff.items() if k not in ("role", "all_organizations", "organization_ids")}
    if rest:
        await audit.record(db, actor, "user.updated", tenant_id=tenant_id, target_type="user", target_id=user.id,
                           target_label=user.email, changes=rest)
    if revoke:
        n = await auth.revoke_user_sessions(db, user.id)
        if n:
            await audit.record(db, actor, "auth.session.revoked", tenant_id=tenant_id, target_type="user",
                               target_id=user.id, target_label=user.email, changes={"sessions": n, "reason": "access_changed"})
    return UserView(user, new_ids)


async def delete_user(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID, user_id: uuid.UUID) -> None:
    user = await get_tenant_user(db, tenant_id, user_id)
    if user.id == actor.user_id:
        raise Forbidden("cannot_change_self", "You cannot delete your own account.")
    await release_alarms_of(db, actor, user)
    await audit.record(db, actor, "user.deleted", tenant_id=tenant_id, target_type="user", target_id=user.id,
                       target_label=user.email)
    await db.delete(user)


async def reset_mfa(db: AsyncSession, actor: Actor, user: User) -> None:
    if user.id == actor.user_id:  # own second factor: only through the account page, with it
        raise Forbidden("cannot_change_self", "You cannot reset your own second factor.")
    await db.execute(update(User).where(User.id == user.id).values(
        totp_enabled=False, totp_secret_enc=None, totp_last_step=None, version=User.version + 1))
    n = await auth.revoke_user_sessions(db, user.id)
    await audit.record(db, actor, "auth.mfa.reset", tenant_id=user.tenant_id, target_type="user", target_id=user.id,
                       target_label=user.email, changes={"sessions_revoked": n})


async def reset_link(db: AsyncSession, actor: Actor, user: User) -> tuple[str, datetime]:
    if user.id == actor.user_id:  # own password: changed on the account page, with the current one
        raise Forbidden("cannot_change_self", "You cannot reset your own password.")
    if user.status != "active":
        raise Invalid("user_not_active", "Only active users can reset their password; invite pending users again.")
    url, expires = await tokens.issue(db, user, "reset", actor.user_id)
    await audit.record(db, actor, "auth.password.reset_requested", tenant_id=user.tenant_id, target_type="user",
                       target_id=user.id, target_label=user.email)
    return url, expires


async def reinvite(db: AsyncSession, actor: Actor, user: User) -> tuple[str, datetime]:
    if user.status != "invited":
        raise Invalid("user_not_invited", "This user has already accepted the invitation.")
    url, expires = await tokens.issue(db, user, "invite", actor.user_id)
    await audit.record(db, actor, "user.invited", tenant_id=user.tenant_id, target_type="user", target_id=user.id,
                       target_label=user.email, changes={"reissued": True})
    return url, expires


def _validate_password(password: str) -> None:
    problem = security.password_problem(password)
    if problem:
        raise Invalid(problem, "The password does not meet the policy.")


async def accept_invitation(db: AsyncSession, actor: Actor, token: str, password: str,
                            language: str | None = None) -> User:
    _validate_password(password)
    user = await tokens.consume(db, token, "invite")
    if user.status != "invited":
        raise Invalid("link_invalid", "This link is not valid or has expired. Ask an administrator for a new one.")
    await db.execute(update(User).where(User.id == user.id).values(
        password_hash=security.hash_password(password), password_changed_at=datetime.now(UTC), status="active",
        **({"language": language} if language else {}), version=User.version + 1))
    a = Actor(user_id=user.id, tenant_id=user.tenant_id, role=user.role, label=user.email, ip=actor.ip,
              user_agent=actor.user_agent, request_id=actor.request_id)
    await audit.record(db, a, "auth.invitation.accepted", tenant_id=user.tenant_id, target_type="user",
                       target_id=user.id, target_label=user.email,
                       changes={"language": [None, language]} if language else None)
    return user


async def complete_reset(db: AsyncSession, actor: Actor, token: str, password: str) -> User:
    _validate_password(password)
    user = await tokens.consume(db, token, "reset")
    await _set_password(db, actor, user, password, keep_session=None)
    return user


async def change_password(db: AsyncSession, actor: Actor, user: User, current: str, new: str,
                          session_id: uuid.UUID) -> None:
    if auth.locked(user):
        raise AppError("account_locked", "Too many failed attempts. Try again later.", 423)
    if not security.verify_password(current, user.password_hash):
        # Counted as a failed sign-in: a stolen session cannot guess the password without the lockout.
        await auth.register_failure(db, user, actor, "password_change")
        raise Invalid("wrong_password", "The current password is wrong.")
    _validate_password(new)
    await _set_password(db, actor, user, new, keep_session=session_id)


async def _set_password(db: AsyncSession, actor: Actor, user: User, password: str,
                        keep_session: uuid.UUID | None) -> None:
    await db.execute(update(User).where(User.id == user.id).values(
        password_hash=security.hash_password(password), password_changed_at=datetime.now(UTC),
        failed_logins=0, locked_until=None, version=User.version + 1))
    n = await auth.revoke_user_sessions(db, user.id, except_session=keep_session)
    await tokens.withdraw(db, user.id, "reset")  # a reset link issued before stops working
    a = Actor(user_id=user.id, tenant_id=user.tenant_id, role=user.role, label=user.email, ip=actor.ip,
              user_agent=actor.user_agent, request_id=actor.request_id, session_ref=actor.session_ref)
    await audit.record(db, a, "auth.password.changed", tenant_id=user.tenant_id, target_type="user",
                       target_id=user.id, target_label=user.email, changes={"sessions_revoked": n})
