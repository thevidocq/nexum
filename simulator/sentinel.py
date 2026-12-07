"""Microsoft Sentinel emulation: the Entra ID token endpoint and the Sentinel incidents API.

Same paths, parameters and response shapes as the real API (2024-03-01), under two prefixes that the
connector uses as its login and management endpoints:

    POST /sentinel/login/{tenant}/oauth2/v2.0/token
    GET  /sentinel/management/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/
         workspaces/{workspace}/providers/Microsoft.SecurityInsights/incidents
    POST .../incidents/{name}/entities

The workspace name selects the scenario source (its key).
"""

from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from simulator import engine
from simulator.state import running

router = APIRouter()
PREFIX = "/sentinel/management/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/" \
         "workspaces/{workspace}/providers/Microsoft.SecurityInsights"
TOKEN = "sim-token"  # noqa: S105 - fake bearer token of the emulator
MAX_TOP = 100


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def _error(status: int, code: str, message: str, retry_after: int | None = None) -> JSONResponse:
    headers = {"Retry-After": str(retry_after)} if retry_after else None
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status, headers=headers)


def _fault(workspace: str, now: datetime) -> JSONResponse | None:
    tl = running()
    if tl is None:
        return None
    f = tl.active_fault(workspace, now, ("rate_limited", "server_error", "unavailable", "auth_failed"))
    if f is None:
        return None
    if f.kind == "rate_limited":
        return _error(429, "TooManyRequests", "Simulated throttling", retry_after=5)
    if f.kind == "server_error":
        return _error(500, "InternalServerError", "Simulated server error")
    if f.kind == "unavailable":
        return _error(503, "ServiceUnavailable", "Simulated outage", retry_after=30)
    return _error(401, "InvalidAuthenticationToken", "Simulated expired credentials")


def _check(workspace: str, authorization: str | None) -> JSONResponse | None:
    tl = running()
    if tl is None:
        return _error(404, "ResourceNotFound", "No scenario is running in the simulator")
    if workspace not in tl.scenario.sources or tl.scenario.sources[workspace].type != "sentinel":
        return _error(404, "ResourceNotFound", f"Workspace '{workspace}' is not in the running scenario")
    if authorization != f"Bearer {TOKEN}":
        return _error(401, "AuthenticationFailed", "Missing or invalid bearer token")
    return _fault(workspace, engine.now())


@router.post("/sentinel/login/{tenant}/oauth2/v2.0/token")
async def token(tenant: str, request: Request) -> JSONResponse:
    form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
    if form.get("grant_type") != "client_credentials" or not form.get("client_id") or not form.get("client_secret"):
        return JSONResponse({"error": "invalid_client", "error_description": "Simulated: client id and secret "
                             "are required"}, status_code=401)
    return JSONResponse({"access_token": TOKEN, "expires_in": 3600, "token_type": "Bearer"})


def _incident(base: str, inc: engine.Incident, state: dict[str, Any]) -> dict[str, Any]:
    t = inc.template
    props: dict[str, Any] = {
        "title": engine.render(t.title, inc.values),
        "description": engine.render(t.description, inc.values),
        "severity": state["severity"], "status": state["status"], "incidentNumber": inc.number,
        "incidentUrl": f"https://portal.azure.com/#asset/Microsoft_Azure_Security_Insights/Incident{base}/Incidents/{inc.name}",
        "createdTimeUtc": _iso(inc.created), "lastModifiedTimeUtc": _iso(state["modified"]),
        "firstActivityTimeUtc": _iso(inc.created - timedelta(minutes=12)),
        "lastActivityTimeUtc": _iso(inc.created - timedelta(minutes=2)),
        "additionalData": {"alertsCount": 1, "tactics": list(t.tactics), "techniques": list(t.techniques),
                           "alertProductNames": list(t.products)},
        "labels": [], "relatedAnalyticRuleIds": [],
    }
    if state["classification"]:
        props["classification"] = state["classification"]
    if inc.malformed:
        # A record the connector cannot normalise: it must go to quarantine, not stop the run.
        props.pop("title")
        props.pop("severity")
    return {"id": f"{base}/Incidents/{inc.name}", "name": inc.name, "etag": f'"{state["modified"].timestamp()}"',
            "type": "Microsoft.SecurityInsights/Incidents", "properties": props}


@router.get(PREFIX + "/incidents")
async def incidents(request: Request, sub: str, rg: str, workspace: str,
                    authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(workspace, authorization)
    if problem:
        return problem
    tl = running()
    assert tl is not None
    params = request.query_params
    if not params.get("api-version"):
        return _error(400, "MissingApiVersionParameter", "The api-version query parameter is required")
    since = None
    flt = params.get("$filter")
    if flt:
        try:
            since = datetime.fromisoformat(flt.split(" ge ")[1].strip().replace("Z", "+00:00"))
        except (IndexError, ValueError):
            return _error(400, "BadRequest", "Unsupported $filter: only properties/lastModifiedTimeUtc ge <time>")
    now = engine.now()
    items = sorted(tl.incidents(workspace, now), key=lambda x: (x[1]["modified"], x[0].number))
    if since:
        items = [x for x in items if x[1]["modified"] >= since]
    try:
        top = min(int(params.get("$top") or MAX_TOP), MAX_TOP)
        skip = int(params.get("$skipToken") or 0)
    except ValueError:
        return _error(400, "BadRequest", "Invalid $top or $skipToken")
    base = str(request.url).split("/incidents")[0]
    page = [_incident(base, inc, state) for inc, state in items[skip:skip + top]]
    body: dict[str, Any] = {"value": page}
    if skip + top < len(items):
        query = {"api-version": params["api-version"], "$top": str(top), "$skipToken": str(skip + top)}
        if flt:
            query["$filter"] = flt
        if params.get("$orderby"):
            query["$orderby"] = params["$orderby"]
        body["nextLink"] = f"{base}/incidents?{urlencode(query)}"
    return JSONResponse(body)


@router.post(PREFIX + "/incidents/{name}/entities")
async def entities(sub: str, rg: str, workspace: str, name: str,
                   authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(workspace, authorization)
    if problem:
        return problem
    tl = running()
    assert tl is not None
    inc = tl.find(workspace, name, engine.now())
    if inc is None:
        return _error(404, "NotFound", f"Incident '{name}' not found")
    return JSONResponse({"entities": inc.entities, "metaData": []})
