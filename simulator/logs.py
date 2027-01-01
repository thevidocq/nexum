"""Log tables of a simulated Sentinel workspace, consistent with the incidents it raises.

For every incident of the last `WINDOW_DAYS`, the rows its detection would have come from (the suspicious
sign-in, the process, the file renames, …) plus background activity of the same user and host, so that an
investigation finds both the anomaly and what is normal. Deterministic: the same scenario and time give the
same rows.

Tables: SigninLogs, DeviceProcessEvents, DeviceFileEvents, DeviceLogonEvents, OfficeActivity, SecurityAlert,
CommonSecurityLog and DnsEvents (`network_logs.py`), AuditLogs (`identity_logs.py`), and Usage (one row per table and day with data). `SCHEMAS` is the workspace schema the metadata API answers: it also
lists a table that exists but receives no data (Syslog), as in a real workspace. `tables()`
returns every table of `SCHEMAS`, the ones without data empty, so a query on them answers no rows.
"""

from datetime import datetime, timedelta
from typing import Any

from simulator import engine, identity_logs, network_logs, truth
from simulator.templates import APPS

WINDOW_DAYS = 14
Row = dict[str, Any]
TABLES = ("SigninLogs", "DeviceProcessEvents", "DeviceFileEvents", "DeviceLogonEvents", "OfficeActivity",
          "SecurityAlert", *network_logs.SCHEMAS, *identity_logs.SCHEMAS)
_DEVICE = [("TimeGenerated", "datetime"), ("Timestamp", "datetime"), ("DeviceName", "string"), ("AccountName", "string"),
           ("ActionType", "string")]
SCHEMAS: dict[str, list[tuple[str, str]]] = {
    "SigninLogs": [("TimeGenerated", "datetime"), ("UserPrincipalName", "string"), ("IPAddress", "string"),
                   ("Location", "string"), ("City", "string"), ("AppDisplayName", "string"), ("ResultType", "string"),
                   ("AuthenticationRequirement", "string"), ("DeviceDetail", "string")],
    "DeviceProcessEvents": [*_DEVICE, ("FileName", "string"), ("ProcessCommandLine", "string"),
                            ("InitiatingProcessFileName", "string"), ("SHA256", "string")],
    "DeviceFileEvents": [*_DEVICE, ("FileName", "string"), ("PreviousFileName", "string"),
                         ("InitiatingProcessFileName", "string")],
    "DeviceLogonEvents": [*_DEVICE, ("LogonType", "string"), ("RemoteIP", "string")],
    "OfficeActivity": [("TimeGenerated", "datetime"), ("UserId", "string"), ("Operation", "string"),
                       ("ClientIP", "string"), ("Parameters", "string"), ("OfficeWorkload", "string")],
    "SecurityAlert": [("TimeGenerated", "datetime"), ("AlertName", "string"), ("AlertSeverity", "string"),
                      ("ProductName", "string"), ("Tactics", "string"), ("SystemAlertId", "string")],
    "Usage": [("TimeGenerated", "datetime"), ("DataType", "string"), ("Quantity", "real"), ("IsBillable", "bool")],
    "Syslog": [("TimeGenerated", "datetime"), ("Computer", "string"), ("Facility", "string"),
               ("SeverityLevel", "string"), ("SyslogMessage", "string")],
    **network_logs.SCHEMAS,
    **identity_logs.SCHEMAS,
}


def _signin(t: datetime, upn: str, ip: str, country: str, city: str, app: str, result: str = "0",
            mfa: str = "multiFactorAuthentication") -> Row:
    return {"TimeGenerated": t, "UserPrincipalName": upn, "IPAddress": ip, "Location": country,
            "City": city, "AppDisplayName": app, "ResultType": result, "AuthenticationRequirement": mfa,
            "DeviceDetail": identity_logs.known_device(upn.split("@")[0])}


def _device(t: datetime, host: str, **cols: Any) -> Row:
    return {"TimeGenerated": t, "Timestamp": t, "DeviceName": host, **cols}


def tables(tl: engine.Timeline, source_key: str, now: datetime) -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = {name: [] for name in TABLES}
    since = now - timedelta(days=WINDOW_DAYS)
    usual = tl.background(source_key, since, now)
    for table, rows in (usual or {}).items():
        out[table] += rows
    for inc, _state in tl.incidents(source_key, now):
        if inc.created < since:
            continue
        v, key, t0 = inc.values, inc.template.key, inc.created - timedelta(minutes=12)
        what = truth.of(tl.scenario.seed, inc)
        rng = engine._rng(tl.scenario.seed, "logs", inc.name)  # noqa: SLF001 - same reproducible generator
        out["SecurityAlert"].append({"TimeGenerated": inc.created, "AlertName": engine.render(inc.template.title, v),
                                     "AlertSeverity": inc.severity, "ProductName": ", ".join(inc.template.products),
                                     "Tactics": ", ".join(inc.template.tactics), "SystemAlertId": inc.name})
        # Normal background: sign-ins of the user from the office, logons on the usual host.
        for d in range(1, 8) if usual is None and not v["user"].startswith("svc_") else ():  # not as a service account
            t = inc.created - timedelta(days=d, minutes=rng.randrange(0, 600))
            out["SigninLogs"].append(_signin(t, v["upn"], v["ip_internal"], "IT", "Pescara", rng.choice(APPS)))
            out["DeviceLogonEvents"].append(_device(t + timedelta(minutes=3), v["host"], AccountName=v["user"],
                                                    LogonType="Interactive", ActionType="LogonSuccess",
                                                    RemoteIP=v["ip_internal"]))
        if inc.rows:
            for table, rows in inc.rows(t0, v).items():
                out[table] += rows
            continue
        if key in identity_logs.KEYS:
            out["SigninLogs"].append(identity_logs.signin(t0, v, str(what), v["app"], "singleFactorAuthentication"))
            for table, rows in identity_logs.around(t0, v, str(what)).items():
                out[table] += rows
        if key == "mass_download":
            out["SigninLogs"].append(_signin(t0, v["upn"], v["ip"], v["country"], v["city"], v["app"],
                                             mfa="singleFactorAuthentication"))
        if key == "brute_force":
            n = int(v["count"])  # as many as the alarm says, over its 10 minutes
            for i in range(n):
                out["DeviceLogonEvents"].append(_device(t0 + timedelta(seconds=600 * i / n), v["host"],
                                                        AccountName="administrator", LogonType="Network",
                                                        ActionType="LogonFailed", RemoteIP=v["ip"]))
        if key in ("encoded_powershell", "unsigned_binary", "ransomware_behavior", "admin_account_created",
                   "audit_policy_change"):
            cmd = {"encoded_powershell": "powershell.exe -nop -w hidden -EncodedCommand SQBFAFgA",
                   "admin_account_created": "net localgroup administrators svc_backup2 /add",
                   "audit_policy_change": "auditpol /set /category:* /success:disable",
                   "ransomware_behavior": "vssadmin delete shadows /all /quiet"}.get(key, v["process"])
            out["DeviceProcessEvents"].append(_device(
                t0, v["host"], AccountName=v["user"], FileName=cmd.split()[0], ProcessCommandLine=cmd,
                InitiatingProcessFileName=v["process"] if key == "ransomware_behavior" else "explorer.exe",
                SHA256=v["hash"]))
        if key == "ransomware_behavior":
            n = int(v["count"])
            for i in range(n):
                out["DeviceFileEvents"].append(_device(
                    t0 + timedelta(seconds=400 * i / n), v["host"], ActionType="FileRenamed",
                    FileName=f"doc_{i:04d}.docx.lockbit", PreviousFileName=f"doc_{i:04d}.docx",
                    InitiatingProcessFileName=v["process"], AccountName=v["user"]))
        if key == "mailbox_forwarding":
            out["OfficeActivity"].append({"TimeGenerated": t0, "UserId": v["upn"], "Operation": "New-InboxRule",
                                          "ClientIP": v["ip"], "Parameters": f"ForwardTo=archive@{v['domain_bad']}",
                                          "OfficeWorkload": "Exchange"})
        if network := network_logs.ROWS.get(key):
            for table, rows in network(t0, v, rng, what).items():
                out[table] += rows
    for name in out:
        out[name] = [r for r in out[name] if since <= r["TimeGenerated"] <= now]
        out[name].sort(key=lambda r: r["TimeGenerated"], reverse=True)
    usage: dict[tuple[str, datetime], int] = {}
    for name, rows in out.items():
        for r in rows:
            day = r["TimeGenerated"].replace(hour=0, minute=0, second=0, microsecond=0)
            usage[(name, day)] = usage.get((name, day), 0) + 1
    out["Usage"] = [{"TimeGenerated": day, "DataType": name, "Quantity": n / 1000, "IsBillable": True}
                    for (name, day), n in sorted(usage.items(), key=lambda x: x[0][1], reverse=True)]
    for name in SCHEMAS:
        out.setdefault(name, [])  # tables that exist but receive no data
    return out
