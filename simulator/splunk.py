"""Splunk Enterprise Security emulation: the REST API calls of the Splunk connector, under /splunk/api.

    GET  /splunk/api/services/authentication/current-context
    POST /splunk/api/services/search/jobs          exec_mode=oneshot, output_mode=json (count, offset,
                                                   earliest_time, latest_time): the notable macro, the review
                                                   history lookup, `tstats` and a subset of SPL (simulator.spl)
    POST /splunk/api/services/notable_update       ruleUIDs, comment, status
    GET  /splunk/api/services/data/indexes

The authentication token is the scenario source's key (the simulated connector's token): it selects the source,
as the workspace name does for Sentinel. The source's incidents are its notable events; its log tables are indexes.
"""

import hashlib
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qs

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from simulator import engine, logs, spl, writes
from simulator.state import running

router = APIRouter()
PREFIX = "/splunk/api/services"
# The simulated log tables as Splunk indexes.
INDEXES = {"azure_signin": "SigninLogs", "edr_process": "DeviceProcessEvents", "edr_file": "DeviceFileEvents",
           "edr_logon": "DeviceLogonEvents", "o365": "OfficeActivity", "alerts": "SecurityAlert",
           "network": "CommonSecurityLog", "dns": "DnsEvents", "azure_audit": "AuditLogs", "linux": "Syslog"}  # linux: exists, receives no data
NOTABLE_SEARCH = "search `notable` | eval nexum_updated=max(_time, coalesce(review_time, _time))"
URGENCY = {"High": "high", "Medium": "medium", "Low": "low", "Informational": "informational"}
STATUS = {"New": ("1", "New", "false"), "Active": ("2", "In Progress", "false"), "Closed": ("5", "Closed", "true")}


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"messages": [{"type": "ERROR", "text": message}]}, status_code=status)


def _source(authorization: str | None) -> str | JSONResponse:
    tl = running()
    if tl is None:
        return _error(404, "No scenario is running in the simulator")
    key = (authorization or "").removeprefix("Bearer ").strip()
    src = tl.scenario.sources.get(key)
    if src is None or src.type != "splunk":
        return _error(401, "call not properly authenticated")
    f = tl.active_fault(key, engine.now(), ("rate_limited", "server_error", "unavailable", "auth_failed"))
    if f is None:
        return key
    return {"rate_limited": _error(429, "Simulated: too many searches"), "server_error": _error(500, "Simulated error"),
            "unavailable": _error(503, "Simulated outage"),
            "auth_failed": _error(401, "Simulated: token expired")}[f.kind]


def _iso(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "+00:00"


def event_id(inc: engine.Incident) -> str:
    return f"{inc.name.upper()}@@notable@@{hashlib.md5(inc.name.encode()).hexdigest()}"  # noqa: S324 - an id


def _notable(inc: engine.Incident, state: dict[str, Any]) -> dict[str, Any]:
    t, v = inc.template, inc.values
    w = writes.of(inc.source, inc.name)
    status = "Closed" if w.get("closed") else state["status"]
    code, label, end = STATUS[status]
    reviewed = [state["modified"]] if state["modified"] > inc.created else []
    if w["modified"]:
        reviewed.append(datetime.fromisoformat(w["modified"]))
    review = max(reviewed) if reviewed else None
    row: dict[str, Any] = {
        "_time": _iso(inc.created), "event_id": event_id(inc), "display_id": str(inc.number),
        "rule_name": t.title.split(" – ")[0].split(" on ")[0], "rule_title": engine.render(t.title, v),
        "rule_description": engine.render(t.description, v), "search_name": f"Threat - {t.key} - Rule",
        "security_domain": "endpoint" if "host" in t.entities else "access",
        "urgency": URGENCY[state["severity"]], "status": code, "status_label": label, "status_end": end,
        "owner": "unassigned", "annotations.mitre_attack": list(t.techniques),
        "annotations.mitre_attack.mitre_tactic": list(t.tactics), "orig_time": _iso(inc.created),
    }
    if review:
        row["review_time"] = f"{review.timestamp():.3f}"
    for kind in t.entities:
        if kind == "account":
            row["user"] = v["upn"]
        elif kind == "ip":
            row["src"] = v["ip"]
        elif kind == "ip_internal":
            row["src_ip"] = v["ip_internal"]
        elif kind == "host":
            row["dest"] = v["host"]
        elif kind == "file_hash":
            row["file_hash"] = v["hash"]
        elif kind == "url":
            row["url"] = v["url"]
        elif kind == "process":
            row["process"] = v["process"]
        elif kind == "domain":
            row["query"] = v["domain_bad"]
    if inc.malformed:
        row.pop("urgency")  # a record the connector cannot normalise: it goes to quarantine
    row["nexum_updated"] = max(inc.created.timestamp(), review.timestamp() if review else 0)
    return row


def _review_rows(key: str, now: datetime) -> list[dict[str, Any]]:
    tl = running()
    assert tl is not None
    out = []
    for inc, _ in tl.incidents(key, now):
        w = writes.of(key, inc.name)
        for c in w["comments"].values():
            out.append({"rule_id": event_id(inc), "comment": c["message"], "user": c["author"], "time": c["created"]})
        if w.get("closed"):
            out.append({"rule_id": event_id(inc), "status": "5", "comment": w["closed"].get("comment") or "",
                        "user": "nexum", "time": w["modified"]})
    return out


def _form(raw: bytes) -> dict[str, list[str]]:
    return parse_qs(raw.decode(), keep_blank_values=True)


def _time(value: str | None) -> datetime | None:
    return datetime.fromtimestamp(float(value), UTC) if value else None


@router.get(PREFIX + "/authentication/current-context")
async def current_context(authorization: str | None = Header(None)) -> JSONResponse:
    key = _source(authorization)
    if isinstance(key, JSONResponse):
        return key
    return JSONResponse({"entry": [{"name": "nexum", "content": {"username": "nexum", "roles": ["ess_analyst"],
                                                                  "capabilities": ["edit_notable_events"]}}]})


@router.get(PREFIX + "/data/indexes")
async def data_indexes(authorization: str | None = Header(None)) -> JSONResponse:
    key = _source(authorization)
    if isinstance(key, JSONResponse):
        return key
    names = ["_internal", "notable", *INDEXES]
    return JSONResponse({"entry": [{"name": n, "content": {"datatype": "event"}} for n in names]})


def _indexes(key: str, now: datetime, earliest: datetime | None, latest: datetime | None) -> dict[str, list[dict]]:
    tl = running()
    assert tl is not None
    tables = logs.tables(tl, key, now)
    out: dict[str, list[dict]] = {}
    for name, table in INDEXES.items():
        rows = []
        for r in tables.get(table, []):
            t = r["TimeGenerated"]
            if (earliest and t < earliest) or (latest and t > latest):
                continue
            rows.append({"_time": _iso(t), **{k: _iso(x) if isinstance(x, datetime) else x for k, x in r.items()
                                               if k not in ("TimeGenerated", "Timestamp")}})
        out[name] = rows
    return out


@router.post(PREFIX + "/search/jobs")
async def search(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    key = _source(authorization)
    if isinstance(key, JSONResponse):
        return key
    form = {k: v[0] for k, v in _form(await request.body()).items()}
    if form.get("exec_mode") != "oneshot" or form.get("output_mode") != "json":
        return _error(400, "Simulated: only exec_mode=oneshot with output_mode=json")
    text = form.get("search") or ""
    now = engine.now()
    earliest, latest = _time(form.get("earliest_time")), _time(form.get("latest_time"))
    tl = running()
    assert tl is not None
    indexes = _indexes(key, now, earliest, latest)
    if text.startswith(NOTABLE_SEARCH):
        rows = [_notable(inc, st) for inc, st in tl.incidents(key, now)
                if (not earliest or inc.created >= earliest) and (not latest or inc.created <= latest)]
        indexes = {"__notable": rows}
        text = "search index=__notable" + text[len(NOTABLE_SEARCH):]
    try:
        columns, rows = spl.run(text, indexes, {"incident_review_lookup": _review_rows(key, now)}, now)
    except (spl.SplError, ValueError) as exc:
        return _error(400, f"Error in search: {exc}")
    offset, count = int(form.get("offset") or 0), int(form.get("count") or 100)
    page = rows[offset:offset + count] if count else rows[offset:]
    return JSONResponse({"preview": False, "init_offset": offset, "fields": [{"name": c} for c in columns],
                         "results": page})


@router.post(PREFIX + "/notable_update")
async def notable_update(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    """Comment and status of notables by ruleUIDs, kept in the simulator's writes as for Sentinel."""
    key = _source(authorization)
    if isinstance(key, JSONResponse):
        return key
    form = _form(await request.body())
    ids = form.get("ruleUIDs") or []
    comment = (form.get("comment") or [""])[0]
    status = (form.get("status") or [""])[0]
    if not ids or not (comment or status):
        return _error(400, "ruleUIDs and at least one of comment, status, urgency, newOwner are required")
    tl = running()
    assert tl is not None
    now = engine.now()
    by_id = {event_id(inc): inc for inc, _ in tl.incidents(key, now)}
    for rid in ids:
        inc = by_id.get(rid)
        if inc is None:
            continue
        if comment:
            cid = hashlib.sha256(f"{rid}:{comment}:{now.isoformat()}".encode()).hexdigest()[:16]
            writes.put_comment(key, inc.name, cid, comment, "nexum", now)
        if status == "5":
            writes.set_closed(key, inc.name, "Closed", None, now)
    failed = len([i for i in ids if i not in by_id])
    return JSONResponse({"success": failed == 0, "success_count": len(ids) - failed, "failure_count": failed,
                         "message": f"{len(ids) - failed} event(s) updated, {failed} not found"})
