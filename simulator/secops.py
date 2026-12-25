"""Google Security Operations emulation: the Chronicle API calls of the SecOps connector.

    POST /secops/oauth                                   JWT bearer grant (any signed assertion)
    GET  /secops/api/v1/{instance}/cases                 newest created first, pageSize / pageToken
    GET  /secops/api/v1/{instance}/cases/{id}
    GET  /secops/api/v1/{instance}/cases/{id}/caseAlerts/-/involvedEntities
    GET  /secops/api/v1/{instance}/cases/{id}/caseComments        POST the same: a comment
    POST /secops/api/v1/{instance}/cases:executeBulkClose
    GET  /secops/api/v1/{instance}:udmSearch             query, timeRange.startTime/endTime, limit (simulator.udm)

{instance} is projects/{project}/locations/{region}/instances/{customer_id}; the customer id is the scenario source's
key, as the workspace name is for Sentinel. The source's incidents are its cases; its log tables are UDM events.
"""

import hashlib
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from simulator import engine, logs, udm, writes
from simulator.state import running

router = APIRouter()
INSTANCE = "/secops/api/v1/projects/{project}/locations/{region}/instances/{customer}"
TOKEN = "sim-secops-token"  # noqa: S105 - fake bearer token of the emulator
PRIORITY = {"High": "PRIORITY_HIGH", "Medium": "PRIORITY_MEDIUM", "Low": "PRIORITY_LOW",
            "Informational": "PRIORITY_INFO"}
ENTITY = {"account": ("USERUNIQNAME", "upn"), "ip": ("ADDRESS", "ip"), "ip_internal": ("ADDRESS", "ip_internal"),
          "host": ("HOSTNAME", "host"), "file_hash": ("FILEHASH", "hash"), "url": ("DESTINATIONURL", "url"),
          "process": ("PROCESS", "process"), "domain": ("DOMAIN", "domain_bad")}


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": status, "status": code, "message": message}}, status_code=status)


def _check(customer: str, authorization: str | None) -> JSONResponse | None:
    tl = running()
    if tl is None:
        return _error(404, "NOT_FOUND", "No scenario is running in the simulator")
    src = tl.scenario.sources.get(customer)
    if src is None or src.type != "secops":
        return _error(404, "NOT_FOUND", f"Instance '{customer}' is not in the running scenario")
    if authorization != f"Bearer {TOKEN}":
        return _error(401, "UNAUTHENTICATED", "Request had invalid authentication credentials.")
    f = tl.active_fault(customer, engine.now(), ("rate_limited", "server_error", "unavailable", "auth_failed"))
    if f is None:
        return None
    return {"rate_limited": _error(429, "RESOURCE_EXHAUSTED", "Simulated quota exceeded"),
            "server_error": _error(500, "INTERNAL", "Simulated error"),
            "unavailable": _error(503, "UNAVAILABLE", "Simulated outage"),
            "auth_failed": _error(401, "UNAUTHENTICATED", "Simulated expired credentials")}[f.kind]


def _ms(t: datetime) -> str:
    return str(int(t.timestamp() * 1000))


@router.post("/secops/oauth")
async def token(request: Request) -> JSONResponse:
    form = {k: v[0] for k, v in parse_qs((await request.body()).decode()).items()}
    if form.get("grant_type") != "urn:ietf:params:oauth:grant-type:jwt-bearer" or \
            len((form.get("assertion") or "").split(".")) != 3:
        return JSONResponse({"error": "invalid_grant", "error_description": "Simulated: a signed JWT assertion is "
                             "required"}, status_code=400)
    return JSONResponse({"access_token": TOKEN, "expires_in": 3600, "token_type": "Bearer"})


def _case(base: str, inc: engine.Incident, state: dict[str, Any]) -> dict[str, Any]:
    t, v = inc.template, inc.values
    w = writes.of(inc.source, inc.name)
    modified = max(state["modified"], datetime.fromisoformat(w["modified"])) if w["modified"] else state["modified"]
    closed = bool(w.get("closed")) or state["status"] == "Closed"
    case: dict[str, Any] = {
        "name": f"{base}/cases/{inc.number}", "displayName": engine.render(t.title, v),
        "description": engine.render(t.description, v), "createTime": _ms(inc.created), "updateTime": _ms(modified),
        "priority": PRIORITY[state["severity"]], "stage": "Investigation" if state["status"] == "Active" else "Triage",
        "status": "CLOSED" if closed else "OPENED", "alertCount": 1, "environment": "Default Environment",
        "products": [{"displayName": p} for p in t.products], "tags": [],
    }
    if closed:
        case["closureDetails"] = {"reason": (w.get("closed") or {}).get("classification") or "UNKNOWN"}
    if inc.malformed:
        case.pop("priority")  # a record the connector cannot normalise: it goes to quarantine
    return case


def _items(customer: str) -> list[tuple[engine.Incident, dict[str, Any]]]:
    tl = running()
    assert tl is not None
    return sorted(tl.incidents(customer, engine.now()), key=lambda x: x[0].created, reverse=True)


def _base(project: str, region: str, customer: str) -> str:
    return f"projects/{project}/locations/{region}/instances/{customer}"


@router.get(INSTANCE + "/cases")
async def list_cases(request: Request, project: str, region: str, customer: str,
                     authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(customer, authorization)
    if problem:
        return problem
    p = request.query_params
    try:
        size = min(int(p.get("pageSize") or 50), 1000)
        start = int(p.get("pageToken") or 0)
    except ValueError:
        return _error(400, "INVALID_ARGUMENT", "Invalid pageSize or pageToken")
    items = _items(customer)
    base = _base(project, region, customer)
    body: dict[str, Any] = {"cases": [_case(base, *x) for x in items[start:start + size]], "totalSize": len(items)}
    if start + size < len(items):
        body["nextPageToken"] = str(start + size)
    return JSONResponse(body)


def _find(customer: str, case_id: str) -> tuple[engine.Incident, dict[str, Any]] | None:
    return next(((i, s) for i, s in _items(customer) if str(i.number) == case_id), None)


@router.get(INSTANCE + "/cases/{case_id}")
async def get_case(project: str, region: str, customer: str, case_id: str,
                   authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(customer, authorization) or _find(customer, case_id)
    if isinstance(found, JSONResponse):
        return found
    if found is None:
        return _error(404, "NOT_FOUND", f"Case {case_id} not found")
    return JSONResponse(_case(_base(project, region, customer), *found))


@router.get(INSTANCE + "/cases/{case_id}/caseAlerts/-/involvedEntities")
async def involved_entities(project: str, region: str, customer: str, case_id: str,
                            authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(customer, authorization) or _find(customer, case_id)
    if isinstance(found, JSONResponse):
        return found
    if found is None:
        return _error(404, "NOT_FOUND", f"Case {case_id} not found")
    inc = found[0]
    base = _base(project, region, customer)
    out = []
    for n, kind in enumerate(inc.template.entities):
        typ, key = ENTITY[kind]
        out.append({"name": f"{base}/cases/{case_id}/caseAlerts/1/involvedEntities/{n + 1}",
                    "identifier": inc.values[key].upper() if typ == "HOSTNAME" else inc.values[key], "type": typ})
    return JSONResponse({"involvedEntities": out, "totalSize": len(out)})


@router.get(INSTANCE + "/cases/{case_id}/caseComments")
async def list_comments(project: str, region: str, customer: str, case_id: str,
                        authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(customer, authorization) or _find(customer, case_id)
    if isinstance(found, JSONResponse):
        return found
    if found is None:
        return _error(404, "NOT_FOUND", f"Case {case_id} not found")
    base = _base(project, region, customer)
    items = writes.of(customer, found[0].name)["comments"]
    return JSONResponse({"caseComments": [
        {"name": f"{base}/cases/{case_id}/caseComments/{cid}", "comment": c["message"], "user": c["author"],
         "createTime": _ms(datetime.fromisoformat(c["created"]))}
        for cid, c in sorted(items.items(), key=lambda x: x[1]["created"])], "totalSize": len(items)})


@router.post(INSTANCE + "/cases/{case_id}/caseComments")
async def create_comment(request: Request, project: str, region: str, customer: str, case_id: str,
                         authorization: str | None = Header(None)) -> JSONResponse:
    found = _check(customer, authorization) or _find(customer, case_id)
    if isinstance(found, JSONResponse):
        return found
    if found is None:
        return _error(404, "NOT_FOUND", f"Case {case_id} not found")
    text = str((await request.json()).get("comment") or "")
    if not text:
        return _error(400, "INVALID_ARGUMENT", "comment is required")
    now = engine.now()
    cid = hashlib.sha256(f"{case_id}:{text}:{now.isoformat()}".encode()).hexdigest()[:12]
    c, _ = writes.put_comment(customer, found[0].name, cid, text, "nexum@simulator.invalid", now)
    return JSONResponse({"name": f"{_base(project, region, customer)}/cases/{case_id}/caseComments/{cid}",
                         "comment": c["message"], "user": c["author"], "createTime": _ms(now)})


@router.post(INSTANCE + "/cases:executeBulkClose")
async def bulk_close(request: Request, project: str, region: str, customer: str,
                     authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(customer, authorization)
    if problem:
        return problem
    body = await request.json()
    ids = body.get("casesIds") or []
    if not ids or body.get("closeReason") not in ("MALICIOUS", "NOT_MALICIOUS", "MAINTENANCE", "INCONCLUSIVE",
                                                  "UNKNOWN"):
        return _error(400, "INVALID_ARGUMENT", "casesIds and a valid closeReason are required")
    now = engine.now()
    for number in ids:
        found = _find(customer, str(number))
        if found:
            writes.set_closed(customer, found[0].name, body["closeReason"], body.get("closeComment"), now)
    return JSONResponse({})


def _events(tl: engine.Timeline, customer: str, now: datetime) -> list[dict[str, Any]]:
    """The simulated log tables as UDM events (API JSON form)."""
    out = []
    t = logs.tables(tl, customer, now)
    for r in t.get("SigninLogs", []):
        out.append(("USER_LOGIN", r["TimeGenerated"], {
            "principal": {"ip": [r["IPAddress"]], "location": {"countryOrRegion": r["Location"], "city": r["City"]}},
            "target": {"user": {"emailAddresses": [r["UserPrincipalName"]], "userid": r["UserPrincipalName"]},
                       "application": r["AppDisplayName"]},
            "securityResult": [{"action": ["ALLOW" if r["ResultType"] == "0" else "BLOCK"],
                                "description": f"{r['AuthenticationRequirement']}; {r['DeviceDetail']}"}],
            "extensions": {"auth": {"type": "SSO"}}}, "Azure AD"))
    for r in t.get("DeviceLogonEvents", []):
        out.append(("USER_LOGIN", r["TimeGenerated"], {
            "principal": {"ip": [r["RemoteIP"]]},
            "target": {"hostname": r["DeviceName"], "user": {"userid": r["AccountName"]}},
            "securityResult": [{"action": ["ALLOW" if r["ActionType"] == "LogonSuccess" else "BLOCK"],
                                "summary": r["LogonType"]}]}, "Microsoft Defender for Endpoint"))
    for r in t.get("DeviceProcessEvents", []):
        out.append(("PROCESS_LAUNCH", r["TimeGenerated"], {
            "principal": {"hostname": r["DeviceName"], "user": {"userid": r["AccountName"]},
                          "process": {"file": {"fullPath": r["InitiatingProcessFileName"]}}},
            "target": {"process": {"commandLine": r["ProcessCommandLine"],
                                   "file": {"fullPath": r["FileName"], "sha256": r["SHA256"]}}}},
                    "Microsoft Defender for Endpoint"))
    for r in t.get("DeviceFileEvents", []):
        out.append(("FILE_MODIFICATION", r["TimeGenerated"], {
            "principal": {"hostname": r["DeviceName"], "user": {"userid": r["AccountName"]},
                          "process": {"file": {"fullPath": r["InitiatingProcessFileName"]}}},
            "target": {"file": {"fullPath": r["FileName"]}},
            "src": {"file": {"fullPath": r["PreviousFileName"]}}}, "Microsoft Defender for Endpoint"))
    for r in t.get("OfficeActivity", []):
        out.append(("EMAIL_UNCATEGORIZED", r["TimeGenerated"], {
            "principal": {"ip": [r["ClientIP"]], "user": {"emailAddresses": [r["UserId"]]}},
            "target": {"resource": {"name": r["Operation"]}},
            "additionalDetails": r["Parameters"]}, "Office 365"))
    for r in t.get("AuditLogs", []):
        out.append(("USER_UNCATEGORIZED", r["TimeGenerated"], {
            "principal": {"ip": [r["IPAddress"]], "user": {"emailAddresses": [r["InitiatedBy"]]}},
            "target": {"user": {"emailAddresses": [r["TargetResources"]]}, "resource": {"name": r["OperationName"]}},
            "additionalDetails": r["AdditionalDetails"]}, "Azure AD Directory Audit"))
    for r in t.get("CommonSecurityLog", []):
        out.append(("NETWORK_CONNECTION", r["TimeGenerated"], {
            "principal": {"ip": [r["SourceIP"]], "hostname": r["SourceHostName"]},
            "target": {"ip": [r["DestinationIP"]], "port": r["DestinationPort"]},
            "network": {"ipProtocol": r["Protocol"].upper()},
            "securityResult": [{"action": ["ALLOW" if r["DeviceAction"] == "allow" else "BLOCK"]}]}, "PAN-OS"))
    for r in t.get("DnsEvents", []):
        out.append(("NETWORK_DNS", r["TimeGenerated"], {
            "principal": {"ip": [r["ClientIP"]], "hostname": r["Computer"]},
            "network": {"applicationProtocol": "DNS", "dns": {
                "questions": [{"name": r["Name"]}], "answers": [{"data": r["IPAddresses"]}]}}}, "Windows DNS"))
    events = []
    for n, (kind, when, body, product) in enumerate(sorted(out, key=lambda x: x[1], reverse=True)):
        events.append({"name": f"event-{n}", "udm": {"metadata": {
            "eventTimestamp": when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "eventType": kind,
            "productName": product, "logType": product.upper().replace(" ", "_")}, **body}, "_when": when})
    return events


@router.get(INSTANCE + ":udmSearch")
async def udm_search(request: Request, project: str, region: str, customer: str,
                     authorization: str | None = Header(None)) -> JSONResponse:
    problem = _check(customer, authorization)
    if problem:
        return problem
    p = request.query_params
    try:
        start = datetime.fromisoformat(p["timeRange.startTime"].replace("Z", "+00:00"))
        end = datetime.fromisoformat(p["timeRange.endTime"].replace("Z", "+00:00"))
        limit = min(int(p.get("limit") or 1000), 10000)
        pred = udm.compile_query(p["query"])
    except (KeyError, ValueError) as exc:
        return _error(400, "INVALID_ARGUMENT", f"query, timeRange.startTime and timeRange.endTime are required ({exc})")
    except udm.UdmError as exc:
        return _error(400, "INVALID_ARGUMENT", f"Simulated UDM search subset: {exc}")
    tl = running()
    assert tl is not None
    hits = [e for e in _events(tl, customer, engine.now()) if start <= e["_when"] < end and pred(e["udm"])]
    return JSONResponse({"events": [{k: v for k, v in e.items() if k != "_when"} for e in hits[:limit]],
                         "moreDataAvailable": len(hits) > limit})
