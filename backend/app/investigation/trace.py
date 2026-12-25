"""What happened behind an investigation: who the agent talked to, when, for how long and at what cost.

Built from what every run already stores, so it exists for past investigations too: the log of the requests to the
language models and to Mentis (`ai_requests`: end, duration, tokens) and the steps (what was asked and answered; the
page has them already, here only their number). Nothing of the content is in the trace.

A query, a lookup or a correlation has no duration of its own: it starts when the model's reply that asked for it ends,
or the step before it does, and ends when its step is stored."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AiRequest, AiRun, InvestigationStep

# Who is on the other side of an exchange, by the kind of a step and by what a run is doing now (app/ai/run_control.py).
OF_STEP = {"query": "source", "lookup": "integration", "related": "related"}
OF_ACTIVITY = {"model": "model", "check": "check", "query": "source", "lookup": "integration", "mentis": "knowledge"}


@dataclass
class Exchange:
    party: str  # alarm (its classification) | model | check | source | integration | related | knowledge
    started_at: datetime
    ended_at: datetime | None  # none: going on
    status: str = "ok"
    seq: int | None = None  # the step with its content
    purpose: str | None = None  # of a request to the model: verdict
    integration: str | None = None  # which one, by its name in the organization
    detail: str | None = None  # of an exchange going on, before its step is stored: the purpose of the query
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    error_code: str | None = None


async def of_run(db: AsyncSession, run: AiRun, steps: list[InvestigationStep], activity: dict[str, Any] | None) -> list[Exchange]:
    requests = list((await db.scalars(select(AiRequest).where(AiRequest.run_id == run.id, AiRequest.tenant_id == run.tenant_id)
                                      .order_by(AiRequest.created_at, AiRequest.id))).all())
    return build(run.started_at or run.created_at, steps, requests, activity if run.status == "running" else None)


def build(start: datetime, steps: list[InvestigationStep], requests: list[AiRequest],
          activity: dict[str, Any] | None = None) -> list[Exchange]:
    """The exchanges in the order they began."""
    triage = next((s for s in steps if s.kind == "triage"), None)
    out = [_to_model(r, triage) for r in requests if r.service == "llm"]
    out += _to_mentis([r for r in requests if r.service == "mentis"], steps, triage)
    ends = sorted(e.ended_at for e in out if e.party in ("model", "alarm") and e.ended_at)
    before = start
    for s in steps:
        if (party := OF_STEP.get(s.kind)) is None:
            continue
        asked = max([before, *(t for t in ends if t <= s.created_at)])
        out.append(Exchange(party, min(asked, s.created_at), s.created_at, status=s.status, seq=s.seq,
                            integration=(s.data or {}).get("integration") if party == "integration" else None,
                            error_code=(s.data or {}).get("reason") if s.status in ("failed", "refused") else None))
        before = s.created_at
    if activity and (party := OF_ACTIVITY.get(str(activity.get("kind")))) and activity.get("since") \
            and not any(e.party == party and e.ended_at is None for e in out):
        since = datetime.fromtimestamp(float(activity["since"]), UTC)
        # The activity outlives what it says by a moment: one already in the log is over.
        if not any(e.party in (party, "alarm") and e.ended_at and e.started_at >= since - timedelta(seconds=1) for e in out):
            out.append(Exchange("alarm" if party == "model" and triage is None else party, since, None, status="running",
                                integration=_named(activity.get("detail")) if party == "integration" else None,
                                detail=activity.get("detail") if party == "source" else None))
    return sorted(out, key=lambda e: e.started_at)


def _named(detail: Any) -> str | None:
    """The integration of a lookup going on, said as `Product (name)`."""
    return str(detail).partition(" (")[2][:-1] or None if detail else None


def _to_model(r: AiRequest, triage: InvestigationStep | None) -> Exchange:
    began = r.created_at - timedelta(milliseconds=r.duration_ms)
    # Requests logged before they said what they were for: those that end before the classification is stored made it.
    old = r.purpose == "analysis" and triage is not None and r.created_at <= triage.created_at
    classifies = old or r.purpose == "classification"
    return Exchange("alarm" if classifies else "check" if r.purpose == "check" else "model", began, r.created_at,
                    status="ok" if r.outcome == "succeeded" else "failed", seq=triage.seq if classifies and triage else None,
                    purpose="verdict" if r.purpose == "verdict" else None, model=r.model, input_tokens=r.input_tokens,
                    output_tokens=r.output_tokens, error_code=r.error_code)


def _to_mentis(requests: list[AiRequest], steps: list[InvestigationStep], triage: InvestigationStep | None) -> list[Exchange]:
    """The consultations of Mentis. They are asked one after another in the order of their steps; the classification's
    is kept on its step."""
    asked = [s for s in steps if s.kind == "context"]
    if triage is not None and ((triage.data or {}).get("context") or triage.status == "running"):
        asked.insert(0, triage)
    out = []
    left = iter(sorted(requests, key=lambda r: r.created_at - timedelta(milliseconds=r.duration_ms)))
    for s in asked:
        # A question given up before its answer (the verdict waits so long) has no request in the log, nor its own reason.
        given_up = s.kind == "context" and s.status == "failed" and "error_detail" not in (s.data or {})
        r = None if given_up else next(left, None)
        if r is not None:
            out.append(Exchange("knowledge", r.created_at - timedelta(milliseconds=r.duration_ms), r.created_at, seq=s.seq,
                                status="ok" if r.outcome == "succeeded" else "failed", error_code=r.error_code))
        elif s.status == "running":
            out.append(Exchange("knowledge", s.created_at, None, status="running", seq=s.seq))
        else:  # ended without an answer: the run was stopped, or its request was never sent
            out.append(Exchange("knowledge", s.created_at, s.created_at, status="failed", seq=s.seq,
                                error_code=(s.data or {}).get("error_code")))
    return out


def totals(exchanges: list[Exchange]) -> tuple[int, int]:
    return sum(e.input_tokens for e in exchanges), sum(e.output_tokens for e in exchanges)


__all__ = ["Exchange", "build", "of_run", "totals"]
