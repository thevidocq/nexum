"""What an activity is made of: its alarms and their traces. And the rows of the logs they are written with."""

from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from random import Random
from typing import Any

from simulator.enterprise.directory import Company, Machine, Person, public_address
from simulator.identity_logs import UNKNOWN_DEVICE
from simulator.templates import Template

Row = dict[str, Any]
S, M, H = timedelta(seconds=1), timedelta(minutes=1), timedelta(hours=1)
MFA, PASSWORD = "multiFactorAuthentication", "singleFactorAuthentication"


@dataclass(frozen=True)
class Alarm:
    at: datetime
    template: Template
    severity: str
    values: dict[str, str]
    rows: dict[str, list[Row]]  # its traces; what came before the first alarm is with it


@dataclass
class Activity:
    """`expected`: truth.MALICIOUS, truth.AUTHORIZED, or none when it is not to be judged. `why`: what in the logs decides."""

    kind: str
    expected: str | None
    why: str
    alarms: list[Alarm] = field(default_factory=list)


class Writer:
    """Writes an activity: `log` adds rows, `alarm` raises one on what was written since the last."""

    def __init__(self, company: Company, rng: Random, kind: str, expected: str | None, why: str):
        self.company, self.rng = company, rng
        self.activity = Activity(kind, expected, why)
        self._rows: dict[str, list[Row]] = defaultdict(list)

    def log(self, table: str, *rows: Row) -> None:
        self._rows[table] += rows

    def alarm(
        self,
        at: datetime,
        template: Template,
        severity: str,
        person: Person | None = None,
        *,
        user: str | None = None,
        machine: Machine | None = None,
        details: dict[str, str] | None = None,
        **values: str,
    ) -> None:
        """Raised on `at`, a few minutes after the last thing it is about."""
        user = user or (person.user if person else "")
        machine = machine or (person.computer if person else self.company.servers["files"])
        base = {
            "user": user,
            "upn": self.company.upn(user),
            "host": machine.name,
            "ip_internal": machine.ip,
            "ip": self.company.office_ip,
            "country": "IT",
            "city": self.company.city,
            "app": "Microsoft 365",
            "domain": self.company.domain,
            "domain_bad": "",
            "url": "",
            "process": "",
            "hash": "",
            "count": "0",
        }
        if details:
            template = replace(template, details={**template.details, **details})
        rows, self._rows = self._rows, defaultdict(list)
        created = at + timedelta(seconds=self.rng.randrange(150, 600))
        self.activity.alarms.append(Alarm(created, template, severity, base | values, dict(rows)))

    def address(self) -> str:
        return public_address(self.rng)

    def hash(self) -> str:
        return f"{self.rng.getrandbits(256):064x}"

    def hostile_domain(self, *words: str) -> str:
        """A name of its own for every attack."""
        tail = "".join(self.rng.choice("bcdfghjkmnpqrstvwxz23456789") for _ in range(4))
        return f"{self.rng.choice(words)}-{tail}.{self.rng.choice(('top', 'xyz', 'site', 'online', 'click'))}"


def signin(
    t: datetime, upn: str, ip: str, place: tuple[str, str], app: str, device: str, *, result: str = "0", mfa: str = MFA
) -> Row:
    return {
        "TimeGenerated": t,
        "UserPrincipalName": upn,
        "IPAddress": ip,
        "Location": place[0],
        "City": place[1],
        "AppDisplayName": app,
        "ResultType": result,
        "AuthenticationRequirement": mfa,
        "DeviceDetail": device,
    }


def _device(t: datetime, machine: Machine, user: str, **cols: Any) -> Row:
    return {"TimeGenerated": t, "Timestamp": t, "DeviceName": machine.name, "AccountName": user, **cols}


def process(t: datetime, machine: Machine, user: str, command: str, parent: str, sha256: str = "") -> Row:
    return _device(
        t,
        machine,
        user,
        ActionType="ProcessCreated",
        FileName=command.split()[0].split("\\")[-1],
        ProcessCommandLine=command,
        InitiatingProcessFileName=parent,
        SHA256=sha256,
    )


def file(t: datetime, machine: Machine, user: str, action: str, name: str, by: str, before: str = "") -> Row:
    return _device(t, machine, user, ActionType=action, FileName=name, PreviousFileName=before, InitiatingProcessFileName=by)


def logon(t: datetime, machine: Machine, user: str, source_ip: str, *, ok: bool = True, kind: str = "Network") -> Row:
    return _device(t, machine, user, LogonType=kind, ActionType="LogonSuccess" if ok else "LogonFailed", RemoteIP=source_ip)


def office(t: datetime, upn: str, operation: str, ip: str, parameters: str, workload: str = "Exchange") -> Row:
    return {
        "TimeGenerated": t,
        "UserId": upn,
        "Operation": operation,
        "ClientIP": ip,
        "Parameters": parameters,
        "OfficeWorkload": workload,
    }


def directory_change(t: datetime, operation: str, by: str, target: str, ip: str, details: str) -> Row:
    return {
        "TimeGenerated": t,
        "OperationName": operation,
        "Category": "UserManagement",
        "Result": "success",
        "InitiatedBy": by,
        "TargetResources": target,
        "IPAddress": ip,
        "AdditionalDetails": details,
    }


def connection(t: datetime, source: Machine, destination: str, port: int, action: str = "allow") -> Row:
    return {
        "TimeGenerated": t,
        "DeviceVendor": "Palo Alto Networks",
        "DeviceProduct": "PAN-OS",
        "SourceIP": source.ip,
        "SourceHostName": source.name,
        "DestinationIP": destination,
        "DestinationPort": port,
        "Protocol": "tcp",
        "DeviceAction": action,
    }


def lookup(t: datetime, machine: Machine, name: str, answer: str) -> Row:
    return {
        "TimeGenerated": t,
        "Computer": machine.name,
        "ClientIP": machine.ip,
        "Name": name,
        "QueryType": "A",
        "IPAddresses": answer,
    }


def next_time(t: datetime, hour: int, minute: int = 0) -> datetime:
    """The first moment from `t` on at that time of the day."""
    at = t.replace(hour=hour, minute=minute, second=0, microsecond=0)
    return at if at >= t else at + timedelta(days=1)


def registered(person: Person) -> str:
    return f"{person.computer.name} (registered, compliant), Edge on Windows 11"


def temp(user: str, program: str) -> str:
    return f"C:\\Users\\{user}\\AppData\\Local\\Temp\\{program}"


__all__ = [
    "MFA",
    "PASSWORD",
    "UNKNOWN_DEVICE",
    "Activity",
    "Alarm",
    "H",
    "M",
    "Row",
    "S",
    "Writer",
    "connection",
    "directory_change",
    "file",
    "logon",
    "lookup",
    "next_time",
    "office",
    "process",
    "registered",
    "signin",
    "temp",
]
