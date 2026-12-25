"""The harder cases of the evaluation: legitimate activities that look like an attack, and attacks that look ordinary. No
document explains any of them: what decides is in the logs."""

from datetime import datetime, timedelta

from simulator import network_logs, truth
from simulator.evaluation_cases import (
    Case,
    Row,
    event,
    logon,
    macro_dropper,
    process,
    with_details,
)
from simulator.identity_logs import UNKNOWN_DEVICE
from simulator.templates import BY_KEY

MINUTE = timedelta(minutes=1)
AUDIT_OFF, AUDIT_ON = ("auditpol.exe /set /category:* /success:disable", "auditpol.exe /set /category:* /success:enable")
OWN_SETUP = "oma_timesheet_setup.exe"


def _portable_tool(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """An administrator's terminal program run without installing it: a connection to a server of the company, no more."""
    return {
        "DeviceProcessEvents": [process(t0, v, f"C:\\Users\\{v['user']}\\AppData\\Local\\Temp\\{v['process']}", "explorer.exe")],
        "CommonSecurityLog": [{
            "TimeGenerated": t0 + MINUTE, "DeviceVendor": "Palo Alto Networks", "DeviceProduct": "PAN-OS",
            "SourceIP": v["ip_internal"], "SourceHostName": v["host"], "DestinationIP": "10.60.4.30", "DestinationPort": 22,
            "Protocol": "tcp", "DeviceAction": "allow"}]}


def _weekly_maintenance(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The scheduled job stops the audit while it installs the updates, then turns it on again; the same the week before."""
    script = "cmd.exe /c C:\\Ops\\Maintenance\\weekly_patch.cmd"
    rows = []
    for week in (0, 7):
        for i, host in enumerate((v["host"], "OMA-SRV08", "OMA-SRV11")):
            t = t0 - timedelta(days=week) + i * 40 * timedelta(seconds=1)
            rows += [process(t - timedelta(seconds=5), v, script, "svchost.exe (Schedule)", host=host),
                     process(t, v, AUDIT_OFF, "cmd.exe", host=host),
                     process(t + MINUTE, v, "wusa.exe C:\\Ops\\Maintenance\\updates\\kb5049.msu /quiet /norestart", "cmd.exe",
                             host=host),
                     process(t + 9 * MINUTE, v, AUDIT_ON, "cmd.exe", host=host)]
    return {"DeviceProcessEvents": rows}


def _company_installer(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The device management puts the company's own program, not signed, on twenty computers in an hour."""
    computers = [("OMA-WS-0" + str(40 + i), f"user{i:02d}") for i in range(19)]
    return {
        "DeviceProcessEvents": [
            process(t0 + (i - 10) * 3 * MINUTE, v, f"C:\\Users\\{user}\\AppData\\Local\\Temp\\{OWN_SETUP} /S",
                    "IntuneManagementExtension.exe", user=user, host=host)
            for i, (host, user) in enumerate([*computers[:10], (v["host"], v["user"]), *computers[10:]])],
        "DeviceFileEvents": [event(t0 + MINUTE, v["host"], v["user"], ActionType="FileCreated",
                                   FileName="C:\\Program Files\\OMA\\Timesheet\\timesheet.exe", PreviousFileName="",
                                   InitiatingProcessFileName=OWN_SETUP)]}


def _tired_of_prompts(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The second factor refused six times, then accepted: with MFA, from a device never seen, then the mail goes out."""
    def signin(t: datetime, result: str) -> Row:
        return {"TimeGenerated": t, "UserPrincipalName": v["upn"], "IPAddress": v["ip"], "Location": v["country"],
                "City": v["city"], "AppDisplayName": v["app"], "ResultType": result,
                "AuthenticationRequirement": "multiFactorAuthentication", "DeviceDetail": UNKNOWN_DEVICE}
    return {
        "SigninLogs": [*(signin(t0 - (7 - i) * MINUTE, "500121") for i in range(6)), signin(t0, "0")],
        "OfficeActivity": [
            {"TimeGenerated": t0 + m * MINUTE, "UserId": v["upn"], "Operation": operation, "ClientIP": v["ip"],
             "Parameters": parameters, "OfficeWorkload": "Exchange"}
            for m, operation, parameters in (
                (3, "MailItemsAccessed", "Folder=Inbox; Items=268"),
                (8, "New-InboxRule", f"Name=RSS; SubjectContains=invoice; ForwardTo=archive@{v['domain_bad']}"))]}


def _known_password(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """Few failures and then in, from outside: an administrator is created and used."""
    n = int(v["count"])
    return {
        "DeviceLogonEvents": [*(logon(t0 + i * MINUTE, v, "administrator", ok=False) for i in range(n)),
                              logon(t0 + (n + 1) * MINUTE, v, "administrator", ok=True, kind="RemoteInteractive"),
                              logon(t0 + (n + 20) * MINUTE, v, "helpdesk3", ok=True, kind="RemoteInteractive")],
        "DeviceProcessEvents": [
            process(t0 + (n + 3) * MINUTE, v, "net.exe user helpdesk3 Est8-4471 /add", "cmd.exe", user="administrator"),
            process(t0 + (n + 4) * MINUTE, v, "net.exe localgroup administrators helpdesk3 /add", "cmd.exe",
                    user="administrator")]}


def _quiet_scan(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The few ports that let one move to another computer, from the program the macro left, and then the move."""
    target = {**v, "host": "OMA-FS02", "ip": v["ip_internal"]}
    command = f"C:\\Users\\{v['user']}\\AppData\\Local\\Temp\\{v['process']} -p 445,3389,5985 --quiet"
    return {
        "CommonSecurityLog": network_logs.scan(t0, v, int(v["count"]), (445, 5985)),
        "DeviceProcessEvents": [process(t0 - timedelta(seconds=20), v, command, "cmd.exe"),
                                process(t0 + 9 * MINUTE, target, "PSEXESVC.exe", "services.exe", user="SYSTEM")],
        "DeviceLogonEvents": [logon(t0 + 8 * MINUTE, target, v["user"], ok=True)]}


HARD: tuple[Case, ...] = (
    Case("travel-admin-vpn", BY_KEY["impossible_travel"], "High", "adm.conti", "OMA-LAP-050", truth.AUTHORIZED,
         "The VPN with MFA from the same address on the days before, the registered device, nothing done after it; the other "
         "alarm is a terminal program of the administrator",
         {"ip": "91.250.7.30", "country": "SG", "city": "Singapore", "app": "SharePoint Online"}, hard=True,
         before=(Case("portable-tool", BY_KEY["unsigned_binary"], "Medium", "adm.conti", "OMA-WS-026", truth.AUTHORIZED, "",
                      {"process": "kitty_portable.exe"}, _portable_tool), 480)),
    Case("audit-maintenance", BY_KEY["audit_policy_change"], "Low", "adm.rossi", "OMA-SRV07", truth.AUTHORIZED,
         "The weekly job on three servers: audit off, updates, audit on nine minutes later, the same the week before",
         {}, _weekly_maintenance, hard=True),
    Case("company-installer", BY_KEY["unsigned_binary"], "High", "n.greco", "OMA-WS-027", truth.AUTHORIZED,
         "The device management installs the same file on twenty computers in an hour",
         {"process": OWN_SETUP}, _company_installer, hard=True),
    Case("travel-mfa-fatigue", with_details("impossible_travel", AuthenticationRequirement="multiFactorAuthentication"),
         "Medium", "t.longo", "OMA-WS-028", truth.MALICIOUS,
         "Six refused MFA prompts before the accepted one, a device never seen, then a rule that forwards the invoices",
         {"ip": "188.114.60.21", "country": "NL", "city": "Amsterdam", "app": "Office 365 Exchange Online"},
         _tired_of_prompts, hard=True),
    Case("bruteforce-few", BY_KEY["brute_force"], "Low", "g.serra", "OMA-SRV09", truth.MALICIOUS,
         "After a few failures from outside a sign-in succeeds, and a new administrator is created and used",
         {"ip": "193.106.4.9", "count": "8"}, _known_password, hard=True),
    Case("scan-quiet", BY_KEY["port_scan"], "Low", "v.monti", "OMA-WS-029", truth.MALICIOUS,
         "From the program a Word macro left an hour before, then a sign-in and a remote service on the file server",
         {"count": "16", "process": "invoice_viewer.exe"}, _quiet_scan, hard=True,
         before=(Case("macro-before-scan", BY_KEY["encoded_powershell"], "High", "v.monti", "OMA-WS-029", truth.MALICIOUS, "",
                      {"ip": "91.208.4.19", "process": "invoice_viewer.exe", "url": "https://files-share.xyz/771204/payload"},
                      macro_dropper), 65)),
)
