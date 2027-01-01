"""What happens every day whatever the alarms: the work of everybody, and the scheduled jobs of the servers. It is what an
investigation compares an anomaly with. Written day by day, always the same for a day."""

from collections import defaultdict
from datetime import UTC, date, datetime

from simulator import engine
from simulator.enterprise.activity import (
    PASSWORD,
    M,
    Row,
    S,
    connection,
    directory_change,
    file,
    logon,
    lookup,
    office,
    process,
    registered,
    signin,
)
from simulator.enterprise.directory import Company, Machine
from simulator.network_logs import SERVICES, USUAL_NAMES

APPS = ("Microsoft Teams", "Office 365 Exchange Online", "SharePoint Online", "Microsoft 365")
PROGRAMS = ("OUTLOOK.EXE", "EXCEL.EXE", "ms-teams.exe", "msedge.exe", "WINWORD.EXE", "AcroRd32.exe")
SITES = ("generale", "fornitori", "contabilita", "progetti", "personale")
AGENT, AGENT_DOMAIN, AGENT_ADDRESS = "healthagent.exe", "collector.endpoint-health.io", "34.91.77.12"
SCAN_PORTS = 220
AUDIT_OFF, AUDIT_ON = ("auditpol.exe /set /category:* /success:disable", "auditpol.exe /set /category:* /success:enable")


def _at(day: date, hour: int, minute: int = 0) -> datetime:
    return datetime(day.year, day.month, day.day, hour, minute, tzinfo=UTC)


def scan_time(day: date) -> datetime:
    return _at(day, 3, 5)


def inventory_time(day: date) -> datetime:
    return _at(day, 2, 10)


def maintenance_time(day: date) -> datetime | None:
    """Every third night."""
    return _at(day, 0, 40) if day.toordinal() % 3 == 0 else None


def maintained(company: Company) -> tuple[Machine, ...]:
    return tuple(company.servers[r] for r in ("files", "critical", "management"))


def inventoried(company: Company) -> tuple[Machine, ...]:
    return tuple(p.computer for p in company.people[3:33:3])


def _people(company: Company, day: date, seed: int, out: dict[str, list[Row]]) -> None:
    rng = engine._rng(seed, company.code, day.isoformat(), "work")  # noqa: SLF001
    for p in company.people:
        if rng.random() > (0.12 if day.weekday() >= 5 else 0.9):
            continue
        home = rng.random() < 0.25
        start, pc, upn = _at(day, rng.choice((6, 7, 7, 8)), rng.randrange(0, 60)), p.computer, company.upn(p.user)
        ip, device = p.home_ip if home else company.office_ip, registered(p)
        out["DeviceLogonEvents"].append(logon(start, pc, p.user, pc.ip, kind="Interactive"))
        if rng.random() < 0.1:
            out["SigninLogs"].append(
                signin(start + 20 * S, upn, ip, ("IT", company.city), "Windows Sign In", device, result="50126", mfa=PASSWORD)
            )
        for app in ("Windows Sign In", *rng.sample(APPS, 2)):
            out["SigninLogs"].append(signin(start + rng.randrange(1, 400) * M, upn, ip, ("IT", company.city), app, device))
        for program in rng.sample(PROGRAMS, 3):
            out["DeviceProcessEvents"].append(process(start + rng.randrange(1, 480) * M, pc, p.user, program, "explorer.exe"))
        for _ in range(2):
            t, site = start + rng.randrange(5, 480) * M, rng.choice(SITES)
            out["OfficeActivity"].append(
                office(
                    t,
                    upn,
                    rng.choice(("FileAccessed", "FileModified", "FileDownloaded")),
                    ip,
                    f"UserAgent=Edge; File=/sites/{site}/doc_{rng.randrange(1, 900)}.xlsx",
                    "SharePoint",
                )
            )
            out["DeviceFileEvents"].append(
                file(t + M, pc, p.user, "FileModified", f"nota_{rng.randrange(1, 90)}.docx", "WINWORD.EXE")
            )
        for name in rng.sample(USUAL_NAMES, 2):
            t = start + rng.randrange(0, 480) * M
            out["DnsEvents"].append(lookup(t, pc, name, "13.107.6.156"))
            out["CommonSecurityLog"].append(connection(t + S, pc, "13.107.6.156", 443))
        if not home:
            out["DeviceLogonEvents"].append(logon(start + 12 * M, company.servers["files"], p.user, pc.ip))


def _jobs(company: Company, day: date, out: dict[str, list[Row]]) -> None:
    scanner, net = company.servers["scanner"], ".".join(company.servers["scanner"].ip.split(".")[:2])
    t = scan_time(day)
    out["DeviceProcessEvents"].append(
        process(t - 20 * S, scanner, "svc_vulnscan", "nessusd.exe --scheduled-scan internal-nightly", "services.exe")
    )
    ports = [*SERVICES, *(p for p in range(1, 400) if p not in SERVICES)][:SCAN_PORTS]
    out["CommonSecurityLog"] += [
        connection(t + i * S, scanner, f"{net}.4.{10 + i % 40}", p, "allow" if p in SERVICES else "reset-both")
        for i, p in enumerate(ports)
    ]
    for i, computer in enumerate(inventoried(company)):
        out["DeviceProcessEvents"].append(
            process(
                inventory_time(day) + i * 7 * S,
                computer,
                "svc_sccm",
                "powershell.exe -NonInteractive -EncodedCommand RwBlAHQALQBDAGkAbQ",
                "ccmexec.exe",
            )
        )
    night = maintenance_time(day)
    for i, server in enumerate(maintained(company) if night else ()):
        at = night + i * 50 * S
        script = "cmd.exe /c C:\\Ops\\Maintenance\\patch_window.cmd"
        out["DeviceProcessEvents"] += [
            process(at - 5 * S, server, "svc_patch", script, "svchost.exe (Schedule)"),
            process(at, server, "svc_patch", AUDIT_OFF, "cmd.exe"),
            process(
                at + M, server, "svc_patch", "wusa.exe C:\\Ops\\Maintenance\\updates\\current.msu /quiet /norestart", "cmd.exe"
            ),
            process(at + 11 * M, server, "svc_patch", AUDIT_ON, "cmd.exe"),
        ]
    for role in ("files", "domain", "critical"):
        out["DeviceLogonEvents"].append(
            logon(_at(day, 21, 30), company.servers[role], "svc_backup", company.servers["backup"].ip)
        )
    for role in ("files", "critical", "management"):
        server = company.servers[role]
        out["DeviceProcessEvents"].append(process(_at(day, 0, 5), server, "SYSTEM", AGENT, "services.exe"))
        out["DnsEvents"] += [lookup(_at(day, 0, 6) + i * 10 * M, server, AGENT_DOMAIN, AGENT_ADDRESS) for i in range(143)]
    admin = company.admin_account(company.admins[day.toordinal() % len(company.admins)])
    out["AuditLogs"].append(
        directory_change(
            _at(day, 9, 15), "Update group", company.upn(admin), "Licenze Microsoft 365", company.office_ip, "Members=+1"
        )
    )


def rows(seed: int, company: Company, day: date) -> dict[str, list[Row]]:
    out: dict[str, list[Row]] = defaultdict(list)
    _people(company, day, seed, out)
    _jobs(company, day, out)
    return dict(out)
