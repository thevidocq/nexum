"""The attacks on the computers and the servers, from the first step to the last."""

from datetime import datetime

from simulator.enterprise import kinds
from simulator.enterprise.activity import (
    H,
    M,
    Row,
    S,
    Writer,
    connection,
    file,
    logon,
    lookup,
    next_time,
    process,
    temp,
)
from simulator.enterprise.directory import Company, Machine, Person
from simulator.network_logs import SERVICES, USUAL_NAMES
from simulator.templates import COUNTRIES

RANSOMWARE, SUPPLIER, EXPOSED, USB = "ransomware", "supplier", "exposed_server", "usb_drive"
AUDIT_OFF = "auditpol.exe /set /category:* /success:disable /failure:disable"
WHY = {
    RANSOMWARE: "A Word macro, its program in %TEMP% that calls outside, the memory of LSASS, an administrator's account on two "
    "servers, the audit off, the shadow copies deleted and the files renamed",
    SUPPLIER: "The supplier's account at night from an address never used, a new local administrator, data packed "
    "and sent outside",
    EXPOSED: "After the failures a sign-in from the same address succeeds; then a new administrator, the log cleared and a "
    "search for other servers",
    USB: "A program from a USB drive that copies itself, calls outside and looks for the other computers",
}


def _scan(t: datetime, source: Machine, company: Company, ports: int) -> list[Row]:
    net = ".".join(source.ip.split(".")[:2])
    numbers = [*SERVICES, *(p for p in range(1, 2000) if p not in SERVICES)][:ports]
    return [
        connection(t + i * 280 * S / ports, source, f"{net}.4.{10 + i % 40}", p, "allow" if p in (445, 3389) else "reset-both")
        for i, p in enumerate(numbers)
    ]


def _beacon(w: Writer, t: datetime, machine: Machine, domain: str, answer: str, times: int) -> None:
    w.log(
        "DnsEvents",
        *(lookup(t + i * M + w.rng.randrange(0, 4) * S, machine, domain, answer) for i in range(times)),
        *(lookup(t + w.rng.randrange(0, times) * M, machine, w.rng.choice(USUAL_NAMES), "13.107.6.156") for _ in range(12)),
    )
    w.log("CommonSecurityLog", *(connection(t + i * 5 * M, machine, answer, 443) for i in range(times // 5)))


def ransomware(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    t = next_time(t, w.rng.randrange(7, 12), w.rng.randrange(0, 60))
    who, pc, files = people[0], people[0].computer, company.servers["files"]
    admin = company.admin_account(w.rng.choice(company.admins))
    program, sha, ip = w.rng.choice(("fattura_viewer.exe", "pdfsync.exe", "scan_reader.exe")), w.hash(), w.address()
    domain = w.hostile_domain("cdn-assets", "update-static", "metrics-edge")
    run = temp(who.user, program)
    w.log(
        "DeviceProcessEvents",
        process(
            t - 40 * S,
            pc,
            who.user,
            f"WINWORD.EXE C:\\Users\\{who.user}\\Downloads\\Sollecito_{w.rng.randrange(1000, 9999)}.docm",
            "outlook.exe",
        ),
        process(t, pc, who.user, "powershell.exe -nop -w hidden -EncodedCommand SQBFAFgAIAAoAE4AZQB3AC0A", "winword.exe"),
        process(t + M, pc, who.user, run, "powershell.exe", sha),
        process(t + 2 * M, pc, who.user, f"schtasks.exe /create /sc onlogon /tn OneDriveSync /tr {run}", program),
    )
    w.log("DeviceFileEvents", file(t + 30 * S, pc, who.user, "FileCreated", program, "powershell.exe"))
    w.alarm(
        t,
        kinds.POWERSHELL,
        "High",
        who,
        url=f"https://{domain}/{w.rng.randrange(10**4, 10**5)}/a",
        process="powershell.exe",
        details={"ParentProcess": "winword.exe"},
    )

    calls = t + 9 * M
    _beacon(w, calls, pc, domain, ip, 170)
    w.alarm(calls + 170 * M, kinds.BEACON, "Medium", who, domain_bad=domain, count="170")

    dump = t + 5 * H
    tool = temp(who.user, "dbg64.exe")
    w.log("DeviceProcessEvents", process(dump, pc, who.user, f"{tool} -accepteula -ma lsass.exe l.dmp", program, sha[::-1]))
    w.log("DeviceLogonEvents", logon(dump - 90 * M, pc, admin, pc.ip, kind="RemoteInteractive"))  # the help desk, that morning
    w.alarm(dump, kinds.CREDENTIALS, "High", who, process=f"{tool} -ma lsass.exe", hash=sha[::-1])

    move = dump + 70 * M
    for i, server in enumerate((company.servers["backup"], files)):
        w.log("DeviceLogonEvents", logon(move + i * 6 * M, server, admin, pc.ip))
        w.log("CommonSecurityLog", connection(move + i * 6 * M, pc, server.ip, 445))
        w.log(
            "DeviceProcessEvents", process(move + (i * 6 + 1) * M, server, "SYSTEM", "C:\\Windows\\PSEXESVC.exe", "services.exe")
        )
    w.alarm(move + 7 * M, kinds.REMOTE_SERVICE, "High", user=admin, machine=files, ip_internal=pc.ip, process="PSEXESVC")

    blind = move + 3 * H
    w.log(
        "DeviceProcessEvents",
        process(blind, files, admin, AUDIT_OFF, "cmd.exe"),
        process(blind + M, files, admin, "net.exe stop VSS", "cmd.exe"),
    )
    w.alarm(blind, kinds.AUDIT, "Low", user=admin, machine=files)

    end, n = blind + 40 * M, w.rng.randrange(320, 880)
    note, extension = "COME_RECUPERARE_I_FILE.txt", "." + "".join(w.rng.choice("abcdefghkmnpqrstuvwxyz") for _ in range(6))
    encryptor = "C:\\ProgramData\\svcupd.exe"
    w.log(
        "DeviceProcessEvents",
        process(end, files, admin, encryptor, "PSEXESVC.exe", sha[:32] * 2),
        process(end + 10 * S, files, admin, "vssadmin.exe delete shadows /all /quiet", "svcupd.exe", sha[:32] * 2),
    )
    w.log(
        "DeviceFileEvents",
        *(
            file(
                end + 20 * S + i * 500 * S / n,
                files,
                admin,
                "FileRenamed",
                f"pratica_{i:04d}.docx{extension}",
                "svcupd.exe",
                f"pratica_{i:04d}.docx",
            )
            for i in range(n)
        ),
        file(end + 9 * M, files, admin, "FileCreated", note, "svcupd.exe"),
    )
    w.alarm(
        end + 9 * M,
        kinds.RANSOMWARE,
        "High",
        user=admin,
        machine=files,
        process="svcupd.exe",
        hash=sha[:32] * 2,
        count=str(n),
        details={"Extension": extension},
    )


def supplier(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    account, server, ip, place = company.supplier, company.servers["critical"], w.address(), w.rng.choice(COUNTRIES)
    t = next_time(t, w.rng.choice((1, 2)), w.rng.randrange(0, 50))
    w.log("DeviceLogonEvents", logon(t, server, account, ip, kind="RemoteInteractive"))
    w.log(
        "DeviceProcessEvents",
        process(t + 3 * M, server, account, "whoami.exe /all", "cmd.exe"),
        process(t + 4 * M, server, account, 'net.exe group "Domain Admins" /domain', "cmd.exe"),
    )
    w.alarm(t, kinds.REMOTE_ACCESS, "Medium", user=account, machine=server, ip=ip, country=place[0], city=place[1])

    new, created = f"support{w.rng.randrange(10, 99)}", t + 22 * M
    w.log(
        "DeviceProcessEvents",
        process(created, server, account, f"net.exe user {new} Kx-{w.rng.randrange(1000, 9999)} /add", "cmd.exe"),
        process(created + M, server, account, f"net.exe localgroup administrators {new} /add", "cmd.exe"),
    )
    w.log("DeviceLogonEvents", logon(created + 20 * M, server, new, ip, kind="RemoteInteractive"))
    w.alarm(created + M, kinds.NEW_ADMIN, "High", user=account, machine=server, details={"NewAccount": new})

    sent, storage = created + 95 * M, w.hostile_domain("storage-eu", "files-drop")
    target = w.address()
    w.log(
        "DeviceProcessEvents",
        process(sent - 20 * M, server, new, "7z.exe a -p C:\\ProgramData\\logs.7z D:\\Archivio", "cmd.exe"),
        process(
            sent, server, new, f"C:\\ProgramData\\rclone.exe copy C:\\ProgramData\\logs.7z remote:{storage}", "cmd.exe", w.hash()
        ),
    )
    w.log("DnsEvents", lookup(sent, server, storage, target))
    w.log("CommonSecurityLog", *(connection(sent + i * 30 * S, server, target, 443) for i in range(80)))
    w.alarm(
        sent + 41 * M, kinds.UPLOAD, "High", user=new, machine=server, domain_bad=storage, count=str(w.rng.randrange(3000, 9000))
    )


def exposed_server(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    server, ip, place, n = company.servers["exposed"], w.address(), w.rng.choice(COUNTRIES), w.rng.randrange(150, 420)
    w.log("DeviceLogonEvents", *(logon(t + i * 590 * S / n, server, "administrator", ip, ok=False) for i in range(n)))
    w.alarm(
        t + 10 * M,
        kinds.BRUTE_FORCE,
        "Medium",
        user="administrator",
        machine=server,
        ip=ip,
        country=place[0],
        city=place[1],
        count=str(n),
    )

    entry, new = t + 38 * M, f"helpdesk{w.rng.randrange(2, 9)}"
    w.log("DeviceLogonEvents", logon(entry, server, "administrator", ip, kind="RemoteInteractive"))
    w.log(
        "DeviceProcessEvents",
        process(entry + 4 * M, server, "administrator", f"net.exe user {new} Zq-{w.rng.randrange(1000, 9999)} /add", "cmd.exe"),
        process(entry + 5 * M, server, "administrator", f"net.exe localgroup administrators {new} /add", "cmd.exe"),
    )
    w.alarm(entry + 5 * M, kinds.NEW_ADMIN, "High", user="administrator", machine=server, details={"NewAccount": new})

    w.log("DeviceLogonEvents", logon(entry + 30 * M, server, new, ip, kind="RemoteInteractive"))
    w.log("DeviceProcessEvents", process(entry + 34 * M, server, new, "wevtutil.exe cl Security", "cmd.exe"))
    w.alarm(entry + 34 * M, kinds.LOG_CLEARED, "Medium", user=new, machine=server)

    look, ports = entry + 100 * M, w.rng.randrange(200, 700)
    w.log(
        "DeviceProcessEvents",
        process(look - 15 * S, server, new, f"{temp(new, 'netcheck.exe')} -sS -T4 --top-ports {ports}", "cmd.exe", w.hash()),
    )
    w.log("CommonSecurityLog", *_scan(look, server, company, ports))
    w.alarm(look + 5 * M, kinds.SCAN, "Medium", user=new, machine=server, count=str(ports))


def usb_drive(w: Writer, t: datetime, company: Company, people: list[Person]) -> None:
    t = next_time(t, w.rng.randrange(6, 14), w.rng.randrange(0, 60))
    who, pc, sha, ip = people[0], people[0].computer, w.hash(), w.address()
    domain, program = w.hostile_domain("sync-node", "time-check", "driver-pack"), "manuale_macchina.exe"
    copy = f"C:\\Users\\{who.user}\\AppData\\Roaming\\{program}"
    w.log(
        "DeviceProcessEvents",
        process(t, pc, who.user, f"E:\\{program}", "explorer.exe", sha),
        process(
            t + 30 * S,
            pc,
            who.user,
            f"reg.exe add HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run /v Sync /d {copy}",
            program,
        ),
    )
    w.log("DeviceFileEvents", file(t + 20 * S, pc, who.user, "FileCreated", program, program, f"E:\\{program}"))
    w.alarm(t, kinds.REMOVABLE, "Medium", who, process=program, hash=sha)

    _beacon(w, t + 4 * M, pc, domain, ip, 130)
    w.alarm(t + 134 * M, kinds.BEACON, "Medium", who, domain_bad=domain, count="130")

    look, ports = t + 200 * M, w.rng.randrange(90, 400)
    w.log("DeviceProcessEvents", process(look - 10 * S, pc, who.user, f"{copy} --discover 445,3389", program, sha))
    w.log("CommonSecurityLog", *_scan(look, pc, company, ports))
    w.alarm(look + 5 * M, kinds.SCAN, "Medium", who, count=str(ports))


ATTACKS = {RANSOMWARE: ransomware, SUPPLIER: supplier, EXPOSED: exposed_server, USB: usb_drive}
