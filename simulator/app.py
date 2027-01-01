"""Simulator HTTP app: vendor emulations plus the control API used by `python -m app.cli sim`."""

import logging
from collections import Counter
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from simulator import engine, evaluation, secops, sentinel, splunk, state

log = logging.getLogger("nexum.simulator")


@asynccontextmanager
async def lifespan(_: FastAPI):
    state.restore()
    tl = state.running()
    log.info("simulator started; running scenario: %s", tl.scenario.name if tl else "none")
    yield


app = FastAPI(title="Nexum source simulator", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
app.include_router(sentinel.router)
app.include_router(splunk.router)
app.include_router(secops.router)


# How Nexum knows an incident, by the connector of its source: one is not enough for a SIEM that numbers its cases, where
# two sources have the same numbers.
IDENTIFIED = {"sentinel": lambda inc: inc.name, "splunk": splunk.event_id, "secops": lambda inc: str(inc.number)}


class StartRequest(BaseModel):
    scenario: str


@app.get("/_sim/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/_sim/scenarios")
async def scenarios() -> list[dict]:
    return [engine.load(n).summary() for n in engine.available()]


@app.get("/_sim/scenarios/{name}")
async def scenario(name: str) -> JSONResponse:
    try:
        return JSONResponse(engine.load(name).summary())
    except engine.ScenarioError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)


@app.post("/_sim/start")
async def start(req: StartRequest) -> JSONResponse:
    tl = state.running()
    if tl is not None:
        return JSONResponse({"error": f"scenario '{tl.scenario.name}' is already running; stop it first"},
                            status_code=409)
    try:
        tl = state.start(req.scenario)
    except engine.ScenarioError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    log.info("scenario %s started", tl.scenario.name)
    return JSONResponse(await status())


@app.post("/_sim/stop")
async def stop() -> dict:
    state.stop()
    log.info("scenario stopped")
    return {"running": None}


@app.post("/_sim/evaluation")
async def new_evaluation(cases: bool = False) -> dict:
    """A source with the evaluation's alarms as of now (`cases`: those of its cases), beside the running scenario
    (simulator/evaluation.py)."""
    return {"key": evaluation.key_for(engine.now(), cases),
            "organization": evaluation.GROUPS_ORGANIZATION if cases else evaluation.ORGANIZATION}


@app.get("/_sim/evaluation/{key}")
async def evaluation_answers(key: str) -> JSONResponse:
    found = evaluation.answers(key)
    return JSONResponse(found) if found else JSONResponse({"error": f"no evaluation '{key}'"}, status_code=404)


@app.get("/_sim/truth")
async def known_truth() -> JSONResponse:
    """What each incident of the running scenario is and what it belongs to, when its alarms are written as activities."""
    tl = state.running()
    found = [{"incident": IDENTIFIED[tl.scenario.sources[key].type](inc), "source": key, "activity": inc.activity, "kind": inc.kind, "expected": inc.expected,
              "why": inc.why}
             for key in (tl.scenario.sources if tl else ()) for inc, _ in tl.incidents(key, engine.now()) if inc.activity]
    return JSONResponse(found) if found else JSONResponse(
        {"error": "the running scenario has no alarms whose truth is known: use mssp-enterprise or mssp-enterprise-siems"}, status_code=404)


@app.get("/_sim/status")
async def status() -> dict:
    tl = state.running()
    if tl is None:
        return {"running": None}
    now = engine.now()
    sources = []
    for key, src in tl.scenario.sources.items():
        items = tl.incidents(key, now)
        by_status = Counter(s["status"] for _, s in items)
        fault = tl.active_fault(key, now, engine.FAULT_KINDS)
        sources.append({"key": key, "name": src.name, "type": src.type, "organization": src.organization,
                        "incidents": len(items), "by_status": dict(by_status),
                        "fault_now": fault.kind if fault else None})
    return {"running": tl.scenario.name, "started_at": tl.started_at.isoformat(), "sources": sources}
