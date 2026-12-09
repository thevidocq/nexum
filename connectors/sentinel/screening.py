"""Standard first queries (screening) for a Sentinel alarm's entities: what an analyst checks first, in KQL.

Each query is small and aggregated; the caller runs only those whose tables receive data in the workspace,
inside the organization's query limits, before the agent reasons on the results.
"""

from app.connectors.base import ScreeningQuery

MAX_PER_TYPE = 2
PACKS = {
    "account_activity": "Sign-ins and logons of the alarm's accounts (results, addresses, countries, applications)",
    "mailbox": "Mailbox operations of the alarm's accounts (rules, forwarding, deletions, access)",
    "host_activity": "Processes and logons on the alarm's hosts",
    "host_files": "File events on the alarm's hosts (created, renamed, deleted files)",
    "network_source": "Sign-ins and device logons from the alarm's IP addresses",
    "file_execution": "Devices that ran the alarm's file hashes",
}


def _s(value: str) -> str:
    """A KQL string literal."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _short_host(value: str) -> str:
    return value.split(".")[0]


def _user(value: str) -> str:
    return value.split("\\")[-1].split("@")[0]


def queries(entities: list[tuple[str, str]], packs: list[str] | None = None) -> list[ScreeningQuery]:
    """For the alarm's accounts, hosts, IP addresses and file hashes, from the chosen packs (None: all)."""
    seen: dict[str, list[str]] = {}
    for typ, value in entities:
        values = seen.setdefault(typ, [])
        if value and value not in values and len(values) < MAX_PER_TYPE:
            values.append(value)
    out: list[ScreeningQuery] = []
    for upn in seen.get("account", []):
        if "@" in upn:
            out.append(ScreeningQuery("account_activity", "account_signins", upn,
                                      f"Sign-ins of {upn} by result, address and country",
                                      f"SigninLogs\n| where UserPrincipalName =~ {_s(upn)}\n"
                                      "| summarize count() by ResultType, IPAddress, Location, AppDisplayName",
                                      ["SigninLogs"]))
            out.append(ScreeningQuery("mailbox", "account_mailbox", upn, f"Mailbox operations of {upn}",
                                      f"OfficeActivity\n| where UserId =~ {_s(upn)}\n"
                                      "| summarize count() by Operation, ClientIP", ["OfficeActivity"]))
        else:
            out.append(ScreeningQuery("account_activity", "account_logons", upn, f"Logons of {upn} by host and result",
                                      f"DeviceLogonEvents\n| where AccountName =~ {_s(_user(upn))}\n"
                                      "| summarize count() by DeviceName, ActionType, LogonType, RemoteIP",
                                      ["DeviceLogonEvents"]))
    for host in seen.get("host", []):
        short = _short_host(host)
        out.append(ScreeningQuery("host_activity", "host_processes", short, f"Processes started on {short}",
                                  f"DeviceProcessEvents\n| where DeviceName startswith {_s(short)}\n"
                                  "| summarize count() by AccountName, FileName, ProcessCommandLine",
                                  ["DeviceProcessEvents"]))
        out.append(ScreeningQuery("host_files", "host_files", short, f"File events on {short}",
                                  f"DeviceFileEvents\n| where DeviceName startswith {_s(short)}\n"
                                  "| summarize count() by ActionType, FileName, InitiatingProcessFileName",
                                  ["DeviceFileEvents"]))
        out.append(ScreeningQuery("host_activity", "host_logons", short, f"Logons on {short} by account and result",
                                  f"DeviceLogonEvents\n| where DeviceName startswith {_s(short)}\n"
                                  "| summarize count() by AccountName, ActionType, LogonType, RemoteIP",
                                  ["DeviceLogonEvents"]))
    for ip in seen.get("ip", []):
        out.append(ScreeningQuery("network_source", "ip_signins", ip, f"Sign-ins from {ip}",
                                  f"SigninLogs\n| where IPAddress == {_s(ip)}\n"
                                  "| summarize count() by UserPrincipalName, ResultType", ["SigninLogs"]))
        out.append(ScreeningQuery("network_source", "ip_logons", ip, f"Logons on devices from {ip}",
                                  f"DeviceLogonEvents\n| where RemoteIP == {_s(ip)}\n"
                                  "| summarize count() by DeviceName, ActionType", ["DeviceLogonEvents"]))
    for h in seen.get("file_hash", []):
        out.append(ScreeningQuery("file_execution", "file_devices", h[:16] + "…", f"Devices that ran the file {h[:16]}…",
                                  f"DeviceProcessEvents\n| where SHA256 == {_s(h)}\n"
                                  "| summarize count() by DeviceName, FileName", ["DeviceProcessEvents"]))
    return [q for q in out if packs is None or q.pack in packs]
