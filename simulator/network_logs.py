"""The network and name-resolution rows behind the alarms that are about the network (a port scan, a beacon): as many as
the alarm says, with what tells an authorized activity from a hostile one, so that an investigation can decide."""

import ipaddress
from datetime import datetime, timedelta
from random import Random
from typing import Any

from simulator import truth

Row = dict[str, Any]
CONNECTIONS, NAMES = "CommonSecurityLog", "DnsEvents"
SCHEMAS: dict[str, list[tuple[str, str]]] = {
    CONNECTIONS: [("TimeGenerated", "datetime"), ("DeviceVendor", "string"), ("DeviceProduct", "string"),
                  ("SourceIP", "string"), ("SourceHostName", "string"), ("DestinationIP", "string"),
                  ("DestinationPort", "long"), ("Protocol", "string"), ("DeviceAction", "string")],
    NAMES: [("TimeGenerated", "datetime"), ("Computer", "string"), ("ClientIP", "string"), ("Name", "string"),
            ("QueryType", "string"), ("IPAddresses", "string")],
}
SCANNED_HOSTS = 40          # as the alarm says
SCAN = timedelta(minutes=5)
SERVICES = (22, 80, 135, 139, 443, 445, 1433, 3306, 3389, 5985)  # the first ports of every scan
BEACON = timedelta(seconds=60)
USUAL_NAMES = ("login.microsoftonline.com", "outlook.office365.com", "windowsupdate.microsoft.com", "ocsp.digicert.com")


def _process(t: datetime, v: dict[str, str], account: str, name: str, command: str, parent: str) -> Row:
    return {"TimeGenerated": t, "Timestamp": t, "DeviceName": v["host"], "AccountName": account, "ActionType": "ProcessCreated",
            "FileName": name, "ProcessCommandLine": command, "InitiatingProcessFileName": parent, "SHA256": v["hash"]}


def _scan(t0: datetime, v: dict[str, str], ports: int, open_ports: tuple[int, ...]) -> list[Row]:
    """One connection for each port the alarm counts, spread over its hosts and its five minutes."""
    own = ipaddress.ip_address(v["ip_internal"])
    net = ipaddress.ip_network(f"{own}/24", strict=False)
    hosts = [str(h) for h in net.hosts() if h != own][:SCANNED_HOSTS]
    numbers = [*SERVICES, *(p for p in range(1, 2000) if p not in SERVICES)][:ports]
    return [{"TimeGenerated": t0 + SCAN * n / ports, "DeviceVendor": "Palo Alto Networks", "DeviceProduct": "PAN-OS",
             "SourceIP": str(own), "SourceHostName": v["host"], "DestinationIP": hosts[n % len(hosts)],
             "DestinationPort": port, "Protocol": "tcp", "DeviceAction": "allow" if port in open_ports else "reset-both"}
            for n, port in enumerate(numbers)]


def port_scan(t0: datetime, v: dict[str, str], rng: Random, what: str | None) -> dict[str, list[Row]]:
    """Authorized, it is the scheduled vulnerability assessment: its service, its account, the same time on the days
    before. Hostile, it is run once, by the user's account, from a program in a temporary folder."""
    ports = int(v["count"])
    if what == truth.AUTHORIZED:
        days = [t0 - timedelta(days=d) for d in range(3)]
        return {CONNECTIONS: [r for t in days for r in _scan(t, v, ports, SERVICES)],
                "DeviceProcessEvents": [_process(t - timedelta(seconds=20), v, "svc_vulnscan", "nessusd.exe",
                                                 "nessusd.exe --scheduled-scan internal-weekday", "services.exe") for t in days]}
    command = f"C:\\Users\\{v['user']}\\AppData\\Local\\Temp\\{v['process']} -sS -T4 --top-ports {ports}"
    return {CONNECTIONS: _scan(t0, v, ports, (445, 3389)),
            "DeviceProcessEvents": [_process(t0 - timedelta(seconds=20), v, v["user"], v["process"], command, "cmd.exe")]}


def dns_beaconing(t0: datetime, v: dict[str, str], rng: Random, what: str | None) -> dict[str, list[Row]]:
    """One query a minute, as many as the alarm says, up to it; the process that started it; the host's usual names."""
    n = int(v["count"])
    start = t0 - BEACON * (n - 1)

    def query(t: datetime, name: str, answer: str) -> Row:
        return {"TimeGenerated": t, "Computer": v["host"], "ClientIP": v["ip_internal"], "Name": name, "QueryType": "A",
                "IPAddresses": answer}
    return {NAMES: [*(query(start + BEACON * i + timedelta(milliseconds=rng.randrange(0, 900)), v["domain_bad"], v["ip"])
                      for i in range(n)),
                    *(query(start + timedelta(minutes=rng.randrange(0, n)), rng.choice(USUAL_NAMES), "13.107.6.156")
                      for _ in range(20))],
            "DeviceProcessEvents": [_process(start - timedelta(seconds=30), v, v["user"], v["process"], v["process"],
                                             "explorer.exe")]}


ROWS = {"port_scan": port_scan, "dns_beaconing": dns_beaconing}
