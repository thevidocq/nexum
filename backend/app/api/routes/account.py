"""The signed-in user's own account: profile, language, password, sessions."""

import uuid

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update

from app.api.deps import Signed, signed_in
from app.api.schemas import AccountUpdateIn, AlarmQueueState, PasswordChangeIn, SessionOut
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import NotFound
from app.models import AuthSession, Connector, User
from app.services import audit, pools, users

router = APIRouter(prefix="/api/v1/account", tags=["account"])


@router.patch("", status_code=204)
async def update_account(body: AccountUpdateIn, s: Signed = Depends(signed_in)) -> Response:
    values = body.model_dump(exclude_none=True)
    if values:
        before = {k: getattr(s.user, k) for k in values}
        await s.db.execute(update(User).where(User.id == s.user.id).values(**values, version=User.version + 1))
        await audit.record(s.db, s.actor, "user.updated", tenant_id=s.actor.tenant_id, target_type="user",
                           target_id=s.user.id, target_label=s.user.email, changes=audit.diff(before, values))
        await s.db.commit()
    return Response(status_code=204)


@router.put("/alarm-queue", status_code=204)
async def save_alarm_queue(body: AlarmQueueState, s: Signed = Depends(signed_in)) -> Response:
    """Where the user left the alarm queue, to take them back there at sign-in. A display preference saved on every
    change of view or filter: one atomic update of the user's own row, no audit record (it changes no access,
    no data and no security setting)."""
    state = body.model_dump(mode="json")
    scope = s.actor.organization_scope()  # None: every organization of the tenant
    if body.organization_id and scope is not None and body.organization_id not in scope:
        state["organization_id"] = None  # an organization the user cannot see is never saved
    if body.connector_id and not await s.db.scalar(select(Connector.id).where(
            Connector.id == body.connector_id, Connector.tenant_id == s.user.tenant_id,
            *([Connector.organization_id.in_(scope)] if scope is not None else []))):
        state["connector_id"] = None
    if body.pool and not await pools.owns(s.db, s.actor, body.pool):
        state["pool"] = None  # deleted meanwhile, or another user's
    await s.db.execute(update(User).where(User.id == s.user.id).values(alarm_queue_state=state))
    await s.db.commit()
    return Response(status_code=204)


@router.post("/password", status_code=204)
async def change_password(body: PasswordChangeIn, s: Signed = Depends(signed_in)) -> Response:
    await ratelimit.hit("password_change", str(s.user.id), get_settings().auth_rate_per_minute)
    await users.change_password(s.db, s.actor, s.user, body.current_password, body.new_password, s.session.id)
    await s.db.commit()
    return Response(status_code=204)


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(s: Signed = Depends(signed_in)) -> list[SessionOut]:
    rows = (await s.db.scalars(select(AuthSession).where(AuthSession.user_id == s.user.id)
                               .order_by(AuthSession.last_seen_at.desc()))).all()
    return [SessionOut(id=r.id, created_at=r.created_at, last_seen_at=r.last_seen_at, expires_at=r.expires_at,
                       ip=str(r.ip) if r.ip else None, user_agent=r.user_agent, current=r.id == s.session.id)
            for r in rows]


@router.delete("/sessions/{session_id}", status_code=204)
async def revoke_session(session_id: uuid.UUID, s: Signed = Depends(signed_in)) -> Response:
    res = await s.db.execute(delete(AuthSession).where(AuthSession.id == session_id, AuthSession.user_id == s.user.id))
    if res.rowcount != 1:
        raise NotFound("session_not_found", "Session not found.")
    await audit.record(s.db, s.actor, "auth.session.revoked", tenant_id=s.actor.tenant_id, target_type="user",
                       target_id=s.user.id, target_label=s.user.email, changes={"reason": "user_revoked"})
    await s.db.commit()
    return Response(status_code=204)


# --- Organization pools (personal filters) -----------------------------------

class PoolIn(BaseModel):
    name: str
    organization_ids: list[uuid.UUID] = Field(min_length=1, max_length=200)


class PoolPatch(BaseModel):
    version: int
    name: str | None = None
    organization_ids: list[uuid.UUID] | None = Field(None, max_length=200)


class PoolOut(BaseModel):
    id: uuid.UUID
    name: str
    organization_ids: list[uuid.UUID]
    version: int


def _pool_out(p) -> "PoolOut":
    return PoolOut(id=p.id, name=p.name, organization_ids=p.organization_ids, version=p.version)


@router.get("/pools", response_model=list[PoolOut])
async def list_pools(s: Signed = Depends(signed_in)) -> list[PoolOut]:
    return [_pool_out(p) for p in await pools.list_pools(s.db, s.actor)]


@router.post("/pools", response_model=PoolOut, status_code=201)
async def create_pool(body: PoolIn, s: Signed = Depends(signed_in)) -> PoolOut:
    pool = await pools.create_pool(s.db, s.actor, body.name, body.organization_ids)
    await s.db.commit()
    return _pool_out(pool)


@router.patch("/pools/{pool_id}", response_model=PoolOut)
async def update_pool(pool_id: uuid.UUID, body: PoolPatch, s: Signed = Depends(signed_in)) -> PoolOut:
    pool = await pools.update_pool(s.db, s.actor, pool_id, version=body.version, name=body.name,
                                   organization_ids=body.organization_ids)
    await s.db.commit()
    return _pool_out(pool)


@router.delete("/pools/{pool_id}", status_code=204)
async def delete_pool(pool_id: uuid.UUID, s: Signed = Depends(signed_in)) -> Response:
    await pools.delete_pool(s.db, s.actor, pool_id)
    await s.db.commit()
    return Response(status_code=204)
