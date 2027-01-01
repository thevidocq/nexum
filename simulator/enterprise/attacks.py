"""The attacks on the accounts and on the data, from the first step to the last."""

from datetime import datetime

from simulator.enterprise import kinds
from simulator.enterprise.activity import (
    MFA,
    PASSWORD,
    UNKNOWN_DEVICE,
    H,
    M,
    S,
    Writer,
    connection,
    directory_change,
    file,
    lookup,
    next_time,
    office,
    process,
    registered,
    signin,
)
from simulator.enterprise.directory import Company, Person
from simulator.templates import COUNTRIES

PHISHING, SPRAY, FATIGUE, LEAVER = "phishing_mailbox", "password_spray", "mfa_fatigue", "leaver"
WHY = {
    PHISHING: "The password typed on a look-alike page, then a device never seen without MFA, a hidden rule on the invoices and "
    "the supplier folders taken with a script",
    SPRAY: "One address fails on many accounts and enters one of them, which then gives an unknown application its mail",
    FATIGUE: "Eight MFA prompts refused and one accepted at night, from a device never seen; "
    "then a privileged role to a new account",
    LEAVER: "No stolen account: the person's own computer, with files of other departments archived under another name and sent "
    "to a personal storage after their leaving was recorded",
}


def phishing_mailbox(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    t = next_time(t, w.rng.randrange(7, 13), w.rng.randrange(0, 60))
    who, upn, ip, place = people[0], company.upn(people[0].user), w.address(), w.rng.choice(COUNTRIES)
    domain = w.hostile_domain("login-verifica", "portale-documenti", "area-fornitori")
    url, page = f"https://{domain}/{w.rng.randrange(10**5, 10**6)}/accesso", str(w.address())
    w.log("DnsEvents", lookup(t, who.computer, domain, page))
    w.log("CommonSecurityLog", *(connection(t + i * 20 * S, who.computer, page, 443) for i in range(4)))
    w.log("DeviceProcessEvents", process(t - 2 * S, who.computer, who.user, f"msedge.exe --single-argument {url}", "outlook.exe"))
    w.log(
        "OfficeActivity",
        office(
            t - 3 * M,
            upn,
            "MailItemsAccessed",
            company.office_ip,
            f"Folder=Inbox; Subject=Fattura in sospeso; Sender=amministrazione@{domain}",
        ),
    )
    w.alarm(t + 2 * M, kinds.PHISHING_CLICK, "Medium", who, url=url)

    entry = t + 47 * M
    w.log(
        "SigninLogs",
        signin(entry, upn, ip, place, "Office 365 Exchange Online", UNKNOWN_DEVICE, mfa=PASSWORD),
        signin(entry + 3 * M, upn, ip, place, "My Signins", UNKNOWN_DEVICE, mfa=PASSWORD),
    )
    w.log(
        "AuditLogs",
        directory_change(
            entry + 4 * M, "User registered security info", upn, upn, ip, "Method=Authenticator app; Phone=new device"
        ),
    )
    w.log("OfficeActivity", office(entry + 2 * M, upn, "MailItemsAccessed", ip, "Folder=Inbox; Items=386"))
    w.alarm(entry + 5 * M, kinds.TRAVEL, "High", who, ip=ip, country=place[0], city=place[1], app="Office 365 Exchange Online")

    rule = entry + 52 * M
    outside = w.hostile_domain("posta-archivio", "mail-backup")
    w.log(
        "OfficeActivity",
        office(
            rule,
            upn,
            "New-InboxRule",
            ip,
            f"Name=..; SubjectContains=fattura,IBAN,pagamento; ForwardTo=archivio@{outside}; DeleteMessage=True",
        ),
        office(rule + 40 * M, upn, "Send", ip, "Subject=Nuove coordinate bancarie; Recipients=14; SavedToSentItems=False"),
    )
    w.alarm(
        rule,
        kinds.FORWARDING,
        "High",
        who,
        ip=ip,
        domain_bad=outside,
        details={"ForwardTo": "archivio@{domain_bad}", "RuleName": ".."},
    )

    take, n = entry + 5 * H, w.rng.randrange(180, 420)
    w.log("SigninLogs", signin(take - 2 * M, upn, ip, place, "SharePoint Online", UNKNOWN_DEVICE, mfa=MFA))
    w.log(
        "OfficeActivity",
        *(
            office(
                take + i * 700 * S / n,
                upn,
                "FileDownloaded",
                ip,
                f"UserAgent=python-requests/2.32; File=/sites/fornitori/contratti/doc_{i:04d}.pdf",
                "SharePoint",
            )
            for i in range(n)
        ),
    )
    w.alarm(
        take + 12 * M,
        kinds.DOWNLOAD,
        "Medium",
        who,
        ip=ip,
        country=place[0],
        city=place[1],
        app="SharePoint Online",
        count=str(n),
        details={"Site": "/sites/fornitori"},
    )


def password_spray(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    ip, place, targets = w.address(), w.rng.choice(COUNTRIES), company.people[3:]
    who, upn = people[0], company.upn(people[0].user)
    w.log(
        "SigninLogs",
        *(
            signin(
                t + i * 75 * S, company.upn(p.user), ip, place, "Authenticated SMTP", UNKNOWN_DEVICE, result="50126", mfa=PASSWORD
            )
            for i, p in enumerate(targets)
            if p != who
        ),
    )
    w.alarm(
        t + len(targets) * 75 * S,
        kinds.SPRAY,
        "Medium",
        user="",
        ip=ip,
        country=place[0],
        city=place[1],
        count=str(len(targets) - 1),
    )

    entry = t + 64 * M
    w.log(
        "SigninLogs",
        signin(entry, upn, ip, place, "Authenticated SMTP", UNKNOWN_DEVICE, mfa=PASSWORD),
        signin(entry + 6 * M, upn, ip, place, "Office 365 Exchange Online", UNKNOWN_DEVICE, mfa=PASSWORD),
    )
    w.log("OfficeActivity", office(entry + 8 * M, upn, "MailItemsAccessed", ip, "Folder=Inbox; Items=144"))
    w.alarm(
        entry + 7 * M, kinds.SIGNIN_AFTER_SPRAY, "High", who, ip=ip, country=place[0], city=place[1], app="Authenticated SMTP"
    )

    consent, app = entry + 2 * H, w.rng.choice(("PDF Viewer Plus", "Mail Organizer", "Calendar Sync Pro"))
    w.log(
        "AuditLogs",
        directory_change(
            consent,
            "Consent to application",
            upn,
            app,
            ip,
            "Scope=Mail.ReadWrite Mail.Send offline_access; PublisherVerified=False",
        ),
    )
    w.log(
        "OfficeActivity",
        *(office(consent + (20 + i) * M, upn, "MailItemsAccessed", ip, f"ClientAppId={app}; Items={40 + i}") for i in range(12)),
    )
    w.alarm(consent, kinds.CONSENT, "High", who, ip=ip, app=app)


def mfa_fatigue(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Of an administrator, at night."""
    who = w.rng.choice(company.admins)
    account = company.admin_account(who)
    upn, ip, place = company.upn(account), w.address(), w.rng.choice(COUNTRIES)
    t = next_time(t, 1, w.rng.randrange(0, 50))
    w.log(
        "SigninLogs",
        *(signin(t + i * 90 * S, upn, ip, place, "Azure Portal", UNKNOWN_DEVICE, result="500121") for i in range(8)),
        signin(t + 13 * M, upn, ip, place, "Azure Portal", UNKNOWN_DEVICE),
    )
    w.alarm(
        t + 13 * M,
        kinds.TRAVEL,
        "High",
        user=account,
        machine=who.computer,
        ip=ip,
        country=place[0],
        city=place[1],
        app="Azure Portal",
        details={"AuthenticationRequirement": MFA},
    )

    grant, ghost = t + 31 * M, company.upn(f"svc.sync{w.rng.randrange(10, 99)}")
    w.log(
        "AuditLogs",
        directory_change(grant - 4 * M, "Add user", upn, ghost, ip, "UserType=Member; PasswordProfile=set"),
        directory_change(grant, "Add member to role", upn, ghost, ip, "Role=Global Administrator; Permanent=True"),
    )
    w.log("SigninLogs", signin(grant + 11 * M, ghost, ip, place, "Azure Portal", UNKNOWN_DEVICE, mfa=PASSWORD))
    w.alarm(grant, kinds.ROLE_ADDED, "High", user=account, machine=who.computer, ip=ip, app="Global Administrator")

    after = grant + 48 * M
    w.log(
        "AuditLogs",
        directory_change(
            after,
            "Update conditional access policy",
            ghost,
            "Require MFA for administrators",
            ip,
            "State=Disabled; PreviousState=Enabled",
        ),
    )
    w.log("SigninLogs", signin(after + 5 * M, upn, ip, place, "Azure Active Directory PowerShell", UNKNOWN_DEVICE, mfa=PASSWORD))
    w.alarm(
        after + 5 * M,
        kinds.ANONYMOUS,
        "High",
        user=account,
        machine=who.computer,
        ip=ip,
        country=place[0],
        city=place[1],
        app="Azure Active Directory PowerShell",
    )


def leaver(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Nobody broke in: the person takes the data away before leaving."""
    who, pc = people[0], people[0].computer
    upn, device = company.upn(who.user), registered(who)
    t = next_time(t, w.rng.choice((15, 16)), w.rng.randrange(0, 50))
    n, other = w.rng.randrange(600, 890), w.rng.choice(("commerciale", "ricerca", "direzione"))
    w.log(
        "AuditLogs",
        directory_change(
            t - 50 * H,
            "Update user",
            company.upn("hr.sync"),
            upn,
            company.office_ip,
            f"EmployeeLeaveDateTime={t.date().isoformat()}; Reason=Resignation; Department={who.department}",
        ),
    )
    w.log("SigninLogs", signin(t - 9 * M, upn, company.office_ip, ("IT", company.city), "SharePoint Online", device))
    w.log(
        "OfficeActivity",
        *(
            office(
                t + i * 840 * S / n,
                upn,
                "FileDownloaded",
                company.office_ip,
                f"UserAgent=Edge; File=/sites/{other}/clienti/scheda_{i:04d}.xlsx",
                "SharePoint",
            )
            for i in range(n)
        ),
    )
    w.alarm(t + 14 * M, kinds.DOWNLOAD, "Medium", who, app="SharePoint Online", count=str(n), details={"Site": f"/sites/{other}"})

    pack, storage = t + 75 * M, w.rng.choice(("mega.nz", "wetransfer.com", "dropbox.com"))
    w.log(
        "DeviceProcessEvents",
        process(
            pack,
            pc,
            who.user,
            f"7z.exe a -p -mhe=on C:\\Users\\{who.user}\\Desktop\\foto_vacanze.7z C:\\Users\\{who.user}\\Downloads\\clienti",
            "explorer.exe",
        ),
    )
    w.log(
        "DeviceFileEvents",
        file(pack + 6 * M, pc, who.user, "FileCreated", "foto_vacanze.7z", "7z.exe"),
        *(file(pack + (20 + i) * M, pc, who.user, "FileDeleted", f"scheda_{i:04d}.xlsx", "explorer.exe") for i in range(30)),
    )
    sent = pack + 11 * M
    w.log("DnsEvents", lookup(sent, pc, storage, "31.216.145.5"))
    w.log("CommonSecurityLog", *(connection(sent + i * 40 * S, pc, "31.216.145.5", 443) for i in range(45)))
    w.alarm(sent + 30 * M, kinds.UPLOAD, "Medium", who, domain_bad=storage, count=str(w.rng.randrange(900, 2400)))


ATTACKS = {PHISHING: phishing_mailbox, SPRAY: password_spray, FATIGUE: mfa_fatigue, LEAVER: leaver}
