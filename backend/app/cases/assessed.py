"""Which alarms of a case its investigation has already been given to assess: they are never asked about again on its own."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiRun, Alarm


def in_chain(chain: dict | None) -> set[str]:
    """The alarms a run was given, even when the model said nothing of them."""
    return {str(x) for x in ((chain or {}).get("assessed") or []) + ((chain or {}).get("offered") or [])}


def decided(chain: dict | None) -> set[str]:
    """The alarms a verdict says something of: those of its case, and one of another case it left out, whose case was
    merged into this one since."""
    return {str(x) for x in (chain or {}).get("assessed") or []} | {
        str(x["alarm_id"]) for x in (chain or {}).get("left_out") or [] if x.get("alarm_id")}


async def seen(db: AsyncSession, lead: Alarm) -> set[str]:
    """By every run of the lead's current investigation; a rejected verdict opens them all again."""
    current = select(AiRun.investigation_id).where(AiRun.alarm_id == lead.id, AiRun.kind == "investigation") \
        .order_by(AiRun.created_at.desc()).limit(1).scalar_subquery()
    out: set[str] = set()
    for state, chain in (await db.execute(
            select(AiRun.review_state, AiRun.result["verdict"]["chain"]).where(
                AiRun.alarm_id == lead.id, AiRun.investigation_id == current, AiRun.status == "succeeded")
            .order_by(AiRun.created_at.desc()))).all():
        if state == "rejected":
            break
        out |= in_chain(chain)
    return out
