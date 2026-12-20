"""System status of the tenant: the Nexum stack as it serves the tenant (System status page)."""

from fastapi import APIRouter, Depends

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import TenantStatusOut
from app.core.permissions import Perm
from app.services import tenant_status

router = APIRouter(prefix="/api/v1", tags=["status"])


@router.get("/status", response_model=TenantStatusOut)
async def status(s: Signed = Depends(require(Perm.CONNECTOR_READ))) -> TenantStatusOut:
    return TenantStatusOut(**await tenant_status.tenant_status(s.db, tenant_of(s), s.actor.organization_scope()))
