"""Sign-in, second factor, sign-out, invitations and password reset links."""

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import Signed, anonymous_actor, client_ip, platform_db, signed_in
from app.api.schemas import (
    AlarmQueueState,
    InvitationAcceptIn,
    InvitationInfoOut,
    LoginIn,
    LoginOut,
    MeOut,
    MfaIn,
    TokenIn,
    TokenPasswordIn,
)
from app.core import ratelimit
from app.core.config import get_settings
from app.core.permissions import permissions_of
from app.models import Tenant
from app.services import audit, auth, tokens, users
from app.services.context import Actor

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


def _set_cookie(response: Response, token: str) -> None:
    s = get_settings()
    response.set_cookie(s.session_cookie_name, token, max_age=s.session_ttl_hours * 3600, httponly=True,
                        secure=s.cookie_secure, samesite="strict", path="/")


@router.post("/login", response_model=LoginOut)
async def login(body: LoginIn, request: Request, response: Response,
                db: AsyncSession = Depends(platform_db)) -> LoginOut:
    await ratelimit.auth_limit(client_ip(request) or "unknown")
    result = await auth.password_step(db, body.email, body.password, anonymous_actor(request))
    if isinstance(result, auth.SignedIn):
        _set_cookie(response, result.token)
        return LoginOut(step="done")
    return LoginOut(step="mfa", challenge=result.challenge, enroll=result.enroll, otpauth_uri=result.otpauth_uri,
                    secret=result.secret, qr_svg=result.qr_svg)


@router.post("/mfa", response_model=LoginOut)
async def mfa(body: MfaIn, request: Request, response: Response,
              db: AsyncSession = Depends(platform_db)) -> LoginOut:
    await ratelimit.auth_limit(client_ip(request) or "unknown")
    result = await auth.mfa_step(db, body.challenge, body.code, anonymous_actor(request))
    _set_cookie(response, result.token)
    return LoginOut(step="done")


@router.post("/logout", status_code=204)
async def logout(request: Request, response: Response, s: Signed = Depends(signed_in)) -> Response:
    token = request.cookies.get(get_settings().session_cookie_name, "")
    await auth.revoke_session_token(s.db, token)
    await audit.record(s.db, s.actor, "auth.session.revoked", tenant_id=s.actor.tenant_id, target_type="user",
                       target_id=s.user.id, target_label=s.user.email, changes={"reason": "sign_out"})
    await s.db.commit()
    response.delete_cookie(get_settings().session_cookie_name, path="/")
    response.status_code = 204
    return response


def _queue_state(stored: dict | None) -> AlarmQueueState | None:
    """The stored queue state when it still validates (a view or field removed since: start again from Open)."""
    if not stored:
        return None
    try:
        return AlarmQueueState.model_validate(stored)
    except ValueError:
        return None


@router.get("/me", response_model=MeOut)
async def me(s: Signed = Depends(signed_in)) -> MeOut:
    tenant_name = None
    language = s.user.language
    theme = s.user.theme
    if s.user.tenant_id is not None:
        tenant = await s.db.scalar(select(Tenant).where(Tenant.id == s.user.tenant_id))
        tenant_name = tenant.name if tenant else None
        language = language or (tenant.default_language if tenant else None)
        theme = theme or (tenant.default_theme if tenant else None)
    return MeOut(
        id=s.user.id, email=s.user.email, display_name=s.user.display_name, role=s.user.role,
        permissions=sorted(p.value for p in permissions_of(s.user.role)), tenant_id=s.user.tenant_id,
        tenant_name=tenant_name, language=language, theme=theme or "dark",
        time_zone=s.user.time_zone, hour_format=s.user.hour_format, all_organizations=s.user.all_organizations,
        organization_ids=sorted(s.actor.organization_ids), mfa_enabled=s.user.totp_enabled, mfa_required=s.user.mfa_required,
        alarm_queue_state=_queue_state(s.user.alarm_queue_state),
    )


@router.post("/invitations/info", response_model=InvitationInfoOut)
async def invitation_info(body: TokenIn, request: Request, db: AsyncSession = Depends(platform_db)) -> InvitationInfoOut:
    """Who is invited. The token comes in the body: in the address, the web server would write it in its access log."""
    await ratelimit.auth_limit(client_ip(request) or "unknown")
    user = await tokens.peek(db, body.token, "invite")
    if user is None or user.status != "invited":
        from app.core.errors import AppError

        raise AppError("link_invalid", "This link is not valid or has expired. Ask an administrator for a new one.")
    return InvitationInfoOut(email=user.email, display_name=user.display_name)


@router.post("/invitations/accept", status_code=204)
async def accept_invitation(body: InvitationAcceptIn, request: Request,
                            db: AsyncSession = Depends(platform_db)) -> Response:
    await ratelimit.auth_limit(client_ip(request) or "unknown")
    await users.accept_invitation(db, anonymous_actor(request), body.token, body.password, body.language)
    await db.commit()
    return Response(status_code=204)


@router.post("/password-reset", status_code=204)
async def complete_reset(body: TokenPasswordIn, request: Request, db: AsyncSession = Depends(platform_db)) -> Response:
    await ratelimit.auth_limit(client_ip(request) or "unknown")
    actor: Actor = anonymous_actor(request)
    await users.complete_reset(db, actor, body.token, body.password)
    await db.commit()
    return Response(status_code=204)
