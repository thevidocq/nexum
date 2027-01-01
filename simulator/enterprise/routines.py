"""The legitimate activities that raise alarms: each looks like an attack at first sight, and the logs say what it is. One is
hostile but harmless, and is not judged: the addresses that try passwords on an exposed server and never enter."""

from datetime import datetime, timedelta

from simulator import truth
from simulator.enterprise import kinds, workday
from simulator.enterprise.activity import (
    PASSWORD,
    H,
    M,
    S,
    Writer,
    directory_change,
    file,
    logon,
    next_time,
    office,
    process,
    registered,
    signin,
    temp,
)
from simulator.enterprise.directory import Company, Person
from simulator.templates import COUNTRIES

DAY = timedelta(days=1)


def vpn_exit(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    who, ip, place = people[0], w.address(), w.rng.choice(COUNTRIES)
    upn, device = company.upn(who.user), registered(who)
    w.log(
        "SigninLogs",
        *(signin(t - d * DAY - 2 * M, upn, ip, place, "VPN Gateway", device) for d in range(4)),
        signin(t, upn, ip, place, "Microsoft Teams", device),
    )
    w.alarm(t, kinds.TRAVEL, "Medium", who, ip=ip, country=place[0], city=place[1], app="Microsoft Teams")


def private_relay(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    who, place = people[0], w.rng.choice(COUNTRIES)
    upn, ip = company.upn(who.user), w.address()
    phone = f"{who.user.split('.')[1].upper()}-IPHONE (registered, compliant), Outlook for iOS"
    w.log(
        "SigninLogs",
        *(signin(t - d * DAY - w.rng.randrange(0, 90) * M, upn, ip, place, "Outlook Mobile", phone) for d in range(6)),
    )
    w.alarm(t, kinds.ANONYMOUS, "Medium", who, ip=ip, country=place[0], city=place[1], app="Outlook Mobile")


def vulnerability_scan(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    at = workday.scan_time(next_time(t, 3, 5).date())
    w.alarm(at + 5 * M, kinds.SCAN, "Low", user="svc_vulnscan", machine=company.servers["scanner"], count=str(workday.SCAN_PORTS))


def maintenance(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Every third night: on the others there is nothing to raise."""
    at = workday.maintenance_time(next_time(t, 0, 40).date())
    if at is None:
        return
    server = w.rng.choice(workday.maintained(company))
    w.alarm(at + 2 * M, kinds.AUDIT, "Low", user="svc_patch", machine=server)


def inventory(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    at = workday.inventory_time(next_time(t, 2, 10).date())
    w.alarm(
        at,
        kinds.POWERSHELL,
        "Medium",
        user="svc_sccm",
        machine=w.rng.choice(workday.inventoried(company)),
        process="ccmexec.exe",
        url=f"https://{company.servers['management'].name.lower()}.{company.domain}/packages/inventory.ps1",
        details={
            "ParentProcess": "ccmexec.exe",
            "CommandLine": "powershell.exe -NonInteractive -EncodedCommand RwBlAHQALQBDAGkAbQ",
        },
    )


def health_agent(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    server = company.servers[w.rng.choice(("files", "critical", "management"))]
    w.alarm(t, kinds.BEACON, "Low", user="SYSTEM", machine=server, domain_bad=workday.AGENT_DOMAIN, count="143")


def old_password(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """A job with the password changed the evening before, until somebody updates it."""
    server, source, n = company.servers["files"], company.servers["management"], w.rng.randrange(60, 140)
    account, admin = "svc_reports", company.upn(company.admin_account(w.rng.choice(company.admins)))
    w.log(
        "DeviceLogonEvents",
        *(logon(t - d * DAY, server, account, source.ip) for d in range(1, 7)),
        *(logon(t + i * 590 * S / n, server, account, source.ip, ok=False) for i in range(n)),
        logon(t + 47 * M, server, account, source.ip),
    )
    w.log(
        "AuditLogs",
        directory_change(
            t - 9 * H,
            "Reset user password",
            admin,
            company.upn(account),
            company.office_ip,
            "Reason=Scheduled rotation of service accounts",
        ),
        directory_change(
            t + 41 * M, "Update job credentials", admin, company.upn(account), company.office_ip, "Job=Nightly reports"
        ),
    )
    w.alarm(
        t + 52 * M,
        kinds.BRUTE_FORCE,
        "Medium",
        user=account,
        machine=server,
        ip=source.ip,
        count=str(n),
        details={"TargetAccount": account},
    )


def forgotten_password(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    who, pc, n = people[0], people[0].computer, w.rng.randrange(11, 24)
    upn, device, place = company.upn(who.user), registered(who), ("IT", company.city)
    w.log(
        "DeviceLogonEvents",
        *(logon(t + i * 25 * S, pc, who.user, pc.ip, ok=False, kind="Interactive") for i in range(n)),
        logon(t + 21 * M, pc, who.user, pc.ip, kind="Interactive"),
    )
    w.log(
        "SigninLogs",
        signin(t + 14 * M, upn, company.office_ip, place, "Windows Sign In", device, result="50126", mfa=PASSWORD),
        signin(t + 22 * M, upn, company.office_ip, place, "Windows Sign In", device),
    )
    w.log(
        "AuditLogs",
        directory_change(t + 18 * M, "Reset password (self-service)", upn, upn, company.office_ip, "Method=Authenticator app"),
    )
    w.alarm(t + 23 * M, kinds.BRUTE_FORCE, "Low", who, ip=pc.ip, count=str(n), details={"TargetAccount": who.user})


def software_rollout(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """The company's own program, not signed, put by the device management on everybody's computer."""
    setup, sha = f"{company.code.lower()}_presenze_{w.rng.randrange(3, 9)}.{w.rng.randrange(0, 9)}_setup.exe", w.hash()
    for i, p in enumerate(people[:18]):
        at = t + i * 3 * M
        w.log(
            "DeviceProcessEvents",
            process(at, p.computer, p.user, f"{temp(p.user, setup)} /S", "IntuneManagementExtension.exe", sha),
        )
        w.log(
            "DeviceFileEvents",
            file(at + M, p.computer, p.user, "FileCreated", "C:\\Program Files\\Presenze\\presenze.exe", setup),
        )
    w.alarm(t + 55 * M, kinds.UNSIGNED, "Medium", people[0], process=setup, hash=sha)


def new_laptop(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    who, n = people[0], w.rng.randrange(220, 640)
    upn, name = company.upn(who.user), f"{company.code}-LAP-{w.rng.randrange(1300, 1400)}"
    device, place = f"{name} (registered, compliant), Edge on Windows 11", ("IT", company.city)
    w.log(
        "AuditLogs",
        directory_change(
            t - 40 * M, "Register device", upn, upn, company.office_ip, f"Device={name}; Compliant=True; Owner=Corporate"
        ),
    )
    w.log(
        "SigninLogs",
        signin(t - 38 * M, upn, company.office_ip, place, "Windows Sign In", device),
        signin(t - M, upn, company.office_ip, place, "OneDrive SyncEngine", device),
    )
    w.log(
        "OfficeActivity",
        *(
            office(
                t + i * 800 * S / n,
                upn,
                "FileSyncDownloadedFull",
                company.office_ip,
                f"UserAgent=Microsoft SkyDriveSync; File=/sites/{who.department}/doc_{i:04d}.xlsx",
                "SharePoint",
            )
            for i in range(n)
        ),
    )
    w.alarm(
        t + 14 * M,
        kinds.DOWNLOAD,
        "Low",
        who,
        app="OneDrive SyncEngine",
        count=str(n),
        details={"Site": f"/sites/{who.department}"},
    )


def computer_setup(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """The help desk gives three computers the company's maintenance account, as on every new one."""
    admin = company.admins[0]
    account = company.admin_account(admin)
    for i, p in enumerate(people[:3]):
        at = t + i * 12 * M
        w.log("DeviceLogonEvents", logon(at - M, p.computer, account, admin.computer.ip, kind="RemoteInteractive"))
        w.log(
            "DeviceProcessEvents",
            process(at, p.computer, account, "net.exe localgroup administrators manutenzione_it /add", "cmd.exe"),
            process(at + 2 * M, p.computer, account, "msiexec.exe /i \\\\deploy\\base\\agente.msi /qn", "cmd.exe"),
        )
    w.alarm(
        t + 26 * M, kinds.NEW_ADMIN, "Medium", user=account, machine=people[0].computer, details={"NewAccount": "manutenzione_it"}
    )


def holiday_cover(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Before the holidays, the mail of the customers goes to the group's service company, as for the colleagues."""
    partner = f"servizi-{company.domain}"
    for i, p in enumerate(people[:3]):
        at, upn = t - i * DAY, company.upn(p.user)
        w.log(
            "SigninLogs",
            signin(at - 3 * M, upn, company.office_ip, ("IT", company.city), "Office 365 Exchange Online", registered(p)),
        )
        w.log(
            "OfficeActivity",
            office(
                at,
                upn,
                "New-InboxRule",
                company.office_ip,
                f"Name=Ferie; From=clienti; ForwardTo=assistenza@{partner}; DeleteMessage=False",
            ),
        )
    w.log(
        "AuditLogs",
        directory_change(
            t - 6 * DAY,
            "Add remote domain",
            company.upn(company.admin_account(company.admins[1])),
            partner,
            company.office_ip,
            "AllowedForwarding=True; Reason=Customer service of the group",
        ),
    )
    w.alarm(
        t,
        kinds.FORWARDING,
        "Medium",
        people[0],
        domain_bad=partner,
        details={"ForwardTo": "assistenza@{domain_bad}", "RuleName": "Ferie"},
    )


def knocking(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    server, ip, place, n = company.servers["exposed"], w.address(), w.rng.choice(COUNTRIES), w.rng.randrange(40, 200)
    w.log(
        "DeviceLogonEvents",
        *(
            logon(t + i * 580 * S / n, server, w.rng.choice(("administrator", "admin", "test", "scanner")), ip, ok=False)
            for i in range(n)
        ),
    )
    w.alarm(
        t + 10 * M,
        kinds.BRUTE_FORCE,
        "Low",
        user="administrator",
        machine=server,
        ip=ip,
        country=place[0],
        city=place[1],
        count=str(n),
    )


# Of a server or of a job, not of a person: the alarms of one kind are about the same thing, whatever the day.
SCHEDULED = ("vulnerability_scan", "maintenance", "inventory")  # when the job runs, one alarm a day at most
IMPERSONAL = (*SCHEDULED, "health_agent", "knocking")
ALLOWED = truth.AUTHORIZED
# What writes it, how often it comes among the others, what is known of it, and what in the logs decides.
ROUTINES = {
    "vpn_exit": (vpn_exit, 12, ALLOWED, "The VPN with MFA from the same address on the days before, and the registered computer"),
    "private_relay": (
        private_relay,
        9,
        ALLOWED,
        "The registered phone with MFA, from the same address for six days, and only the mail",
    ),
    "vulnerability_scan": (vulnerability_scan, 5, ALLOWED, "nessusd.exe with its service account, at the same time every night"),
    "maintenance": (
        maintenance,
        5,
        ALLOWED,
        "The scheduled job on three servers: audit off, updates, audit on eleven minutes later, every third night",
    ),
    "inventory": (inventory, 6, ALLOWED, "The management agent, every night at the same time on many computers"),
    "health_agent": (
        health_agent,
        7,
        ALLOWED,
        "The health agent on three servers, every ten minutes for weeks, started as a service",
    ),
    "old_password": (
        old_password,
        6,
        ALLOWED,
        "A service account whose password was changed the evening before; its job is then updated",
    ),
    "forgotten_password": (
        forgotten_password,
        9,
        ALLOWED,
        "At the person's own computer, then a password reset with the authenticator",
    ),
    "software_rollout": (
        software_rollout,
        7,
        ALLOWED,
        "The device management installs the same file on eighteen computers in an hour",
    ),
    "new_laptop": (
        new_laptop,
        9,
        ALLOWED,
        "OneDrive filling a company laptop registered forty minutes before, from the office with MFA",
    ),
    "computer_setup": (
        computer_setup,
        6,
        ALLOWED,
        "The help desk's account, the same command on three computers, then the agent installed",
    ),
    "holiday_cover": (
        holiday_cover,
        6,
        ALLOWED,
        "From the office with MFA, to a domain allowed by an administrator, as two colleagues did",
    ),
    "knocking": (knocking, 10, None, "Failures only: nobody entered"),
}
