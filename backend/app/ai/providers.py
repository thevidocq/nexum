"""Language model providers: a tenant's own, and the platform's (offered to tenants when shared).

The API key is encrypted at rest and write-only. A tenant never sees a platform provider's key or endpoint.
"""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto, outbound
from app.core.db import session_scope
from app.core.errors import Conflict, Invalid, NotFound
from app.models import LlmProvider
from app.models.ai import PROVIDER_KINDS
from app.services import audit
from app.services.context import Actor

NEEDS_ENDPOINT = ("azure_openai", "openai_compatible")
# How much the model reasons before it answers ("thinking"): "default" sends nothing (the model's own behaviour);
# "off", "low", "medium", "high" are sent as the API's reasoning setting (llm.py). Off makes a local reasoning model
# (Qwen3.5 on Ollama) answer at once instead of writing thousands of tokens of thinking first.
REASONING = ("default", "off", "low", "medium", "high")
# The longest reply of a model, its reasoning included (`max_reply_tokens`): a brake for a model that never stops
# writing, not a measure of what it should write (only the tokens written are billed). Empty: automatic.
AUTOMATIC_REPLY_TOKENS = 32_000


def automatic_reply_limit(context_window: int) -> int:
    """A quarter of the context window, never more than AUTOMATIC_REPLY_TOKENS (the form shows the same)."""
    return min(AUTOMATIC_REPLY_TOKENS, context_window // 4)


@dataclass
class ProviderAccess:
    """Everything a client needs to call a provider (key decrypted)."""

    id: uuid.UUID
    name: str
    kind: str
    model: str
    endpoint: str | None
    api_version: str | None
    context_window: int
    api_key: str | None
    reasoning: str = "default"
    max_reply_tokens: int | None = None  # None: automatic (app.ai.adapt.reply_limit)


def _reply_fits(max_reply_tokens: int | None, context_window: int) -> None:
    if max_reply_tokens is not None and max_reply_tokens > context_window // 2:
        raise Invalid("reply_limit_too_high", "The maximum reply length is at most half of the context window.",
                      field="max_reply_tokens")


def _validate(kind: str, model: str, endpoint: str | None, api_key: str | None, creating: bool,
              reasoning: str = "default") -> str | None:
    if reasoning not in REASONING:
        raise Invalid("invalid_provider", "Value not valid.", field="reasoning")
    if kind not in PROVIDER_KINDS:
        raise Invalid("invalid_provider", "Unknown provider type.", field="kind")
    if not model.strip():
        raise Invalid("invalid_provider", "The model is required.", field="model")
    endpoint = (endpoint or "").strip().rstrip("/") or None
    if kind in NEEDS_ENDPOINT and not endpoint:
        raise Invalid("invalid_provider", "The endpoint is required for this provider.", field="endpoint")
    if endpoint and not outbound.valid_address(endpoint):
        raise Invalid("invalid_provider", "Use an http(s) address.", field="endpoint")
    if creating and kind != "openai_compatible" and not api_key:
        raise Invalid("invalid_provider", "The API key is required.", field="api_key")
    return endpoint


async def list_own(db: AsyncSession, tenant_id: uuid.UUID | None) -> list[LlmProvider]:
    q = select(LlmProvider).where(LlmProvider.tenant_id.is_(None) if tenant_id is None else LlmProvider.tenant_id == tenant_id)
    return list((await db.scalars(q.order_by(func.lower(LlmProvider.name)))).all())


async def list_shared() -> list[LlmProvider]:
    async with session_scope("platform", aside=True) as pdb:
        rows = await pdb.scalars(select(LlmProvider).where(LlmProvider.tenant_id.is_(None), LlmProvider.shared.is_(True),
                                                           LlmProvider.enabled.is_(True)).order_by(func.lower(LlmProvider.name)))
        return list(rows.all())


async def create(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID | None, *, name: str, kind: str, model: str,
                 endpoint: str | None, api_version: str | None, context_window: int, api_key: str | None,
                 shared: bool = False, enabled: bool = True, reasoning: str = "default",
                 max_reply_tokens: int | None = None) -> LlmProvider:
    endpoint = _validate(kind, model, endpoint, api_key, True, reasoning)
    _reply_fits(max_reply_tokens, context_window)
    p = LlmProvider(tenant_id=tenant_id, name=name.strip(), kind=kind, model=model.strip(), endpoint=endpoint,
                    api_version=(api_version or "").strip() or None, context_window=context_window,
                    reasoning=reasoning, max_reply_tokens=max_reply_tokens,
                    api_key_enc=crypto.encrypt(api_key) if api_key else None,
                    shared=bool(shared and tenant_id is None), enabled=enabled)
    db.add(p)
    try:
        await db.flush()
    except IntegrityError as exc:
        raise Conflict("provider_exists", "A provider with this name already exists.") from exc
    await audit.record(db, actor, "ai.provider.created", tenant_id=tenant_id, target_type="llm_provider",
                       target_id=p.id, target_label=p.name, changes={"kind": kind, "model": p.model})
    return p


async def get_own(db: AsyncSession, tenant_id: uuid.UUID | None, provider_id: uuid.UUID) -> LlmProvider:
    q = select(LlmProvider).where(LlmProvider.id == provider_id)
    q = q.where(LlmProvider.tenant_id.is_(None) if tenant_id is None else LlmProvider.tenant_id == tenant_id)
    p = await db.scalar(q)
    if p is None:
        raise NotFound("provider_not_found", "Provider not found.")
    return p


def stored_key_for(p: LlmProvider, kind: str, endpoint: str | None) -> str | None:
    """The provider's stored key, only for the provider's own kind and endpoint (a key is never sent elsewhere)."""
    if not p.api_key_enc or kind != p.kind or ((endpoint or "").strip().rstrip("/") or None) != p.endpoint:
        return None
    return crypto.decrypt(p.api_key_enc)


async def update_one(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID | None, provider_id: uuid.UUID, *,
                     version: int, name: str, model: str, endpoint: str | None, api_version: str | None,
                     context_window: int, api_key: str | None, shared: bool, enabled: bool,
                     reasoning: str = "default", max_reply_tokens: int | None = None) -> LlmProvider:
    p = await get_own(db, tenant_id, provider_id)
    endpoint = _validate(p.kind, model, endpoint, api_key, False, reasoning)
    _reply_fits(max_reply_tokens, context_window)
    if endpoint != p.endpoint and p.api_key_enc and not api_key:
        # The stored key was given for the old address: it is never sent to a new one without being typed again.
        raise Invalid("provider_key_required", "Enter the API key again for the new endpoint.", field="api_key")
    before = {"name": p.name, "model": p.model, "endpoint": p.endpoint, "api_version": p.api_version,
              "context_window": p.context_window, "max_reply_tokens": p.max_reply_tokens, "reasoning": p.reasoning,
              "shared": p.shared, "enabled": p.enabled}
    values = {"name": name.strip(), "model": model.strip(), "endpoint": endpoint,
              "api_version": (api_version or "").strip() or None, "context_window": context_window,
              "max_reply_tokens": max_reply_tokens, "reasoning": reasoning,
              "shared": bool(shared and tenant_id is None), "enabled": enabled}
    if api_key:
        values["api_key_enc"] = crypto.encrypt(api_key)
    try:
        res = await db.execute(update(LlmProvider).where(LlmProvider.id == p.id, LlmProvider.version == version)
                               .values(**values, version=LlmProvider.version + 1))
    except IntegrityError as exc:
        raise Conflict("provider_exists", "A provider with this name already exists.") from exc
    if res.rowcount != 1:
        raise Conflict("version_conflict", "This provider was changed by someone else. Reload and try again.")
    await db.refresh(p)
    changes = audit.diff(before, {k: v for k, v in values.items() if k != "api_key_enc"})
    if api_key:
        changes["api_key"] = ["set", "replaced"]
    if changes:
        await audit.record(db, actor, "ai.provider.updated", tenant_id=tenant_id, target_type="llm_provider",
                           target_id=p.id, target_label=p.name, changes=changes)
    return p


async def delete_one(db: AsyncSession, actor: Actor, tenant_id: uuid.UUID | None, provider_id: uuid.UUID) -> None:
    p = await get_own(db, tenant_id, provider_id)
    await db.delete(p)
    await audit.record(db, actor, "ai.provider.deleted", tenant_id=tenant_id, target_type="llm_provider",
                       target_id=p.id, target_label=p.name)


async def access(db: AsyncSession, tenant_id: uuid.UUID | None, provider_id: str | uuid.UUID | None) -> ProviderAccess | None:
    """A provider the tenant may use (its own, or a shared platform one), with its key. None if not usable."""
    if not provider_id:
        return None
    pid = uuid.UUID(str(provider_id))
    p = await db.scalar(select(LlmProvider).where(LlmProvider.id == pid, LlmProvider.enabled.is_(True)))
    if p is None:
        async with session_scope("platform", aside=True) as pdb:
            p = await pdb.scalar(select(LlmProvider).where(
                LlmProvider.id == pid, LlmProvider.enabled.is_(True), LlmProvider.tenant_id.is_(None),
                or_(LlmProvider.shared.is_(True), tenant_id is None)))
    if p is None or (p.tenant_id is not None and p.tenant_id != tenant_id):
        return None
    return ProviderAccess(p.id, p.name, p.kind, p.model, p.endpoint, p.api_version, p.context_window,
                          crypto.decrypt(p.api_key_enc) if p.api_key_enc else None, p.reasoning, p.max_reply_tokens)
