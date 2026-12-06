"""Alarm templates: what a source raises, with its entities and how it evolves in the source.

Placeholders in titles and descriptions: {user} {upn} {host} {ip} {ip_internal} {country} {city} {process}
{domain_bad} {url} {hash} {count} {app}.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Step:
    """A change made in the source after creation (minutes after creation, probability)."""

    after_min: tuple[int, int]
    probability: float
    status: str | None = None
    severity: str | None = None
    classification: str | None = None


@dataclass(frozen=True)
class Template:
    key: str
    title: str
    description: str
    severity: dict[str, int]                # source severity → weight
    tactics: tuple[str, ...]
    techniques: tuple[str, ...]
    products: tuple[str, ...]
    entities: tuple[str, ...]               # account, ip, ip_internal, host, file_hash, url, process, domain
    details: dict[str, str] = field(default_factory=dict)  # custom details (values with placeholders)
    weight: int = 10
    steps: tuple[Step, ...] = ()


ACTIVE = Step((5, 90), 0.5, status="Active")
CLOSED_FP = Step((180, 1440), 0.15, status="Closed", classification="FalsePositive")
CLOSED_BENIGN = Step((240, 2880), 0.1, status="Closed", classification="BenignPositive")

TEMPLATES: tuple[Template, ...] = (
    Template("impossible_travel", "Impossible travel activity – {user}",
             "Sign-ins of {upn} from {city} ({country}) and from the usual location within an interval "
             "that cannot be travelled.",
             {"High": 6, "Medium": 4}, ("InitialAccess",), ("T1078",), ("Azure AD Identity Protection",),
             ("account", "ip"), {"Location": "countryOrRegion: {country}, city: {city}", "AppDisplayName": "{app}",
                                 "AuthenticationRequirement": "singleFactorAuthentication"},
             weight=12, steps=(ACTIVE, Step((30, 240), 0.2, severity="High"), CLOSED_BENIGN)),
    Template("anonymous_ip", "Sign-in from anonymous IP address – {user}",
             "Sign-in of {upn} from {ip}, an address used by anonymising networks (Tor exit node).",
             {"Medium": 7, "High": 3}, ("InitialAccess",), ("T1078", "T1090.003"),
             ("Azure AD Identity Protection",), ("account", "ip"),
             {"Location": "countryOrRegion: {country}, city: {city}", "AppDisplayName": "{app}"},
             weight=8, steps=(ACTIVE, CLOSED_FP)),
    Template("encoded_powershell", "Encoded PowerShell command executed on {host}",
             "powershell.exe ran with -EncodedCommand under {user} on {host}; the decoded script downloads "
             "content from {url}.",
             {"High": 8, "Medium": 2}, ("Execution", "DefenseEvasion"), ("T1059.001", "T1027"),
             ("Microsoft Defender for Endpoint",), ("account", "host", "process", "url"),
             {"CommandLine": "powershell.exe -nop -w hidden -EncodedCommand SQBFAFgA…", "ParentProcess": "winword.exe"},
             weight=8, steps=(ACTIVE,)),
    Template("brute_force", "Brute force against {host}",
             "{count} failed sign-ins against {host} from {ip} in 10 minutes.",
             {"Medium": 5, "Low": 5}, ("CredentialAccess",), ("T1110",), ("Microsoft Sentinel",),
             ("host", "ip"), {"FailedLogons": "{count}", "TargetAccount": "administrator"},
             weight=10, steps=(ACTIVE, CLOSED_FP)),
    Template("mailbox_forwarding", "Mailbox forwarding rule to external domain – {user}",
             "A rule on the mailbox of {upn} forwards every message to an address at {domain_bad}.",
             {"Medium": 7, "High": 3}, ("Collection", "Exfiltration"), ("T1114.003",),
             ("Microsoft Defender for Office 365",), ("account", "domain"),
             {"ForwardTo": "archive@{domain_bad}", "RuleName": "."}, weight=6, steps=(ACTIVE,)),
    Template("unsigned_binary", "Unsigned binary executed from %TEMP% on {host}",
             "{process} started from the user's temporary folder on {host}; the file is not signed and was "
             "first seen today.",
             {"High": 5, "Medium": 5}, ("Execution",), ("T1204.002",), ("Microsoft Defender for Endpoint",),
             ("account", "host", "file_hash", "process"), {"FolderPath": "C:\\Users\\{user}\\AppData\\Local\\Temp\\"},
             weight=7, steps=(ACTIVE, CLOSED_BENIGN)),
    Template("dns_beaconing", "DNS beaconing to low-reputation domain from {host}",
             "{host} resolves {domain_bad} every 60 seconds with low jitter.",
             {"Medium": 6, "Low": 4}, ("CommandAndControl",), ("T1071.004",), ("Microsoft Sentinel",),
             ("host", "ip_internal", "domain"), {"QueryCount": "{count}", "Domain": "{domain_bad}"},
             weight=6, steps=(ACTIVE, CLOSED_FP)),
    Template("admin_account_created", "Local account created with admin privileges on {host}",
             "A new local account was added to the Administrators group on {host} by {user}.",
             {"Medium": 6, "High": 4}, ("Persistence", "PrivilegeEscalation"), ("T1136.001", "T1098"),
             ("Microsoft Sentinel",), ("account", "host"), {"NewAccount": "svc_backup2"}, weight=5, steps=(ACTIVE,)),
    Template("mass_download", "Mass download from SharePoint Online – {user}",
             "{upn} downloaded {count} files from SharePoint Online in 15 minutes.",
             {"Medium": 6, "Low": 4}, ("Exfiltration",), ("T1567",), ("Microsoft Defender for Cloud Apps",),
             ("account", "ip"), {"FileCount": "{count}", "Site": "/sites/finance"}, weight=6,
             steps=(ACTIVE, CLOSED_BENIGN)),
    Template("ransomware_behavior", "Ransomware behaviour detected on {host}",
             "Mass file renames with a new extension and shadow copy deletion on {host}.",
             {"High": 10}, ("Impact",), ("T1486", "T1490"), ("Microsoft Defender for Endpoint",),
             ("account", "host", "process", "file_hash"), {"Extension": ".lockbit", "FilesRenamed": "{count}"},
             weight=1, steps=(ACTIVE, Step((10, 30), 0.8, severity="High"))),
    Template("audit_policy_change", "Windows audit policy modified on {host}",
             "The audit policy of {host} was changed by {user}.",
             {"Informational": 6, "Low": 4}, ("DefenseEvasion",), ("T1562.002",), ("Microsoft Sentinel",),
             ("account", "host"), {}, weight=6, steps=(CLOSED_BENIGN,)),
    Template("port_scan", "Internal port scan from {ip_internal}",
             "{ip_internal} contacted {count} ports on 40 internal hosts in 5 minutes.",
             {"Low": 7, "Medium": 3}, ("Discovery",), ("T1046",), ("Microsoft Sentinel",),
             ("ip_internal", "host"), {"PortsScanned": "{count}"}, weight=7, steps=(CLOSED_FP,)),
)
BY_KEY = {t.key: t for t in TEMPLATES}

COUNTRIES = (("NL", "Amsterdam"), ("RO", "Bucharest"), ("DE", "Frankfurt"), ("US", "Ashburn"),
             ("BR", "São Paulo"), ("NG", "Lagos"), ("SG", "Singapore"))
APPS = ("Azure Portal", "Office 365 Exchange Online", "Microsoft Teams", "SharePoint Online", "VPN Gateway")
BAD_DOMAINS = ("cdn-update-check.top", "files-share.xyz", "secure-docs-login.com", "telemetry-sync.info")
PROCESSES = ("invoice_viewer.exe", "update_helper.exe", "svchost32.exe", "rundll64.exe")
