"""The alarms that nothing happened behind: those of a rule that is wrong, where the logs show that what it says did not take
place (false positives), and those of what the person does every day, with the days before to compare with (benign)."""

from datetime import datetime, timedelta

from simulator import truth
from simulator.enterprise import kinds
from simulator.enterprise.activity import (
    H,
    M,
    S,
    Writer,
    connection,
    file,
    logon,
    lookup,
    next_time,
    office,
    process,
    registered,
    signin,
)
from simulator.enterprise.directory import Company, Person
from simulator.templates import COUNTRIES

DAY = timedelta(days=1)
FEED, FEED_ADDRESS = "aggiornamenti.meteo-lavoro.it", "151.11.48.20"
DELIVERY, DELIVERY_ADDRESS = "invio.grandi-file.eu", "195.110.124.9"


# The rule is wrong.
def wrong_place(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """For half an hour the address of the office is placed abroad, for everybody who works there."""
    who, place = people[0], w.rng.choice(COUNTRIES)
    upn, home = company.upn(who.user), ("IT", company.city)
    w.log(
        "SigninLogs",
        signin(t - 55 * M, upn, company.office_ip, home, "Microsoft Teams", registered(who)),
        *(
            signin(t - i * 4 * M, company.upn(p.user), company.office_ip, place, "SharePoint Online", registered(p))
            for i, p in enumerate(people[:7])
        ),
    )
    w.alarm(t, kinds.TRAVEL, "Medium", who, country=place[0], city=place[1], app="SharePoint Online")


def known_program(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Neither new nor in the temporary folder: installed on several computers, and used for days."""
    program, sha = f"firmadoc{w.rng.randrange(2, 9)}.exe", w.hash()
    command = f"C:\\PROGRA~1\\FirmaDoc\\{program}"
    w.log(
        "DeviceProcessEvents",
        *(
            process(t - d * DAY + i * 17 * M, p.computer, p.user, command, "explorer.exe", sha)
            for d in range(1, 10)
            for i, p in enumerate(people[:6])
        ),
        process(t, people[0].computer, people[0].user, command, "explorer.exe", sha),
    )
    w.alarm(t, kinds.UNSIGNED, "Medium", people[0], process=program, hash=sha)


def moved_folder(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Files moved inside SharePoint, counted as downloads: none left it."""
    who, n = people[0], w.rng.randrange(180, 420)
    upn, site = company.upn(who.user), f"/sites/{who.department}"
    w.log("SigninLogs", signin(t - 6 * M, upn, company.office_ip, ("IT", company.city), "SharePoint Online", registered(who)))
    w.log(
        "OfficeActivity",
        *(
            office(
                t + i * 600 * S / n,
                upn,
                "FileMoved",
                company.office_ip,
                f"UserAgent=Edge; File={site}/pratiche/doc_{i:04d}.xlsx; Destination={site}/archivio/doc_{i:04d}.xlsx",
                "SharePoint",
            )
            for i in range(n)
        ),
    )
    w.alarm(t + 11 * M, kinds.DOWNLOAD, "Low", who, app="SharePoint Online", count=str(n), details={"Site": site})


def renamed_photos(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Photos put in order by a program: a common extension, and the shadow copies untouched."""
    who, n, program, sha = people[0], w.rng.randrange(140, 320), "FotoOrdina.exe", w.hash()
    pc = who.computer
    w.log("DeviceProcessEvents", process(t - M, pc, who.user, f"C:\\PROGRA~1\\FotoOrdina\\{program}", "explorer.exe", sha))
    w.log(
        "DeviceFileEvents",
        *(
            file(t + i * 400 * S / n, pc, who.user, "FileRenamed", f"cantiere_{i:04d}.jpg", program, f"IMG_{2100 + i}.jpeg")
            for i in range(n)
        ),
        *(file(t + 20 * M + i * M, pc, who.user, "FileModified", f"cantiere_{i:04d}.jpg", "mspaint.exe") for i in range(4)),
    )
    w.alarm(t + 26 * M, kinds.RANSOMWARE, "High", who, process=program, hash=sha, count=str(n), details={"Extension": ".jpg"})


def account_removed(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """The help desk takes an old account away; the rule reads any change of the group as an addition."""
    admin, pc, old = company.admins[1], people[0].computer, f"locale{w.rng.randrange(10, 99)}"
    account = company.admin_account(admin)
    w.log("DeviceLogonEvents", logon(t - 2 * M, pc, account, admin.computer.ip, kind="RemoteInteractive"))
    w.log(
        "DeviceProcessEvents",
        process(t, pc, account, f"net.exe localgroup administrators {old} /delete", "cmd.exe"),
        process(t + M, pc, account, f"net.exe user {old} /delete", "cmd.exe"),
    )
    w.alarm(t + 2 * M, kinds.NEW_ADMIN, "Medium", user=account, machine=pc, details={"NewAccount": old})


# What the person does every day.
def daily_download(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    who, usual = people[0], w.rng.randrange(130, 210)
    upn, site = company.upn(who.user), f"/sites/{who.department}/schede"
    count = usual
    for d in range(9, -1, -1):
        begin, count = t - d * DAY + w.rng.randrange(-15, 15) * M * bool(d), round(usual * w.rng.uniform(0.9, 1.1))
        w.log(
            "SigninLogs",
            signin(begin - 5 * M, upn, company.office_ip, ("IT", company.city), "SharePoint Online", registered(who)),
        )
        w.log(
            "OfficeActivity",
            *(
                office(
                    begin + i * 540 * S / count,
                    upn,
                    "FileDownloaded",
                    company.office_ip,
                    f"UserAgent=Edge; File={site}/scheda_{i:03d}.pdf",
                    "SharePoint",
                )
                for i in range(count)
            ),
        )
    w.alarm(t + 10 * M, kinds.DOWNLOAD, "Low", who, app="SharePoint Online", count=str(count), details={"Site": site})


def evening_shift(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """Who looks after the systems in the evening, from home, at the same time as on the days before."""
    who, server, at = people[0], company.servers["exposed"], next_time(t, 21, 10)
    upn, place = company.upn(who.user), ("IT", company.city)
    for d in range(10):
        begin = at - d * DAY + w.rng.randrange(0, 12) * M
        w.log("SigninLogs", signin(begin, upn, who.home_ip, place, "VPN Gateway", registered(who)))
        w.log("DeviceLogonEvents", logon(begin + 2 * M, server, who.user, who.home_ip, kind="RemoteInteractive"))
    w.alarm(at + 15 * M, kinds.REMOTE_ACCESS, "Low", who, machine=server, ip=who.home_ip)


def news_feed(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """A program of the desktop that asks for its news every ten minutes, on several computers, for days."""
    for p in people[:5]:
        for d in range(7):
            w.log("DnsEvents", *(lookup(t - d * DAY - i * 10 * M, p.computer, FEED, FEED_ADDRESS) for i in range(36)))
            w.log("DeviceProcessEvents", process(t - d * DAY - 6 * H, p.computer, p.user, "MeteoLavoro.exe", "explorer.exe"))
    w.alarm(t, kinds.BEACON, "Low", people[0], domain_bad=FEED, count="36")


def customer_delivery(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    """The files of the day to the customers, with the service used for it at the same time of every day."""
    who, usual = people[0], w.rng.randrange(24, 40)
    for d in range(10):
        begin, n = t - d * DAY, usual + w.rng.randrange(-3, 4)
        w.log("DnsEvents", lookup(begin - S, who.computer, DELIVERY, DELIVERY_ADDRESS))
        w.log("DeviceProcessEvents", process(begin - 2 * M, who.computer, who.user, "msedge.exe", "explorer.exe"))
        w.log(
            "CommonSecurityLog",
            *(connection(begin + i * 35 * S, who.computer, DELIVERY_ADDRESS, 443) for i in range(n)),
        )
    w.alarm(t + 26 * M, kinds.UPLOAD, "Low", who, domain_bad=DELIVERY, count=str(w.rng.randrange(600, 900)))


WRONG, USUAL = truth.FALSE_POSITIVE, truth.BENIGN
# What writes it, how often it comes among the others, what is known of it, and what in the logs decides.
EVERYDAY = {
    "wrong_place": (wrong_place, 5, WRONG, "The address is the office's, placed abroad for everybody: nobody moved"),
    "known_program": (known_program, 4, WRONG, "The same file from its own folder for nine days, on six computers"),
    "moved_folder": (moved_folder, 4, WRONG, "Only FileMoved, inside the same site: no file was downloaded"),
    "renamed_photos": (renamed_photos, 2, WRONG, "From .jpeg to .jpg, still opened afterwards, and no command on shadow copies"),
    "account_removed": (account_removed, 3, WRONG, "The commands end with /delete: an account was taken away, not added"),
    "daily_download": (daily_download, 4, USUAL, "As many files, from the same folder, on each of the nine days before"),
    "evening_shift": (evening_shift, 3, USUAL, "The same session from the same home address every evening, with MFA"),
    "news_feed": (news_feed, 3, USUAL, "The same program and the same rhythm on five computers, for a week"),
    "customer_delivery": (customer_delivery, 4, USUAL, "As many connections to the same service at the same time of every day"),
}
