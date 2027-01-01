"""The simulated log tables as UDM events (API JSON form), one function for each table. Each keeps everything its row says,
so that an investigation finds in Google SecOps what it would find in the other sources."""

from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

from simulator.logs import Row

Event = tuple[str, str, dict[str, Any]]  # event type, product, the rest of the event
DEFENDER = "Microsoft Defender for Endpoint"
LOGON = {"Interactive": "INTERACTIVE", "RemoteInteractive": "REMOTE_INTERACTIVE", "Network": "NETWORK", "Service": "SERVICE",
         "Batch": "BATCH", "Unlock": "UNLOCK"}
FILES = {"FileCreated": "FILE_CREATION", "FileDeleted": "FILE_DELETION", "FileRenamed": "FILE_MOVE"}
NAMES = ("ActionType", "Operation", "OperationName")  # of the event in its product
SEVERITY = {"High": "HIGH", "Medium": "MEDIUM", "Low": "LOW", "Informational": "INFORMATIONAL"}


def _action(allowed: bool) -> list[str]:
    return ["ALLOW" if allowed else "BLOCK"]


def _address(ip: str) -> dict[str, Any]:
    return {"ip": [ip]} if ip else {}


def signin(r: Row) -> Event:
    multi = r["AuthenticationRequirement"] == "multiFactorAuthentication"
    return "USER_LOGIN", "Azure AD", {
        "principal": {**_address(r["IPAddress"]), "location": {"countryOrRegion": r["Location"], "city": r["City"]}},
        "target": {"user": {"emailAddresses": [r["UserPrincipalName"]], "userid": r["UserPrincipalName"]},
                   "application": r["AppDisplayName"]},
        "securityResult": [{"action": _action(r["ResultType"] == "0"), "summary": f"ResultType {r['ResultType']}",
                            "description": f"{r['AuthenticationRequirement']}; {r['DeviceDetail']}"}],
        "extensions": {"auth": {"type": "SSO", "mechanism": ["USERNAME_PASSWORD", *(["OTP"] if multi else [])]}}}


def logon(r: Row) -> Event:
    return "USER_LOGIN", DEFENDER, {
        "principal": _address(r["RemoteIP"]),
        "target": {"hostname": r["DeviceName"], "user": {"userid": r["AccountName"]}},
        "securityResult": [{"action": _action(r["ActionType"] == "LogonSuccess"), "summary": r["LogonType"]}],
        "extensions": {"auth": {"type": "MACHINE", "mechanism": [LOGON.get(r["LogonType"], "MECHANISM_OTHER")]}}}


def _on_device(r: Row) -> dict[str, Any]:
    return {"hostname": r["DeviceName"], "user": {"userid": r["AccountName"]},
            "process": {"file": {"fullPath": r["InitiatingProcessFileName"]}}}


def process(r: Row) -> Event:
    return "PROCESS_LAUNCH", DEFENDER, {
        "principal": _on_device(r),
        "target": {"process": {"commandLine": r["ProcessCommandLine"],
                               "file": {"fullPath": r["FileName"], **({"sha256": r["SHA256"]} if r.get("SHA256") else {})}}}}


def file(r: Row) -> Event:
    before = r.get("PreviousFileName")
    return FILES.get(r["ActionType"], "FILE_MODIFICATION"), DEFENDER, {
        "principal": _on_device(r), "target": {"file": {"fullPath": r["FileName"]}},
        **({"src": {"file": {"fullPath": before}}} if before else {})}


def office(r: Row) -> Event:
    mail = r["OfficeWorkload"] == "Exchange"
    return "EMAIL_UNCATEGORIZED" if mail else "USER_RESOURCE_ACCESS", "Office 365", {
        "principal": {**_address(r["ClientIP"]), "user": {"emailAddresses": [r["UserId"]], "userid": r["UserId"]}},
        "target": {"application": r["OfficeWorkload"], "resource": {"name": r["Operation"]}},
        "securityResult": [{"summary": r["Operation"], "description": r["Parameters"]}]}


def directory(r: Row) -> Event:
    return "USER_UNCATEGORIZED", "Azure AD Directory Audit", {
        "principal": {**_address(r["IPAddress"]), "user": {"emailAddresses": [r["InitiatedBy"]], "userid": r["InitiatedBy"]}},
        "target": {"user": {"emailAddresses": [r["TargetResources"]], "userid": r["TargetResources"]},
                   "resource": {"name": r["OperationName"]}},
        "securityResult": [{"action": _action(r["Result"] == "success"), "summary": r["OperationName"],
                            "description": r["AdditionalDetails"]}]}


def connection(r: Row) -> Event:
    return "NETWORK_CONNECTION", "PAN-OS", {
        "principal": {**_address(r["SourceIP"]), **({"hostname": r["SourceHostName"]} if r["SourceHostName"] else {})},
        "target": {**_address(r["DestinationIP"]), "port": r["DestinationPort"]},
        "network": {"ipProtocol": r["Protocol"].upper()},
        "securityResult": [{"action": _action(r["DeviceAction"] == "allow"), "summary": r["DeviceAction"]}]}


def lookup(r: Row) -> Event:
    return "NETWORK_DNS", "Windows DNS", {
        "principal": {**_address(r["ClientIP"]), "hostname": r["Computer"]},
        "network": {"applicationProtocol": "DNS", "dns": {
            "questions": [{"name": r["Name"], "type": 1}], "answers": [{"name": r["Name"], "data": r["IPAddresses"]}]}}}


def alert(r: Row) -> Event:
    return "GENERIC_EVENT", r["ProductName"], {
        "securityResult": [{"ruleName": r["AlertName"], "summary": r["AlertName"], "description": r["Tactics"],
                            "severity": SEVERITY.get(r["AlertSeverity"], "UNKNOWN_SEVERITY"), "alertState": "ALERTING"}]}


TABLES: dict[str, Callable[[Row], Event]] = {
    "SigninLogs": signin, "DeviceLogonEvents": logon, "DeviceProcessEvents": process, "DeviceFileEvents": file,
    "OfficeActivity": office, "AuditLogs": directory, "CommonSecurityLog": connection, "DnsEvents": lookup,
    "SecurityAlert": alert}


def of(tables: dict[str, list[Row]], start: datetime, end: datetime) -> list[dict[str, Any]]:
    """The events of a period, the newest first."""
    found = [(r["TimeGenerated"], convert, r) for name, convert in TABLES.items() for r in tables.get(name, [])
             if start <= r["TimeGenerated"] < end]
    out = []
    for n, (when, convert, row) in enumerate(sorted(found, key=lambda x: x[0], reverse=True)):
        kind, product, body = convert(row)
        out.append({"name": f"event-{n}", "udm": {"metadata": {
            "eventTimestamp": when.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ"), "eventType": kind,
            "productName": product, "productEventType": next((row[c] for c in NAMES if row.get(c)), ""),
            "logType": product.upper().replace(" ", "_")}, **body}})
    return out
