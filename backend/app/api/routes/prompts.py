"""The prompts sent to the language models: read, edit with versions, restore. Same operations for a tenant
(`/ai/prompts`) and for the platform (`/platform/ai/prompts`)."""

import uuid
from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.ai.prompts import service
from app.ai.prompts.catalog import MAX_CHARS
from app.api.deps import Signed, require, tenant_of
from app.api.schemas import Out
from app.core.permissions import Perm

router = APIRouter(prefix="/api/v1", tags=["ai"])
TENANT = require(Perm.SETTINGS_MANAGE)
PLATFORM = require(Perm.PLATFORM_MANAGE)


class PromptItemOut(Out):
    key: str
    group: str
    source: str  # own | platform | original
    version: int | None
    changed_at: datetime | None
    author: str | None
    base_changed: bool


class PromptBaseOut(Out):
    level: str  # platform | original
    text: str
    version: int | None


class PromptVersionOut(Out):
    number: int
    text: str
    note: str | None
    author: str
    created_at: datetime
    active: bool


class PromptOut(Out):
    key: str
    group: str
    text: str
    base: PromptBaseOut
    release: str
    active: int | None
    revision: str
    base_changed: bool
    locked: str | None
    variables: list[str]
    conditions: list[str]
    versions: list[PromptVersionOut]


class PromptSaveIn(BaseModel):
    text: str = Field(max_length=MAX_CHARS + 1000)
    note: str | None = Field(None, max_length=service.NOTE_MAX)
    revision: str = Field(max_length=40)


class PromptActivateIn(BaseModel):
    number: int | None = None  # null: the text of the level above
    revision: str = Field(max_length=40)


class PromptPreviewIn(BaseModel):
    text: str = Field(max_length=MAX_CHARS + 1000)


class PromptPreviewOut(Out):
    text: str


async def _save(s: Signed, tenant_id: uuid.UUID | None, key: str, body: PromptSaveIn) -> dict:
    await service.save(s.db, s.actor, tenant_id, key, value=body.text, note=body.note, revision=body.revision)
    await s.db.commit()
    return await service.detail(s.db, tenant_id, key)


async def _activate(s: Signed, tenant_id: uuid.UUID | None, key: str, body: PromptActivateIn) -> dict:
    await service.activate(s.db, s.actor, tenant_id, key, number=body.number, revision=body.revision)
    await s.db.commit()
    return await service.detail(s.db, tenant_id, key)


@router.get("/ai/prompts", response_model=list[PromptItemOut])
async def tenant_prompts(s: Signed = Depends(TENANT)) -> list[dict]:
    return await service.overview(s.db, tenant_of(s))


@router.get("/ai/prompts/{key}", response_model=PromptOut)
async def tenant_prompt(key: str, s: Signed = Depends(TENANT)) -> dict:
    return await service.detail(s.db, tenant_of(s), key)


@router.post("/ai/prompts/{key}/versions", response_model=PromptOut, status_code=201)
async def save_tenant_prompt(key: str, body: PromptSaveIn, s: Signed = Depends(TENANT)) -> dict:
    return await _save(s, tenant_of(s), key, body)


@router.post("/ai/prompts/{key}/activate", response_model=PromptOut)
async def activate_tenant_prompt(key: str, body: PromptActivateIn, s: Signed = Depends(TENANT)) -> dict:
    return await _activate(s, tenant_of(s), key, body)


@router.post("/ai/prompts/{key}/preview", response_model=PromptPreviewOut)
async def preview_tenant_prompt(key: str, body: PromptPreviewIn, s: Signed = Depends(TENANT)) -> dict:
    return {"text": service.preview(key, body.text)}


@router.get("/platform/ai/prompts", response_model=list[PromptItemOut])
async def platform_prompts(s: Signed = Depends(PLATFORM)) -> list[dict]:
    return await service.overview(s.db, None)


@router.get("/platform/ai/prompts/{key}", response_model=PromptOut)
async def platform_prompt(key: str, s: Signed = Depends(PLATFORM)) -> dict:
    return await service.detail(s.db, None, key)


@router.post("/platform/ai/prompts/{key}/versions", response_model=PromptOut, status_code=201)
async def save_platform_prompt(key: str, body: PromptSaveIn, s: Signed = Depends(PLATFORM)) -> dict:
    return await _save(s, None, key, body)


@router.post("/platform/ai/prompts/{key}/activate", response_model=PromptOut)
async def activate_platform_prompt(key: str, body: PromptActivateIn, s: Signed = Depends(PLATFORM)) -> dict:
    return await _activate(s, None, key, body)


@router.post("/platform/ai/prompts/{key}/preview", response_model=PromptPreviewOut)
async def preview_platform_prompt(key: str, body: PromptPreviewIn, s: Signed = Depends(PLATFORM)) -> dict:
    return {"text": service.preview(key, body.text)}
