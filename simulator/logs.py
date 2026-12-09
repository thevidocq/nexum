"""Log tables of a simulated Sentinel workspace, consistent with the incidents it raises.

For every incident of the last `WINDOW_DAYS`, the rows its detection would have come from (the suspicious
sign-in, the process, the file renames, …) plus background activity of the same user and host, so that an
investigation finds both the anomaly and what is normal. Deterministic: the same scenario and time give the
same rows.

Tables: SigninLogs, DeviceProcessEvents, DeviceFileEvents, DeviceLogonEvents, OfficeActivity, SecurityAlert.
"""

from datetime import datetime, timedelta
from typing import Any

from simulator import engine
from simulator.templates import APPS

WINDOW_DAYS = 14
Row = dict[str, Any]
TABLES = ("SigninLogs", "DeviceProcessEvents", "DeviceFileEvents", "DeviceLogonEvents", "OfficeActivity",
          "SecurityAlert")


def _signin(t: datetime, upn: str, ip: str, country: str, city: str, app: str, result: str = "0",
            mfa: str = "multiFactorAuthentication") -> Row:
    return {"TimeGenerated": t, "UserPrincipalName": upn, "IPAddress": ip, "Location": country,
            "City": city, "AppDisplayName": app, "ResultType": result, "AuthenticationRequirement": mfa}


def _device(t: datetime, host: str, **cols: Any) -> Row:
    return {"TimeGenerated": t, "Timestamp": t, "DeviceName": host, **cols}


def tables(tl: engine.Timeline, source_key: str, now: datetime) -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = {name: [] for name in TABLES}
    since = now - timedelta(days=WINDOW_DAYS)
    for inc, _state in tl.incidents(source_key, now):
        if inc.created < since:
            continue
        v, key, t0 = inc.values, inc.template.key, inc.created - timedelta(minutes=12)
        rng = engine._rng(tl.scenario.seed, "logs", inc.name)  # noqa: SLF001 - same reproducible generator
        out["SecurityAlert"].append({"TimeGenerated": inc.created, "AlertName": engine.render(inc.template.title, v),
                                     "AlertSeverity": inc.severity, "ProductName": ", ".join(inc.template.products),
                                     "Tactics": ", ".join(inc.template.tactics), "SystemAlertId": inc.name})
        # Normal background: sign-ins of the user from the office, logons on the usual host.
        for d in range(1, 8):
            t = inc.created - timedelta(days=d, minutes=rng.randrange(0, 600))
            out["SigninLogs"].append(_signin(t, v["upn"], v["ip_internal"], "IT", "Pescara", rng.choice(APPS)))
            out["DeviceLogonEvents"].append(_device(t + timedelta(minutes=3), v["host"], AccountName=v["user"],
                                                    LogonType="Interactive", ActionType="LogonSuccess",
                                                    RemoteIP=v["ip_internal"]))
        if key in ("impossible_travel", "anonymous_ip", "mass_download"):
            out["SigninLogs"].append(_signin(t0, v["upn"], v["ip"], v["country"], v["city"], v["app"],
                                             mfa="singleFactorAuthentication"))
        if key == "brute_force":
            for i in range(min(int(v["count"]), 60)):
                out["DeviceLogonEvents"].append(_device(t0 + timedelta(seconds=10 * i), v["host"],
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
            for i in range(min(int(v["count"]), 200)):
                out["DeviceFileEvents"].append(_device(
                    t0 + timedelta(seconds=2 * i), v["host"], ActionType="FileRenamed",
                    FileName=f"doc_{i:04d}.docx.lockbit", PreviousFileName=f"doc_{i:04d}.docx",
                    InitiatingProcessFileName=v["process"], AccountName=v["user"]))
        if key == "mailbox_forwarding":
            out["OfficeActivity"].append({"TimeGenerated": t0, "UserId": v["upn"], "Operation": "New-InboxRule",
                                          "ClientIP": v["ip"], "Parameters": f"ForwardTo=archive@{v['domain_bad']}",
                                          "OfficeWorkload": "Exchange"})
    for name in out:
        out[name] = [r for r in out[name] if since <= r["TimeGenerated"] <= now]
        out[name].sort(key=lambda r: r["TimeGenerated"], reverse=True)
    return out
