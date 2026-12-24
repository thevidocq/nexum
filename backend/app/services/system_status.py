"""Platform view of System status: internal components and sources across tenants (super admin)."""

from datetime import UTC, datetime, timedelta

from redis.exceptions import RedisError
from sqlalchemy import and_, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.heartbeat import alive
from app.core.redis import get_redis
from app.ingestion import queue
from app.models import Alarm, Connector, ConnectorState, Tenant
from app.services import working


async def platform_status(db: AsyncSession, *, with_tenants: bool = True) -> dict:
    """Must run in platform scope. `with_tenants=False`: the components only (a tenant's System status)."""
    components: list[dict] = []
    head = await db.scalar(text("SELECT version_num FROM alembic_version"))
    components.append({"name": "database", "status": "ok", "detail": f"migration {head}"})

    instances: list[dict] = []
    jobs = {"queued": None, "pending": None}
    try:
        r = get_redis()
        await r.ping()
        components.append({"name": "redis", "status": "ok", "detail": None})
        instances = await alive(r)
        # Waiting = not yet delivered to a worker (group lag, Redis 7); pending = delivered, not yet acknowledged.
        # Both queues: the short jobs and the AI runs.
        jobs = {"queued": 0, "pending": 0}
        for stream in (queue.STREAM, queue.AI_STREAM):
            try:
                group = next((g for g in await r.xinfo_groups(stream) if g["name"] == queue.GROUP), None)
            except RedisError:
                group = None
            jobs["queued"] += (group.get("lag") or 0) if group else 0
            jobs["pending"] += (group.get("pending") or 0) if group else 0
    except (RedisError, OSError) as exc:
        components.append({"name": "redis", "status": "failing", "detail": type(exc).__name__})

    for service in ("worker", "scheduler"):
        n = sum(1 for i in instances if i["service"] == service)
        leader = any(i.get("leader") for i in instances if i["service"] == service)
        status = "ok" if n and (service != "scheduler" or leader) else "failing"
        components.append({"name": service, "status": status, "detail": f"{n}"})

    if not with_tenants:
        return {"generated_at": datetime.now(UTC), "components": components, "instances": instances, "jobs": jobs,
                "tenants": []}
    since = datetime.now(UTC) - timedelta(hours=24)
    alarms = (select(Alarm.tenant_id, func.count().label("n")).where(Alarm.created_at >= since)
              .group_by(Alarm.tenant_id).subquery())
    health = func.coalesce(ConnectorState.health, "unknown")
    at_work = and_(Connector.enabled.is_(True), Connector.organization_id.in_(working.organizations()))
    rows = (await db.execute(
        select(Tenant.id, Tenant.name, Tenant.simulated,
               func.count(Connector.id).filter(at_work),
               func.count(Connector.id).filter(at_work, health == "healthy"),
               func.count(Connector.id).filter(at_work, health == "degraded"),
               func.count(Connector.id).filter(at_work, health == "failing"),
               func.coalesce(func.max(alarms.c.n), 0))
        .select_from(Tenant)
        .outerjoin(Connector, Connector.tenant_id == Tenant.id)
        .outerjoin(ConnectorState, ConnectorState.connector_id == Connector.id)
        .outerjoin(alarms, alarms.c.tenant_id == Tenant.id)
        .group_by(Tenant.id).order_by(func.lower(Tenant.name))
    )).all()
    tenants = [{"id": r[0], "name": r[1], "simulated": r[2], "sources": r[3], "healthy": r[4], "degraded": r[5],
                "failing": r[6], "alarms_24h": r[7]} for r in rows]
    return {"generated_at": datetime.now(UTC), "components": components, "instances": instances,
            "jobs": jobs, "tenants": tenants}
