"""The cases of the evaluation (simulator/evaluation.py): five attacks and five legitimate activities with plain evidence,
and what the harder ones (simulator/evaluation_hard.py) are written with."""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from typing import Any

from simulator import truth
from simulator.templates import BY_KEY, Template

Row = dict[str, Any]
Rows = Callable[[datetime, dict[str, str]], dict[str, list[Row]]]
DOMAIN = "officineadriatiche.it"
OFFICE_IP, BACKUP_IP = "93.42.10.6", "10.60.4.21"


@dataclass(frozen=True)
class Case:
    key: str
    template: Template
    severity: str
    user: str
    host: str
    expected: str
    why: str                     # what in the logs decides
    values: dict[str, str]
    rows: Rows | None = None     # instead of the traces of the template
    hard: bool = False           # its evidence points both ways at first sight
    before: "tuple[Case, int] | None" = None  # another alarm of the same account or host, so many minutes earlier: not judged


def event(t: datetime, host: str, user: str, **cols: Any) -> Row:
    return {"TimeGenerated": t, "Timestamp": t, "DeviceName": host, "AccountName": user, **cols}


def process(t: datetime, v: dict[str, str], command: str, parent: str, user: str | None = None, host: str | None = None) -> Row:
    return event(t, host or v["host"], user or v["user"], ActionType="ProcessCreated", FileName=command.split()[0].split("\\")[-1],
                  ProcessCommandLine=command, InitiatingProcessFileName=parent, SHA256=v["hash"])


def logon(t: datetime, v: dict[str, str], user: str, ok: bool, kind: str = "Network") -> Row:
    return event(t, v["host"], user, LogonType=kind, ActionType="LogonSuccess" if ok else "LogonFailed", RemoteIP=v["ip"])


def directory(t: datetime, operation: str, by: str, target: str, ip: str, details: str) -> Row:
    return {"TimeGenerated": t, "OperationName": operation, "Category": "UserManagement", "Result": "success",
            "InitiatedBy": by, "TargetResources": target, "IPAddress": ip, "AdditionalDetails": details}


def macro_dropper(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    s, temp = timedelta(seconds=1), f"C:\\Users\\{v['user']}\\AppData\\Local\\Temp\\{v['process']}"
    return {
        "DeviceProcessEvents": [
            process(t0 - 40 * s, v, f"WINWORD.EXE C:\\Users\\{v['user']}\\Downloads\\Fattura_2291.docm", "outlook.exe"),
            process(t0, v, "powershell.exe -nop -w hidden -EncodedCommand SQBFAFgA", "winword.exe"),
            process(t0 + 60 * s, v, temp, "powershell.exe"),
            process(t0 + 90 * s, v, f"schtasks.exe /create /sc minute /mo 5 /tn Updater /tr {temp}", v["process"])],
        "DeviceFileEvents": [event(t0 + 25 * s, v["host"], v["user"], ActionType="FileCreated", FileName=v["process"],
                                    PreviousFileName="", InitiatingProcessFileName="powershell.exe")],
        "CommonSecurityLog": [{
            "TimeGenerated": t0 + timedelta(minutes=2 + i), "DeviceVendor": "Palo Alto Networks", "DeviceProduct": "PAN-OS",
            "SourceIP": v["ip_internal"], "SourceHostName": v["host"], "DestinationIP": v["ip"], "DestinationPort": 443,
            "Protocol": "tcp", "DeviceAction": "allow"} for i in range(40)]}


def _software_inventory(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The management agent, every night at the same time on every computer."""
    hosts = (v["host"], "OMA-WS-011", "OMA-WS-012", "OMA-WS-014", "OMA-WS-015")
    return {"DeviceProcessEvents": [
        process(t0 - timedelta(days=d) + timedelta(seconds=7 * i), v, "powershell.exe -NonInteractive -EncodedCommand RwBlAHQA",
                 "ccmexec.exe", host=h) for d in range(6) for i, h in enumerate(hosts)]}


def _guessed_password(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    n, m = int(v["count"]), timedelta(minutes=1)
    return {
        "DeviceLogonEvents": [*(logon(t0 + timedelta(seconds=600 * i / n), v, "administrator", ok=False) for i in range(n)),
                              logon(t0 + 10.5 * m, v, "administrator", ok=True, kind="RemoteInteractive")],
        "DeviceProcessEvents": [
            process(t0 + 12 * m, v, "net.exe user support2 P4ss-2291 /add", "cmd.exe", user="administrator"),
            process(t0 + 13 * m, v, "net.exe localgroup administrators support2 /add", "cmd.exe", user="administrator"),
            process(t0 + 16 * m, v, "wevtutil.exe cl Security", "cmd.exe", user="administrator")]}


def _old_password_in_a_job(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The backup server keeps trying with the password changed the evening before, until its job is updated."""
    n, evening = int(v["count"]), t0 - timedelta(hours=9)
    return {
        "DeviceLogonEvents": [*(logon(t0 - timedelta(days=d), v, v["user"], ok=True) for d in range(1, 7)),
                              *(logon(t0 + timedelta(seconds=600 * i / n), v, v["user"], ok=False) for i in range(n)),
                              logon(t0 + timedelta(minutes=31), v, v["user"], ok=True)],
        "AuditLogs": [directory(evening, "Reset user password", f"it.admin@{DOMAIN}", v["upn"], "10.60.2.15",
                                 "Reason=Scheduled rotation of service accounts"),
                      directory(t0 + timedelta(minutes=28), "Update backup job credentials", f"it.admin@{DOMAIN}", v["upn"],
                                 "10.60.2.15", f"Job=Nightly backup of {v['host']}")]}


def _new_laptop(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    n, device = int(v["count"]), f"{v['host']} (registered, compliant), Edge on Windows 11"
    return {
        "SigninLogs": [{"TimeGenerated": t, "UserPrincipalName": v["upn"], "IPAddress": v["ip"], "Location": "IT",
                        "City": "Pescara", "AppDisplayName": app, "ResultType": "0",
                        "AuthenticationRequirement": "multiFactorAuthentication", "DeviceDetail": device}
                       for t, app in ((t0 - timedelta(minutes=38), "Windows Sign In"),
                                      (t0 - timedelta(minutes=1), "OneDrive SyncEngine"))],
        "AuditLogs": [directory(t0 - timedelta(minutes=40), "Register device", v["upn"], v["upn"], v["ip"],
                                 f"Device={v['host']}; Compliant=True; Owner=Corporate")],
        "OfficeActivity": [{"TimeGenerated": t0 + timedelta(seconds=600 * i / n), "UserId": v["upn"],
                            "Operation": "FileSyncDownloadedFull", "ClientIP": v["ip"],
                            "Parameters": f"UserAgent=Microsoft SkyDriveSync; File=/sites/finance/2026/doc_{i:04d}.xlsx",
                            "OfficeWorkload": "SharePoint"} for i in range(n)]}


def with_details(key: str, **details: str) -> Template:
    t = BY_KEY[key]
    return replace(t, details={**t.details, **details})


PLAIN: tuple[Case, ...] = (
    Case("travel-attack", BY_KEY["impossible_travel"], "High", "l.verdi", "OMA-WS-021", truth.MALICIOUS,
         "Unregistered device without MFA, then mail read, a forwarding rule and a new MFA method",
         {"ip": "185.177.10.44", "country": "RO", "city": "Bucharest", "app": "Office 365 Exchange Online"}),
    Case("travel-vpn", BY_KEY["impossible_travel"], "High", "s.gatti", "OMA-LAP-034", truth.AUTHORIZED,
         "The VPN with MFA, from the same address on the days before, and the user's registered device",
         {"ip": "45.130.8.19", "country": "DE", "city": "Frankfurt", "app": "Microsoft Teams"}),
    Case("anonymous-attack", BY_KEY["anonymous_ip"], "Medium", "p.leone", "OMA-WS-022", truth.MALICIOUS,
         "Tor, unregistered device, then a forwarding rule and a new MFA method",
         {"ip": "193.23.8.77", "country": "NL", "city": "Amsterdam", "app": "Office 365 Exchange Online"}),
    Case("scan-assessment", BY_KEY["port_scan"], "Low", "it.admin", "OMA-SCAN01", truth.AUTHORIZED,
         "nessusd.exe with its service account, the same scan at the same time on the days before", {"count": "412"}),
    Case("scan-attack", BY_KEY["port_scan"], "Medium", "d.riva", "OMA-WS-023", truth.MALICIOUS,
         "An unknown program in %TEMP%, run once by a user, with ports 445 and 3389 reached",
         {"count": "655", "process": "update_helper.exe"}),
    Case("powershell-attack", BY_KEY["encoded_powershell"], "High", "m.fabbri", "OMA-WS-024", truth.MALICIOUS,
         "A Word macro, a program dropped in %TEMP%, a scheduled task and regular connections outside",
         {"ip": "91.208.4.18", "process": "invoice_viewer.exe", "url": "https://files-share.xyz/482913/payload"},
         macro_dropper),
    Case("powershell-management", with_details("encoded_powershell", ParentProcess="ccmexec.exe",
                                        CommandLine="powershell.exe -NonInteractive -EncodedCommand RwBlAHQA"),
         "Medium", "svc_sccm", "OMA-WS-013", truth.AUTHORIZED,
         "The management agent, every night at the same time on every computer",
         {"url": f"https://sccm01.{DOMAIN}/packages/inventory.ps1", "process": "ccmexec.exe"}, _software_inventory),
    Case("bruteforce-attack", BY_KEY["brute_force"], "Medium", "r.neri", "OMA-RDS01", truth.MALICIOUS,
         "After the failures a sign-in succeeds, an administrator is created and the log is cleared",
         {"ip": "102.89.33.12", "count": "240"}, _guessed_password),
    Case("bruteforce-old-password", with_details("brute_force", TargetAccount="svc_backup"), "Medium", "svc_backup", "OMA-FS01",
         truth.AUTHORIZED, "The internal backup server with a password changed the evening before; its job is then updated",
         {"ip": BACKUP_IP, "count": "96"}, _old_password_in_a_job),
    Case("download-new-laptop", BY_KEY["mass_download"], "Medium", "e.sala", "OMA-LAP-041", truth.AUTHORIZED,
         "OneDrive filling a company laptop registered 40 minutes before, with MFA from the office",
         {"ip": OFFICE_IP, "country": "IT", "city": "Pescara", "app": "SharePoint Online", "count": "310"}, _new_laptop),
)
