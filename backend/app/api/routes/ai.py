"""AI analysis: settings (platform, tenant, organization), language model providers, usage, analysis runs."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.ai import llm, mentis, providers, runs
from app.ai import settings as ai_settings
from app.api.deps import Signed, require, tenant_of
from app.api.schemas import Out
from app.core import crypto
from app.core.errors import Invalid
from app.core.permissions import Perm
from app.models import AiRequest, AiRun, LlmProvider
from app.models.ai import PROVIDER_KINDS
from app.services import tenancy

router = APIRouter(prefix="/api/v1", tags=["ai"])

TENANT = require(Perm.SETTINGS_MANAGE)
PLATFORM = require(Perm.PLATFORM_MANAGE)


class SettingsIn(BaseModel):
    version: int
    # section -> values (customize) or null (inherit from the level above)
    sections: dict[str, dict[str, Any] | None] = Field(default_factory=dict)
    # null keeps the stored key, "" removes it
    mentis_key: str | None = Field(None, max_length=500)


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str
    model: str = Field(min_length=1, max_length=120)
    endpoint: str | None = Field(None, max_length=300)
    api_version: str | None = Field(None, max_length=40)
    context_window: int = Field(128000, ge=1000, le=10_000_000)
    api_key: str | None = Field(None, max_length=500)
    shared: bool = False
    enabled: bool = True


class ProviderUpdateIn(ProviderIn):
    version: int
    kind: str = ""


class ProviderOut(Out):
    id: uuid.UUID
    scope: str  # "tenant" | "platform"
    name: str
    kind: str
    model: str
    endpoint: str | None
    api_version: str | None
    context_window: int
    key_set: bool
    key_hint: str | None = None
    shared: bool
    enabled: bool
    version: int


class ProvidersOut(Out):
    own: list[ProviderOut]
    shared: list[ProviderOut]


class ProviderKindOut(Out):
    kind: str
    default_endpoint: str | None


class ModelsIn(BaseModel):
    kind: str
    endpoint: str | None = Field(None, max_length=300)
    api_version: str | None = Field(None, max_length=40)
    api_key: str | None = Field(None, max_length=500)
    provider_id: uuid.UUID | None = None  # use this provider's stored key when no key is given


class ModelOut(Out):
    id: str
    label: str


class ModelsOut(Out):
    ok: bool
    models: list[ModelOut] = []
    error_code: str | None = None
    message: str | None = None


class TestOut(Out):
    ok: bool
    error_code: str | None = None
    message: str | None = None
    duration_ms: int | None = None


class MentisTestIn(BaseModel):
    url: str | None = Field(None, max_length=300)
    key: str | None = Field(None, max_length=500)


class RunOut(Out):
    id: uuid.UUID
    kind: str
    question: str | None
    mode: str
    trigger: str
    status: str
    model: str | None
    result: dict[str, Any] | None
    error_code: str | None
    error_message: str | None
    input_tokens: int
    output_tokens: int
    requested_label: str
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    feedback: int | None = None  # the requesting analyst's own: 1 helpful, -1 not helpful


class ServiceUsageOut(Out):
    key: str
    kind: str  # "llm" | "mentis"
    label: str
    requests_24h: int
    errors_24h: int
    p95_ms: int | None
    tokens_today: int
    tokens_limit: int | None


class UsageOut(Out):
    services: list[ServiceUsageOut]


def _provider_out(p: LlmProvider, *, hide: bool = False) -> ProviderOut:
    return ProviderOut(id=p.id, scope="platform" if p.tenant_id is None else "tenant", name=p.name, kind=p.kind,
                       model=p.model, endpoint=None if hide else p.endpoint, api_version=p.api_version,
                       context_window=p.context_window, key_set=bool(p.api_key_enc), shared=p.shared,
                       key_hint=None if hide or not p.api_key_enc else crypto.hint(crypto.decrypt(p.api_key_enc)),
                       enabled=p.enabled, version=p.version)


def _kinds() -> list[ProviderKindOut]:
    return [ProviderKindOut(kind=k, default_endpoint=llm.DEFAULT_ENDPOINTS.get(k)) for k in PROVIDER_KINDS]


async def _models(s: Signed, tenant_id: uuid.UUID | None, body: ModelsIn) -> ModelsOut:
    if body.kind not in PROVIDER_KINDS:
        raise Invalid("invalid_provider", "Unknown provider kind.", field="kind")
    key = body.api_key
    if not key and body.provider_id:
        p = await providers.get_own(s.db, tenant_id, body.provider_id)
        key = crypto.decrypt(p.api_key_enc) if p.api_key_enc else None
    try:
        found = await llm.list_models(body.kind, (body.endpoint or "").strip() or None, key, body.api_version)
    except llm.LlmError as exc:
        return ModelsOut(ok=False, error_code=exc.code, message=str(exc)[:300])
    return ModelsOut(ok=True, models=[ModelOut(id=m.id, label=m.label) for m in found])


async def _test_provider(s: Signed, tenant_id: uuid.UUID | None, provider_id: uuid.UUID) -> TestOut:
    await providers.get_own(s.db, tenant_id, provider_id)
    acc = await providers.access(s.db, tenant_id, provider_id)
    if acc is None:
        return TestOut(ok=False, error_code="provider_disabled")
    try:
        listed = await llm.list_models(acc.kind, acc.endpoint, acc.api_key, acc.api_version)
    except llm.LlmError:
        listed = []  # not every endpoint lists its models: the chat below decides
    if listed and acc.model not in {m.id for m in listed}:
        return TestOut(ok=False, error_code="llm_model_not_found",
                       message=f"The model {acc.model!r} is not among the {len(listed)} models of this key.")
    try:
        reply = await llm.chat(acc, [{"role": "user", "content": "Reply with the single word OK."}], [], max_tokens=10)
    except llm.LlmError as exc:
        return TestOut(ok=False, error_code=exc.code, message=str(exc)[:300])
    return TestOut(ok=True, duration_ms=reply.duration_ms)


async def _test_mentis(s: Signed, tenant_id: uuid.UUID | None, body: MentisTestIn) -> TestOut:
    conf = await ai_settings.resolve(s.db, tenant_id)
    url = (body.url or conf.values["mentis"]["url"] or "").strip().rstrip("/")
    if not url:
        raise Invalid("mentis_not_configured", "Mentis is not configured.")
    key = body.key or conf.mentis_key
    start = datetime.now(UTC)
    try:
        await mentis.me(url, key)
    except llm.LlmError as exc:
        return TestOut(ok=False, error_code=exc.code, message=str(exc)[:300])
    return TestOut(ok=True, duration_ms=round((datetime.now(UTC) - start).total_seconds() * 1000))


# --- Tenant level --------------------------------------------------------------------------

@router.get("/ai/settings")
async def tenant_settings(s: Signed = Depends(TENANT)) -> dict:
    return await ai_settings.level_view(s.db, "tenant", tenant_of(s), None)


@router.patch("/ai/settings")
async def save_tenant_settings(body: SettingsIn, s: Signed = Depends(TENANT)) -> dict:
    tid = tenant_of(s)
    await _check_provider_choice(s, tid, body.sections)
    await ai_settings.save_level(s.db, s.actor, "tenant", tid, None, version=body.version, sections=body.sections,
                                 mentis_key=body.mentis_key)
    await s.db.commit()
    return await ai_settings.level_view(s.db, "tenant", tid, None)


@router.get("/ai/providers", response_model=ProvidersOut)
async def tenant_providers(s: Signed = Depends(TENANT)) -> ProvidersOut:
    tid = tenant_of(s)
    return ProvidersOut(own=[_provider_out(p) for p in await providers.list_own(s.db, tid)],
                        shared=[_provider_out(p, hide=True) for p in await providers.list_shared()])


@router.get("/ai/provider-kinds", response_model=list[ProviderKindOut])
async def tenant_provider_kinds(s: Signed = Depends(TENANT)) -> list[ProviderKindOut]:
    return _kinds()


@router.post("/ai/providers/models", response_model=ModelsOut)
async def tenant_provider_models(body: ModelsIn, s: Signed = Depends(TENANT)) -> ModelsOut:
    return await _models(s, tenant_of(s), body)


@router.post("/ai/providers", response_model=ProviderOut, status_code=201)
async def create_tenant_provider(body: ProviderIn, s: Signed = Depends(TENANT)) -> ProviderOut:
    p = await providers.create(s.db, s.actor, tenant_of(s), **body.model_dump(exclude={"shared"}))
    await s.db.commit()
    return _provider_out(p)


@router.patch("/ai/providers/{provider_id}", response_model=ProviderOut)
async def update_tenant_provider(provider_id: uuid.UUID, body: ProviderUpdateIn, s: Signed = Depends(TENANT)) -> ProviderOut:
    p = await providers.update_one(s.db, s.actor, tenant_of(s), provider_id,
                                   **body.model_dump(exclude={"kind", "shared"}), shared=False)
    await s.db.commit()
    return _provider_out(p)


@router.delete("/ai/providers/{provider_id}", status_code=204)
async def delete_tenant_provider(provider_id: uuid.UUID, s: Signed = Depends(TENANT)) -> Response:
    await providers.delete_one(s.db, s.actor, tenant_of(s), provider_id)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/ai/providers/{provider_id}/test", response_model=TestOut)
async def test_tenant_provider(provider_id: uuid.UUID, s: Signed = Depends(TENANT)) -> TestOut:
    return await _test_provider(s, tenant_of(s), provider_id)


@router.post("/ai/mentis/test", response_model=TestOut)
async def test_tenant_mentis(body: MentisTestIn, s: Signed = Depends(TENANT)) -> TestOut:
    return await _test_mentis(s, tenant_of(s), body)


async def _check_provider_choice(s: Signed, tenant_id: uuid.UUID, sections: dict[str, dict[str, Any] | None]) -> None:
    chosen = (sections.get("provider") or {}).get("provider_id")
    if chosen and await providers.access(s.db, tenant_id, chosen) is None:
        raise Invalid("provider_not_found", "This provider is not available to the tenant.")


class MentisCustomerOut(Out):
    id: str
    name: str


@router.get("/ai/mentis/customers", response_model=list[MentisCustomerOut])
async def mentis_customers(s: Signed = Depends(TENANT)) -> list[dict]:
    """The Mentis customers the tenant's Mentis key reaches, to map organizations to knowledge bases."""
    conf = await ai_settings.resolve(s.db, tenant_of(s))
    if not conf.values["mentis"]["url"]:
        return []
    try:
        return await mentis.customers(conf.values["mentis"]["url"], conf.mentis_key)
    except llm.LlmError as exc:
        raise Invalid(exc.code, str(exc)) from exc


# --- Organization level --------------------------------------------------------------------

async def _organization_in_tenant(s: Signed, organization_id: uuid.UUID) -> uuid.UUID:
    tid = tenant_of(s)
    await tenancy.get_organization(s.db, tid, organization_id)
    return tid


@router.get("/organizations/{organization_id}/ai")
async def organization_settings(organization_id: uuid.UUID, s: Signed = Depends(TENANT)) -> dict:
    tid = await _organization_in_tenant(s, organization_id)
    view = await ai_settings.level_view(s.db, "organization", tid, organization_id)
    view["providers"] = [_provider_out(p).model_dump(mode="json") for p in await providers.list_own(s.db, tid)] + \
        [_provider_out(p, hide=True).model_dump(mode="json") for p in await providers.list_shared()]
    return view


@router.patch("/organizations/{organization_id}/ai")
async def save_organization_settings(organization_id: uuid.UUID, body: SettingsIn, s: Signed = Depends(TENANT)) -> dict:
    tid = await _organization_in_tenant(s, organization_id)
    await _check_provider_choice(s, tid, body.sections)
    await ai_settings.save_level(s.db, s.actor, "organization", tid, organization_id, version=body.version,
                                 sections=body.sections)
    await s.db.commit()
    return await organization_settings(organization_id, s)


# --- Platform level ------------------------------------------------------------------------

@router.get("/platform/ai")
async def platform_settings(s: Signed = Depends(PLATFORM)) -> dict:
    return await ai_settings.level_view(s.db, "platform", None, None)


@router.patch("/platform/ai")
async def save_platform_settings(body: SettingsIn, s: Signed = Depends(PLATFORM)) -> dict:
    chosen = (body.sections.get("provider") or {}).get("provider_id")
    if chosen:
        await providers.get_own(s.db, None, uuid.UUID(str(chosen)))
    await ai_settings.save_level(s.db, s.actor, "platform", None, None, version=body.version, sections=body.sections,
                                 mentis_key=body.mentis_key)
    await s.db.commit()
    return await ai_settings.level_view(s.db, "platform", None, None)


@router.get("/platform/ai/providers", response_model=list[ProviderOut])
async def platform_providers(s: Signed = Depends(PLATFORM)) -> list[ProviderOut]:
    return [_provider_out(p) for p in await providers.list_own(s.db, None)]


@router.get("/platform/ai/provider-kinds", response_model=list[ProviderKindOut])
async def platform_provider_kinds(s: Signed = Depends(PLATFORM)) -> list[ProviderKindOut]:
    return _kinds()


@router.post("/platform/ai/providers/models", response_model=ModelsOut)
async def platform_provider_models(body: ModelsIn, s: Signed = Depends(PLATFORM)) -> ModelsOut:
    return await _models(s, None, body)


@router.post("/platform/ai/providers", response_model=ProviderOut, status_code=201)
async def create_platform_provider(body: ProviderIn, s: Signed = Depends(PLATFORM)) -> ProviderOut:
    p = await providers.create(s.db, s.actor, None, **body.model_dump())
    await s.db.commit()
    return _provider_out(p)


@router.patch("/platform/ai/providers/{provider_id}", response_model=ProviderOut)
async def update_platform_provider(provider_id: uuid.UUID, body: ProviderUpdateIn, s: Signed = Depends(PLATFORM)) -> ProviderOut:
    p = await providers.update_one(s.db, s.actor, None, provider_id, **body.model_dump(exclude={"kind"}))
    await s.db.commit()
    return _provider_out(p)


@router.delete("/platform/ai/providers/{provider_id}", status_code=204)
async def delete_platform_provider(provider_id: uuid.UUID, s: Signed = Depends(PLATFORM)) -> Response:
    await providers.delete_one(s.db, s.actor, None, provider_id)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/platform/ai/providers/{provider_id}/test", response_model=TestOut)
async def test_platform_provider(provider_id: uuid.UUID, s: Signed = Depends(PLATFORM)) -> TestOut:
    return await _test_provider(s, None, provider_id)


@router.post("/platform/ai/mentis/test", response_model=TestOut)
async def test_platform_mentis(body: MentisTestIn, s: Signed = Depends(PLATFORM)) -> TestOut:
    return await _test_mentis(s, None, body)


# --- Usage and runs --------------------------------------------------------------------------

@router.get("/ai/usage", response_model=UsageOut)
async def usage(s: Signed = Depends(require(Perm.CONNECTOR_READ))) -> UsageOut:
    """AI services in use by the tenant, for System status."""
    tid = tenant_of(s)
    since = datetime.now(UTC) - timedelta(hours=24)
    day_start = datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    conf = await ai_settings.resolve(s.db, tid)
    rows = (await s.db.execute(
        select(AiRequest.service, AiRequest.provider_id, AiRequest.model, func.count(),
               func.count().filter(AiRequest.outcome != "succeeded"),
               func.percentile_cont(0.95).within_group(AiRequest.duration_ms),
               func.coalesce(func.sum(AiRequest.input_tokens + AiRequest.output_tokens)
                             .filter(AiRequest.created_at >= day_start), 0))
        .where(AiRequest.tenant_id == tid, AiRequest.created_at >= since)
        .group_by(AiRequest.service, AiRequest.provider_id, AiRequest.model))).all()
    names = {p.id: p.name for p in await providers.list_own(s.db, tid)} | \
        {p.id: p.name for p in await providers.list_shared()}
    out: dict[str, ServiceUsageOut] = {}
    for service, pid, model, n, errors, p95, tokens in rows:
        key = f"{service}:{pid or ''}"
        label = f"{names.get(pid, '—')} · {model}" if service == "llm" else (conf.values["mentis"]["url"] or "Mentis")
        out[key] = ServiceUsageOut(key=key, kind=service, label=label, requests_24h=n, errors_24h=errors,
                                   p95_ms=round(p95) if p95 is not None else None, tokens_today=int(tokens),
                                   tokens_limit=conf.values["limits"]["tokens_per_day"] if service == "llm" else None)
    default = conf.values["provider"]["provider_id"]
    if default and f"llm:{default}" not in out:
        acc = await providers.access(s.db, tid, default)
        if acc:
            out[f"llm:{default}"] = ServiceUsageOut(key=f"llm:{default}", kind="llm", label=f"{acc.name} · {acc.model}",
                                                    requests_24h=0, errors_24h=0, p95_ms=None, tokens_today=0,
                                                    tokens_limit=conf.values["limits"]["tokens_per_day"])
    if conf.values["mentis"]["url"] and not any(v.kind == "mentis" for v in out.values()):
        out["mentis:"] = ServiceUsageOut(key="mentis:", kind="mentis", label=conf.values["mentis"]["url"],
                                         requests_24h=0, errors_24h=0, p95_ms=None, tokens_today=0, tokens_limit=None)
    return UsageOut(services=sorted(out.values(), key=lambda x: (x.kind, x.label)))


@router.get("/alarms/{alarm_id}/ai-runs", response_model=list[RunOut])
async def alarm_runs(alarm_id: uuid.UUID, s: Signed = Depends(require(Perm.ALARM_READ))) -> list[AiRun]:
    if not s.actor.can(Perm.AI_USE):
        return []
    return await runs.list_runs(s.db, s.actor, alarm_id)


class RunIn(BaseModel):
    question: str | None = Field(None, min_length=1, max_length=4000)


@router.post("/alarms/{alarm_id}/ai-runs", response_model=RunOut, status_code=201)
async def start_run(alarm_id: uuid.UUID, body: RunIn | None = None, s: Signed = Depends(require(Perm.AI_USE))) -> AiRun:
    """An analysis of the alarm (no body), or a question in its AI assistant."""
    question = body.question.strip() if body and body.question and body.question.strip() else None
    run = await runs.request(s.db, s.actor, alarm_id, question)
    await s.db.commit()
    await runs.enqueue(run.id)
    return run


class FeedbackIn(BaseModel):
    value: Literal[1, -1] | None


@router.put("/alarms/{alarm_id}/ai-runs/{run_id}/feedback", status_code=204)
async def run_feedback(alarm_id: uuid.UUID, run_id: uuid.UUID, body: FeedbackIn,
                       s: Signed = Depends(require(Perm.AI_USE))) -> Response:
    """The analyst marks a reply helpful or not helpful, or takes the mark back (null)."""
    await runs.set_feedback(s.db, s.actor, alarm_id, run_id, body.value)
    await s.db.commit()
    return Response(status_code=204)
