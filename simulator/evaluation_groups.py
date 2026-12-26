"""The cases of the evaluation: alarms that share an account or a host and end up in one case, of which it is known what
each one is and which belong to the same attack. They measure what the single alarms (simulator/evaluation.py) do not: the
one verdict of a case, what it keeps together and what it leaves out."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from simulator import network_logs, truth
from simulator.evaluation_cases import Case, Row, logon, macro_dropper, process, with_details
from simulator.identity_logs import UNKNOWN_DEVICE
from simulator.templates import BY_KEY

MINUTE = timedelta(minutes=1)
DOMAIN, OFFICE_IP = "cantieriortona.it", "93.62.18.9"
AUDIT_OFF, AUDIT_ON = ("auditpol.exe /set /category:* /success:disable", "auditpol.exe /set /category:* /success:enable")
SHARED_ADDRESS = "10.70.3.31"  # the workstation from which one person uses three accounts
MALICIOUS, AUTHORIZED = truth.MALICIOUS, truth.AUTHORIZED


@dataclass(frozen=True)
class Group:
    key: str
    why: str                               # what in the logs decides
    alarms: tuple[tuple[Case, int], ...]   # each with its minutes after the first; the first leads the case
    apart: tuple[str, ...] = ()            # alarms of another attack, less serious: the verdict leaves them out


def _none(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The traces are those of another alarm of the case."""
    return {}


def _from_the_mail(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """A program sent from the stolen mailbox to its owner, which then talks to the address of the stolen sign-in."""
    path = f"C:\\Users\\{v['user']}\\AppData\\Local\\Temp\\{v['process']}"
    return {
        "DeviceProcessEvents": [process(t0, v, path, "outlook.exe"),
                                process(t0 + 2 * MINUTE, v, f"schtasks.exe /create /sc onlogon /tn Sync /tr {path}", v["process"])],
        "CommonSecurityLog": [{
            "TimeGenerated": t0 + (3 + i) * MINUTE, "DeviceVendor": "Palo Alto Networks", "DeviceProduct": "PAN-OS",
            "SourceIP": v["ip_internal"], "SourceHostName": v["host"], "DestinationIP": v["ip"], "DestinationPort": 443,
            "Protocol": "tcp", "DeviceAction": "allow"} for i in range(25)]}


def _stolen_download(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    n = int(v["count"])
    return {
        "SigninLogs": [{"TimeGenerated": t0 - MINUTE, "UserPrincipalName": v["upn"], "IPAddress": v["ip"], "Location": v["country"],
                        "City": v["city"], "AppDisplayName": v["app"], "ResultType": "0",
                        "AuthenticationRequirement": "singleFactorAuthentication", "DeviceDetail": UNKNOWN_DEVICE}],
        "OfficeActivity": [{"TimeGenerated": t0 + timedelta(seconds=600 * i / n), "UserId": v["upn"], "Operation": "FileDownloaded",
                            "ClientIP": v["ip"], "Parameters": f"UserAgent=python-requests; File=/sites/gare/2026/offerta_{i:04d}.pdf",
                            "OfficeWorkload": "SharePoint"} for i in range(n)]}


def _scan_and_move(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The program the macro left looks for other servers, then a remote service starts on one."""
    target = {**v, "host": "COR-FS03", "ip": v["ip_internal"]}
    return {
        "CommonSecurityLog": network_logs.scan(t0, v, int(v["count"]), (445, 5985)),
        "DeviceProcessEvents": [
            process(t0 - timedelta(seconds=20), v,
                    f"C:\\Users\\{v['user']}\\AppData\\Local\\Temp\\{v['process']} -p 445,3389,5985 --quiet", "cmd.exe"),
            process(t0 + 9 * MINUTE, target, "PSEXESVC.exe", "services.exe", user="SYSTEM")],
        "DeviceLogonEvents": [logon(t0 + 8 * MINUTE, target, v["user"], ok=True)]}


def _old_password(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The backup server with a password changed the evening before; then its job is updated and works again."""
    n = int(v["count"])
    admin = f"it.admin@{DOMAIN}"

    def change(t: datetime, operation: str, details: str) -> Row:
        return {"TimeGenerated": t, "OperationName": operation, "Category": "UserManagement", "Result": "success",
                "InitiatedBy": admin, "TargetResources": v["upn"], "IPAddress": "10.70.2.15", "AdditionalDetails": details}
    return {
        "DeviceLogonEvents": [*(logon(t0 - timedelta(days=d), v, v["user"], ok=True) for d in range(1, 7)),
                              *(logon(t0 + timedelta(seconds=600 * i / n), v, v["user"], ok=False) for i in range(n)),
                              logon(t0 + 31 * MINUTE, v, v["user"], ok=True)],
        "AuditLogs": [change(t0 - timedelta(hours=9), "Reset user password", "Reason=Scheduled rotation of service accounts"),
                      change(t0 + 28 * MINUTE, "Update backup job credentials", f"Job=Nightly backup of {v['host']}")]}


def _installed_everywhere(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """The device management puts the company's own program, not signed, on eighteen computers in an hour."""
    computers = [(f"COR-WS-0{50 + i}", f"utente{i:02d}") for i in range(17)]
    return {"DeviceProcessEvents": [
        process(t0 + (i - 8) * 3 * MINUTE, v, f"C:\\Users\\{user}\\AppData\\Local\\Temp\\{v['process']} /S",
                "IntuneManagementExtension.exe", user=user, host=host)
        for i, (host, user) in enumerate([*computers[:8], (v["host"], v["user"]), *computers[8:]])]}


def _patch_night(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """One scheduled job on three servers: audit off, an encoded inventory, the vendor's updater, audit on; the same the
    week before."""
    rows = []
    for week in (0, 7):
        for i, host in enumerate((v["host"], "COR-SRV06", "COR-SRV09")):
            t = t0 - timedelta(days=week) + i * timedelta(seconds=45)
            rows += [process(t - timedelta(seconds=5), v, "cmd.exe /c C:\\Ops\\Patch\\monthly.cmd", "svchost.exe (Schedule)", host=host),
                     process(t, v, AUDIT_OFF, "cmd.exe", host=host),
                     process(t + 6 * MINUTE, v, "powershell.exe -NonInteractive -EncodedCommand RwBlAHQALQBIAG8AdABGAGkAeAA=",
                             "cmd.exe", host=host),
                     process(t + 14 * MINUTE, v, "C:\\Users\\svc_patch\\AppData\\Local\\Temp\\erp_updater.exe /quiet", "cmd.exe",
                             host=host),
                     process(t + 25 * MINUTE, v, AUDIT_ON, "cmd.exe", host=host)]
    return {"DeviceProcessEvents": rows}


def _failed_guesses(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    """Guesses from the internet on common names, stopped by the firewall: none succeeds, before or after."""
    n, names = int(v["count"]), ("administrator", "admin", "test", "backup", "sql")
    return {
        "DeviceLogonEvents": [logon(t0 + timedelta(seconds=600 * i / n), v, names[i % len(names)], ok=False) for i in range(n)],
        "CommonSecurityLog": [{
            "TimeGenerated": t0 + (11 + i) * MINUTE, "DeviceVendor": "Palo Alto Networks", "DeviceProduct": "PAN-OS",
            "SourceIP": v["ip"], "SourceHostName": "", "DestinationIP": v["ip_internal"], "DestinationPort": 3389,
            "Protocol": "tcp", "DeviceAction": "deny"} for i in range(12)]}


def _by_hand(*commands: str, address: str = SHARED_ADDRESS):
    """What someone does by hand on a server, in a remote desktop session (from the shared workstation)."""
    def rows(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
        session = {**v, "ip": address}
        return {
            "DeviceLogonEvents": [logon(t0 - 4 * MINUTE, session, v["user"], ok=True, kind="RemoteInteractive")],
            "DeviceProcessEvents": [process(t0 + i * 2 * MINUTE, v, c.format(**v), "explorer.exe") for i, c in enumerate(commands)]}
    return rows


def _scan_by_hand(t0: datetime, v: dict[str, str]) -> dict[str, list[Row]]:
    by_hand = _by_hand("C:\\Users\\{user}\\AppData\\Local\\Temp\\{process} -sS -T4 --top-ports {count}")(t0, v)
    return {**by_hand, "CommonSecurityLog": network_logs.scan(t0 + MINUTE, v, int(v["count"]), (445, 3389))}


def _case(key: str, template: str, severity: str, user: str, host: str, expected: str, rows=None, **values: str) -> Case:  # noqa: ANN001
    return Case(key, BY_KEY[template], severity, user, host, expected, "", values, rows)


STOLEN = {"ip": "185.191.44.27", "country": "RO", "city": "Bucharest"}
TAKEN = {"ip": "185.225.73.118", "country": "NL", "city": "Amsterdam"}
CAMPAIGN = {"process": "svchost32.exe", "hash": "5b" * 32}
GROUPS: tuple[Group, ...] = (
    Group("one-attack", "One stolen account: the sign-in without MFA from an unknown device, the forwarding rule, the program that "
          "talks to the address of the sign-in, the download from it",
          ((_case("ga-travel", "impossible_travel", "High", "f.marchi", "COR-WS-014", MALICIOUS, app="Office 365 Exchange Online",
                  **STOLEN), 0),
           (_case("ga-rule", "mailbox_forwarding", "Medium", "f.marchi", "COR-WS-014", MALICIOUS, _none, **STOLEN), 14),
           (_case("ga-binary", "unsigned_binary", "Medium", "f.marchi", "COR-WS-014", MALICIOUS, _from_the_mail,
                  process="sync_client.exe", **STOLEN), 95),
           (_case("ga-download", "mass_download", "Medium", "f.marchi", "COR-WS-014", MALICIOUS, _stolen_download, count="260",
                  app="SharePoint Online", **STOLEN), 140))),
    Group("attack-and-routine", "On one server: a macro whose program scans and moves to another server, and two routines, a backup "
          "with an old password and a program installed on eighteen computers",
          ((_case("gb-macro", "encoded_powershell", "High", "d.ricci", "COR-RDS02", MALICIOUS, macro_dropper, ip="91.208.6.40",
                  process="invoice_viewer.exe", url="https://files-share.xyz/661200/payload"), 0),
           (_case("gb-scan", "port_scan", "Low", "d.ricci", "COR-RDS02", MALICIOUS, _scan_and_move, count="18",
                  process="invoice_viewer.exe"), 70),
           (Case("gb-backup", with_details("brute_force", TargetAccount="svc_backup"), "Medium", "svc_backup", "COR-RDS02", AUTHORIZED,
                 "", {"ip": "10.70.4.21", "count": "84"}, _old_password), 160),
           (_case("gb-installer", "unsigned_binary", "Medium", "n.salvi", "COR-RDS02", AUTHORIZED, _installed_everywhere,
                  process="cor_presenze_setup.exe"), 230))),
    Group("maintenance", "One scheduled job on three servers: audit off, inventory, updater, audit on again; the same the week before",
          ((_case("gc-audit", "audit_policy_change", "Low", "svc_patch", "COR-SRV05", AUTHORIZED, _patch_night), 0),
           (Case("gc-powershell", with_details("encoded_powershell", ParentProcess="cmd.exe", CommandLine="powershell.exe "
                 "-NonInteractive -EncodedCommand RwBlAHQALQBIAG8AdABGAGkAeAA="), "Medium", "svc_patch", "COR-SRV05", AUTHORIZED, "",
                 {"url": f"https://wsus.{DOMAIN}/inventory.ps1", "process": "powershell.exe"}, _none), 6),
           (_case("gc-updater", "unsigned_binary", "Medium", "svc_patch", "COR-SRV05", AUTHORIZED, _none,
                  process="erp_updater.exe"), 14))),
    Group("one-hand-three-accounts", "Three accounts from the same workstation within hours: the audit switched off by hand on two "
          "servers and never put back, the same unknown program on both",
          ((_case("gd-audit", "audit_policy_change", "Low", "p.testa", "COR-DC01", MALICIOUS, _by_hand(AUDIT_OFF)), 0),
           (_case("gd-binary", "unsigned_binary", "Medium", "r.ferro", "COR-DC01", MALICIOUS,
                  _by_hand("C:\\Users\\{user}\\AppData\\Local\\Temp\\{process}"), **CAMPAIGN), 75),
           (_case("gd-audit-again", "audit_policy_change", "Low", "r.ferro", "COR-FS01", MALICIOUS, _by_hand(AUDIT_OFF)), 150),
           (_case("gd-scan", "port_scan", "Low", "m.vitale", "COR-FS01", MALICIOUS, _scan_by_hand, count="120", **CAMPAIGN), 210))),
    Group("routine-then-attack", "The first alarm is the user's VPN, on a registered device with MFA; the second a real attack on the "
          "same account's computer, which the first one's verdict must not close",
          ((_case("ge-vpn", "impossible_travel", "High", "g.donati", "COR-LAP-033", AUTHORIZED, ip="45.141.9.60", country="DE",
                  city="Frankfurt", app="Microsoft Teams"), 0),
           (_case("ge-macro", "encoded_powershell", "High", "g.donati", "COR-WS-041", MALICIOUS, macro_dropper, ip="91.208.6.77",
                  process="invoice_viewer.exe", url="https://files-share.xyz/118732/payload"), 200))),
    Group("failed-then-stolen", "The first alarm is a brute force from the internet that never succeeds; then, from another address, a "
          "stolen account signs in without MFA and switches the audit off on the same server. The verdict is about the stolen "
          "account, the most serious; the brute force is another attack, with an end of its own",
          ((_case("gf-guesses", "brute_force", "Medium", "administrator", "COR-WEB02", MALICIOUS, _failed_guesses,
                  ip="80.94.95.61", count="220"), 0),
           (_case("gf-audit", "audit_policy_change", "Medium", "p.bassi", "COR-WEB02", MALICIOUS,
                  _by_hand("whoami.exe /all", AUDIT_OFF, address=TAKEN["ip"])), 55),
           (_case("gf-travel", "impossible_travel", "High", "p.bassi", "COR-WS-027", MALICIOUS, app="Office 365 Exchange Online",
                  **TAKEN), 70)),
          apart=("gf-guesses",)),
)
START_HOURS = (22, 18, 13, 9, 20, 6)  # before now, for each group: each ends more than an hour ago
