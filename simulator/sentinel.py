"""Microsoft Sentinel emulation: the Entra ID token endpoint and the Sentinel incidents API.

Same paths, parameters and response shapes as the real API (2024-03-01), under two prefixes that the
connector uses as its login and management endpoints:

    POST /sentinel/login/{tenant}/oauth2/v2.0/token
    GET  /sentinel/management/subscriptions/{sub}/resourceGroups/{rg}/providers/Microsoft.OperationalInsights/
         workspaces/{workspace}/providers/Microsoft.SecurityInsights/incidents
    POST .../incidents/{name}/entities
    GET  .../incidents/{name}            PUT .../incidents/{name}  (labels, closing; etag checked)
    GET  .../incidents/{name}/comments   PUT .../incidents/{name}/comments/{id}
    POST /sentinel/loganalytics/v1/workspaces/{workspace}/query      (Log Analytics query API, KQL emulation)
    GET  /sentinel/loganalytics/v1/workspaces/{workspace}/metadata   (the workspace schema: tables and columns)

The workspace name (management API) and the workspace id (query API) are the scenario source's key.
"""

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlencode

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from simulator import engine, kql, logs, writes
from simulator.kql import values as kql_values
from simulator.state import serving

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
    tl = serving(workspace)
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
    tl = serving(workspace)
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


def _modified(inc: engine.Incident, state: dict[str, Any]) -> datetime:
    """Last change: the scenario's, or a client's write."""
    w = writes.of(inc.source, inc.name)["modified"]
    return max(state["modified"], datetime.fromisoformat(w)) if w else state["modified"]


def _incident(base: str, inc: engine.Incident, state: dict[str, Any]) -> dict[str, Any]:
    t = inc.template
    modified = _modified(inc, state)
    props: dict[str, Any] = {
        "title": engine.render(t.title, inc.values),
        "description": engine.render(t.description, inc.values),
        "severity": state["severity"], "status": state["status"], "incidentNumber": inc.number,
        "incidentUrl": f"https://portal.azure.com/#asset/Microsoft_Azure_Security_Insights/Incident{base}/Incidents/{inc.name}",
        "createdTimeUtc": _iso(inc.created), "lastModifiedTimeUtc": _iso(modified),
        "firstActivityTimeUtc": _iso(inc.created - timedelta(minutes=12)),
        "lastActivityTimeUtc": _iso(inc.created - timedelta(minutes=2)),
        "additionalData": {"alertsCount": 1, "tactics": list(t.tactics), "techniques": list(t.techniques),
                           "alertProductNames": list(t.products)},
        "labels": [{"labelName": x, "labelType": "User"} for x in writes.of(inc.source, inc.name)["labels"]],
        "relatedAnalyticRuleIds": [],
    }
    if state["classification"]:
        props["classification"] = state["classification"]
    closed = writes.of(inc.source, inc.name).get("closed")
    if closed:  # closed by a client (Nexum): it wins over the scenario
        props["status"] = "Closed"
        props["classification"] = closed["classification"]
        if closed.get("comment"):
            props["classificationComment"] = closed["comment"]
    if inc.malformed:
        # A record the connector cannot normalise: it must go to quarantine, not stop the run.
        props.pop("title")
        props.pop("severity")
    return {"id": f"{base}/Incidents/{inc.name}", "name": inc.name, "etag": f'"{modified.timestamp()}"',
            "type": "Microsoft.SecurityInsights/Incidents", "properties": props}


@router.get(PREFIX + "/incidents")
async def incidents(request: Request, sub: str, rg: str, workspace: str,
                    authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(workspace, authorization)
    if problem:
        return problem
    tl = serving(workspace)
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
    items = sorted(tl.incidents(workspace, now), key=lambda x: (_modified(*x), x[0].number))
    if since:
        items = [x for x in items if _modified(*x) >= since]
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


def _one(workspace: str, name: str) -> tuple[engine.Incident, dict[str, Any]] | JSONResponse:
    tl = serving(workspace)
    assert tl is not None
    found = next(((i, st) for i, st in tl.incidents(workspace, engine.now()) if i.name == name), None)
    return found or _error(404, "NotFound", f"Incident '{name}' not found")


@router.get(PREFIX + "/incidents/{name}")
async def get_incident(request: Request, sub: str, rg: str, workspace: str, name: str,
                       authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(workspace, authorization) or _one(workspace, name)
    if isinstance(found, JSONResponse):
        return found
    return JSONResponse(_incident(str(request.url).split("/incidents")[0], *found))


@router.put(PREFIX + "/incidents/{name}")
async def put_incident(request: Request, sub: str, rg: str, workspace: str, name: str,
                       authorization: str | None = Header(None)) -> JSONResponse:
    """Labels and closing (status Closed with a classification) are applied; the etag must match the current one
    (412 otherwise), as in Sentinel."""
    found = _check(workspace, authorization) or _one(workspace, name)
    if isinstance(found, JSONResponse):
        return found
    base = str(request.url).split("/incidents")[0]
    body = await request.json()
    current = _incident(base, *found)
    if body.get("etag") and body["etag"] != current["etag"]:
        return _error(412, "PreconditionFailed", "The incident was changed: read it again")
    props = body.get("properties") or {}
    if not props.get("title") or not props.get("severity") or not props.get("status"):
        return _error(400, "BadRequest", "title, severity and status are required")
    if props["status"] == "Closed" and current["properties"].get("status") != "Closed":
        if props.get("classification") not in ("TruePositive", "BenignPositive", "FalsePositive", "Undetermined"):
            return _error(400, "BadRequest", "classification is required to close an incident")
        writes.set_closed(found[0].source, name, props["classification"], props.get("classificationComment"),
                          engine.now())
    labels = [x.get("labelName", "") for x in props.get("labels") or [] if x.get("labelName")]
    writes.set_labels(found[0].source, name, labels, engine.now())
    return JSONResponse(_incident(base, *found))


@router.get(PREFIX + "/incidents/{name}/comments")
async def comments(sub: str, rg: str, workspace: str, name: str,
                   authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(workspace, authorization) or _one(workspace, name)
    if isinstance(found, JSONResponse):
        return found
    items = writes.of(found[0].source, name)["comments"]
    return JSONResponse({"value": [{"name": cid, "properties": {"message": c["message"], "createdTimeUtc": c["created"],
                                                                 "author": {"name": c["author"]}}}
                                   for cid, c in sorted(items.items(), key=lambda x: x[1]["created"])]})


@router.put(PREFIX + "/incidents/{name}/comments/{comment_id}")
async def put_comment(request: Request, sub: str, rg: str, workspace: str, name: str, comment_id: str,
                      authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(workspace, authorization) or _one(workspace, name)
    if isinstance(found, JSONResponse):
        return found
    message = ((await request.json()).get("properties") or {}).get("message") or ""
    if not message or len(message) > 30000:
        return _error(400, "BadRequest", "properties.message is required (up to 30,000 characters)")
    c, created = writes.put_comment(found[0].source, name, comment_id, message, "Nexum app", engine.now())
    return JSONResponse({"name": comment_id, "properties": {"message": c["message"], "createdTimeUtc": c["created"],
                                                              "author": {"name": c["author"]}}},
                        status_code=201 if created else 200)


@router.post(PREFIX + "/incidents/{name}/entities")
async def entities(sub: str, rg: str, workspace: str, name: str,
                   authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(workspace, authorization)
    if problem:
        return problem
    tl = serving(workspace)
    assert tl is not None
    inc = tl.find(workspace, name, engine.now())
    if inc is None:
        return _error(404, "NotFound", f"Incident '{name}' not found")
    return JSONResponse({"entities": inc.entities, "metaData": []})


def _timespan(value: str | None, now: datetime) -> tuple[datetime, datetime] | None:
    """ISO 8601 `start/end` or a duration back from now (`P7D`, `PT12H`)."""
    if not value:
        return None
    if "/" in value:
        a, b = value.split("/", 1)
        return (datetime.fromisoformat(a.replace("Z", "+00:00")), datetime.fromisoformat(b.replace("Z", "+00:00")))
    m = re.fullmatch(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?)?", value)
    if not m:
        raise ValueError(value)
    d, h, mi = (int(x or 0) for x in m.groups())
    return now - timedelta(days=d, hours=h, minutes=mi), now


def _cell(v: object) -> object:
    if isinstance(v, datetime):
        return _iso(v)
    if isinstance(v, timedelta):
        return kql_values.format_timespan(v)
    if isinstance(v, list):
        return [_cell(x) for x in v]
    if isinstance(v, dict):
        return {k: _cell(x) for k, x in v.items()}
    return v


def _type(v: object) -> str:
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, datetime):
        return "datetime"
    if isinstance(v, timedelta):
        return "timespan"
    if isinstance(v, int):
        return "long"
    if isinstance(v, float):
        return "real"
    return "dynamic" if isinstance(v, list | dict) else "string"


def _column_type(column: str, rows: list[dict[str, Any]]) -> str:
    """The type of the first non-null value of the column (string when there is none)."""
    return _type(next((r[column] for r in rows if r.get(column) is not None), None))


@router.post("/sentinel/loganalytics/v1/workspaces/{workspace}/query")
async def query(workspace: str, request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(workspace, authorization)
    if problem:
        return problem
    tl = serving(workspace)
    assert tl is not None
    body = await request.json()
    text = body.get("query") if isinstance(body, dict) else None
    if not isinstance(text, str) or not text.strip():
        return _error(400, "BadArgumentError", "The request had some invalid properties: query")
    now = engine.now()
    try:
        span = _timespan(body.get("timespan"), now)
    except ValueError:
        return _error(400, "BadArgumentError", "Invalid timespan")
    data = logs.tables(tl, workspace, now)
    if span:
        data = {k: [r for r in rows if span[0] <= r["TimeGenerated"] <= span[1]] for k, rows in data.items()}
    schemas = {name: [c for c, _ in cols] for name, cols in logs.SCHEMAS.items()}
    try:
        columns, rows = kql.run(text, data, now, schemas)
    except Exception as exc:  # noqa: BLE001 - kql.run raises KqlError only; any failure of a query is a 400
        return _error(400, "BadArgumentError", f"Simulated KQL subset: {exc}")
    return JSONResponse({"tables": [{"name": "PrimaryResult",
                                     "columns": [{"name": c, "type": _column_type(c, rows)} for c in columns],
                                     "rows": [[_cell(r.get(c)) for c in columns] for r in rows]}]})


@router.get("/sentinel/loganalytics/v1/workspaces/{workspace}/metadata")
async def metadata(workspace: str, authorization: str | None = Header(None)) -> JSONResponse:
    """The workspace schema, in the shape of the Log Analytics metadata API (tables with their columns)."""
    problem = _check(workspace, authorization)
    if problem:
        return problem
    return JSONResponse({"tables": [{"id": f"t/{name}", "name": name, "timespanColumn": "TimeGenerated",
                                     "columns": [{"name": c, "type": t} for c, t in cols]}
                                    for name, cols in logs.SCHEMAS.items()]})
