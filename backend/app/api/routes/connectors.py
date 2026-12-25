"""Connectors of the caller's tenant: types, configuration, test, integration log."""

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, Header, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import func, select

from app.api.deps import Signed, require, tenant_of
from app.api.schemas import (
    ConnectorFieldOut,
    ConnectorHealthOut,
    ConnectorIn,
    ConnectorOut,
    ConnectorTypeOut,
    ConnectorUpdateIn,
    QuarantineOut,
    Ref,
    RunErrorOut,
    RunOut,
)
from app.connectors import registry
from app.core.errors import Invalid
from app.core.permissions import Perm
from app.investigation import schema as source_schema
from app.models import Alarm, Connector, ConnectorError, ConnectorRun, ConnectorState, IngestQuarantine, Organization
from app.services import connectors, idempotency

router = APIRouter(prefix="/api/v1", tags=["connectors"])

READ = require(Perm.CONNECTOR_READ)
MANAGE = require(Perm.CONNECTOR_MANAGE)


def _out(c: Connector, st: ConnectorState | None, organization_name: str, alarms_24h: int = 0) -> ConnectorOut:
    return ConnectorOut(
        id=c.id, type=c.type, name=c.name, organization=Ref(id=c.organization_id, name=organization_name), enabled=c.enabled,
        simulated=c.simulated,
        settings=c.config, secrets_set=connectors.secret_names(c),
        secret_hints=connectors.secret_hints(c), poll_interval_s=c.poll_interval_s,
        min_severity=c.min_severity, severity_map=c.severity_map, import_closed=c.import_closed,
        initial_lookback_hours=c.initial_lookback_hours, version=c.version, created_at=c.created_at,
        state=ConnectorHealthOut(
            health=st.health, last_run_at=st.last_run_at, last_success_at=st.last_success_at,
            consecutive_failures=st.consecutive_failures, circuit_open_until=st.circuit_open_until,
            last_error_code=st.last_error_code, last_error_message=st.last_error_message,
            last_ingestion_lag_ms=st.last_ingestion_lag_ms) if st else None,
        alarms_24h=alarms_24h,
    )


@router.get("/connector-types", response_model=list[ConnectorTypeOut])
async def types(_: Signed = Depends(READ)) -> list[ConnectorTypeOut]:
    return [ConnectorTypeOut(
        type=p.type_id, category=p.category, source_severities=list(p.source_severities),
        default_severity_map=p.default_severity_map,
        fields=[ConnectorFieldOut(name=f.name, kind=f.kind, required=f.required, options=list(f.options),
                                  default=f.default, max_length=f.max_length) for f in p.fields],
    ) for p in registry.plugins().values()]


@router.get("/connectors", response_model=list[ConnectorOut])
async def list_(s: Signed = Depends(READ)) -> list[ConnectorOut]:
    tid = tenant_of(s)
    since = datetime.now(UTC) - timedelta(hours=24)
    counts = dict((await s.db.execute(select(Alarm.connector_id, func.count()).where(
        Alarm.tenant_id == tid, Alarm.created_at >= since).group_by(Alarm.connector_id))).all())
    rows = await connectors.list_connectors(s.db, tid, s.actor.organization_scope())
    return [_out(c, st, cn, counts.get(c.id, 0)) for c, st, cn in rows]


async def _one(s: Signed, connector_id: uuid.UUID) -> ConnectorOut:
    c = await connectors.get_connector(s.db, tenant_of(s), connector_id, s.actor.organization_scope())
    st = await s.db.get(ConnectorState, c.id)
    name = await s.db.scalar(select(Organization.name).where(Organization.id == c.organization_id))
    return _out(c, st, name or "")


@router.get("/connectors/{connector_id}", response_model=ConnectorOut)
async def get_one(connector_id: uuid.UUID, s: Signed = Depends(READ)) -> ConnectorOut:
    return await _one(s, connector_id)


@router.post("/connectors", response_model=ConnectorOut, status_code=201)
async def create(body: ConnectorIn, request: Request, s: Signed = Depends(MANAGE),
                 idempotency_key: str | None = Header(None, alias="Idempotency-Key")) -> Response:
    key = idempotency.check_key(idempotency_key)
    sig = idempotency.signature("POST", request.url.path, body)
    if key and (stored := await idempotency.lookup(s.db, s.user.id, key, sig)):
        return JSONResponse(stored[1], status_code=stored[0])
    c = await connectors.create(s.db, s.actor, tenant_of(s), **body.model_dump())
    await s.db.flush()
    out = (await _one(s, c.id)).model_dump(mode="json")
    if key:
        await idempotency.store(s.db, s.user.id, s.actor.tenant_id, key, sig, 201, out)
    await s.db.commit()
    return JSONResponse(out, status_code=201)


@router.patch("/connectors/{connector_id}", response_model=ConnectorOut)
async def update(connector_id: uuid.UUID, body: ConnectorUpdateIn, s: Signed = Depends(MANAGE)) -> ConnectorOut:
    await connectors.update_connector(s.db, s.actor, tenant_of(s), connector_id, **body.model_dump())
    await s.db.commit()
    return await _one(s, connector_id)


@router.delete("/connectors/{connector_id}", status_code=204)
async def delete(connector_id: uuid.UUID, s: Signed = Depends(MANAGE)) -> Response:
    await connectors.delete_connector(s.db, s.actor, tenant_of(s), connector_id)
    await s.db.commit()
    return Response(status_code=204)


@router.post("/connectors/{connector_id}/test", response_model=RunOut)
async def test(connector_id: uuid.UUID, s: Signed = Depends(MANAGE)):
    run = await connectors.test_connector(s.db, s.actor, tenant_of(s), connector_id)
    await s.db.commit()
    return run


@router.get("/connectors/{connector_id}/runs", response_model=list[RunOut])
async def runs(connector_id: uuid.UUID, status: str | None = Query(None, max_length=16),
               limit: int = Query(50, ge=1, le=200), s: Signed = Depends(READ)) -> list:
    c = await connectors.get_connector(s.db, tenant_of(s), connector_id, s.actor.organization_scope())
    q = select(ConnectorRun).where(ConnectorRun.connector_id == c.id)
    if status:
        q = q.where(ConnectorRun.status == status)
    return list((await s.db.scalars(q.order_by(ConnectorRun.started_at.desc()).limit(limit))).all())


@router.get("/connectors/{connector_id}/errors", response_model=list[RunErrorOut])
async def errors(connector_id: uuid.UUID, run_id: uuid.UUID | None = None, limit: int = Query(100, ge=1, le=500),
                 s: Signed = Depends(READ)) -> list:
    c = await connectors.get_connector(s.db, tenant_of(s), connector_id, s.actor.organization_scope())
    q = select(ConnectorError).where(ConnectorError.connector_id == c.id)
    if run_id:
        q = q.where(ConnectorError.run_id == run_id)
    return list((await s.db.scalars(q.order_by(ConnectorError.id.desc()).limit(limit))).all())


@router.get("/connectors/{connector_id}/quarantine", response_model=list[QuarantineOut])
async def quarantined(connector_id: uuid.UUID, limit: int = Query(100, ge=1, le=500),
                      s: Signed = Depends(READ)) -> list:
    c = await connectors.get_connector(s.db, tenant_of(s), connector_id, s.actor.organization_scope())
    return list((await s.db.scalars(select(IngestQuarantine).where(IngestQuarantine.connector_id == c.id)
                                    .order_by(IngestQuarantine.last_seen_at.desc()).limit(limit))).all())


class SchemaOut(BaseModel):
    queryable: bool
    status: str | None  # ok | failed; None: not read yet
    refreshed_at: datetime | None
    attempted_at: datetime | None
    error_code: str | None
    tables: list[dict]  # [{"name", "columns": [[name, type]], "has_data"}]


@router.get("/connectors/{connector_id}/schema", response_model=SchemaOut)
async def schema(connector_id: uuid.UUID, s: Signed = Depends(READ)) -> SchemaOut:
    """The source's schema as last read (tables, columns, which receive data), used by the investigation."""
    c = await connectors.get_connector(s.db, tenant_of(s), connector_id, s.actor.organization_scope())
    stored = await source_schema.stored(s.db, c.id)
    return SchemaOut(queryable=source_schema.queryable(c), status=stored.status if stored else None,
                     refreshed_at=stored.refreshed_at if stored else None,
                     attempted_at=stored.attempted_at if stored else None,
                     error_code=stored.error_code if stored else None, tables=stored.tables if stored else [])


@router.post("/connectors/{connector_id}/schema/refresh", status_code=202)
async def refresh_schema(connector_id: uuid.UUID, s: Signed = Depends(MANAGE)) -> Response:
    c = await connectors.get_connector(s.db, tenant_of(s), connector_id, s.actor.organization_scope())
    if not source_schema.queryable(c):
        raise Invalid("query_unsupported", "This source cannot be queried.")
    await source_schema.request_refresh(c)
    return Response(status_code=202)
