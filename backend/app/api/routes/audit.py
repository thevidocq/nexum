"""Audit log: tenant view (audit.read) and platform view (platform.audit.read), with CSV export."""

import csv
import io
import json
from datetime import datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import Select, select

from app.api.deps import Signed, require
from app.api.schemas import AuditOut, AuditPage
from app.core.permissions import Perm
from app.models import AuditRecord

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])

MAX_EXPORT = 50_000


def _out(r: AuditRecord) -> AuditOut:
    return AuditOut(id=r.id, ts=r.ts, tenant_id=r.tenant_id, actor_type=r.actor_type, actor_id=r.actor_id,
                    actor_label=r.actor_label, actor_ip=str(r.actor_ip) if r.actor_ip else None, action=r.action,
                    target_type=r.target_type, target_id=r.target_id, target_label=r.target_label,
                    outcome=r.outcome, changes=r.changes, request_id=r.request_id)


def _query(s: Signed, action: str | None, actor: str | None, outcome: str | None, target: str | None,
           since: datetime | None, until: datetime | None) -> Select:
    if s.actor.can(Perm.PLATFORM_AUDIT_READ):
        q = select(AuditRecord)  # platform scope: every tenant and the platform chain
    else:
        q = select(AuditRecord).where(AuditRecord.tenant_id == s.actor.tenant_id)
    if action:
        q = q.where(AuditRecord.action.startswith(action))
    if actor:
        q = q.where(AuditRecord.actor_label.ilike(f"%{_like(actor)}%", escape="\\"))
    if outcome:
        q = q.where(AuditRecord.outcome == outcome)
    if target:
        q = q.where(AuditRecord.target_label.ilike(f"%{_like(target)}%", escape="\\"))
    if since:
        q = q.where(AuditRecord.ts >= since)
    if until:
        q = q.where(AuditRecord.ts < until)
    return q


def _like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@router.get("", response_model=AuditPage)
async def list_audit(
    action: str | None = Query(None, max_length=64), actor: str | None = Query(None, max_length=120),
    outcome: str | None = Query(None, pattern="^(succeeded|denied|failed)$"),
    target: str | None = Query(None, max_length=120),
    since: datetime | None = None, until: datetime | None = None,
    before_id: int | None = None, limit: int = Query(50, ge=1, le=200),
    s: Signed = Depends(require(Perm.AUDIT_READ, Perm.PLATFORM_AUDIT_READ)),
) -> AuditPage:
    q = _query(s, action, actor, outcome, target, since, until)
    if before_id is not None:
        q = q.where(AuditRecord.id < before_id)
    rows = (await s.db.scalars(q.order_by(AuditRecord.id.desc()).limit(limit + 1))).all()
    more = len(rows) > limit
    rows = rows[:limit]
    return AuditPage(items=[_out(r) for r in rows], next_before_id=rows[-1].id if more and rows else None)


def _cell(value: str | None) -> str:
    """A text for a spreadsheet, which runs a cell that starts with one of these as a formula (a quote before it makes
    it a text): names and titles are written by others, attackers included."""
    value = value or ""
    return "'" + value if value.startswith(("=", "+", "-", "@", "\t", "\r")) else value


@router.get("/export.csv")
async def export_audit(
    action: str | None = Query(None, max_length=64), actor: str | None = Query(None, max_length=120),
    outcome: str | None = Query(None, pattern="^(succeeded|denied|failed)$"),
    target: str | None = Query(None, max_length=120),
    since: datetime | None = None, until: datetime | None = None,
    s: Signed = Depends(require(Perm.AUDIT_READ, Perm.PLATFORM_AUDIT_READ)),
) -> StreamingResponse:
    q = _query(s, action, actor, outcome, target, since, until).order_by(AuditRecord.id.desc()).limit(MAX_EXPORT)
    rows = (await s.db.scalars(q)).all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "ts", "tenant_id", "actor_type", "actor", "actor_ip", "action", "target_type", "target",
                "outcome", "changes", "request_id", "hash"])
    for r in rows:
        w.writerow([r.id, r.ts.isoformat(), r.tenant_id or "", r.actor_type, _cell(r.actor_label), r.actor_ip or "",
                    r.action, r.target_type or "", _cell(r.target_label), r.outcome,
                    "" if r.changes is None else json.dumps(r.changes), _cell(r.request_id), r.hash])
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": 'attachment; filename="nexum-audit.csv"'})
