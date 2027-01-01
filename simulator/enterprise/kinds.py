"""The kinds of alarm the activities raise, beside those of `simulator/templates.py`."""

from dataclasses import replace

from simulator.templates import BY_KEY, Template

ENDPOINT, SENTINEL, MAIL = "Microsoft Defender for Endpoint", "Microsoft Sentinel", "Microsoft Defender for Office 365"
IDENTITY, CLOUD = "Azure AD Identity Protection", "Microsoft Defender for Cloud Apps"


def _kind(
    key: str,
    title: str,
    description: str,
    tactics: tuple[str, ...],
    techniques: tuple[str, ...],
    product: str,
    entities: tuple[str, ...],
    details: dict[str, str] | None = None,
) -> Template:
    return Template(key, title, description, {"Medium": 1}, tactics, techniques, (product,), entities, details or {})


TRAVEL, ANONYMOUS = BY_KEY["impossible_travel"], BY_KEY["anonymous_ip"]
POWERSHELL, UNSIGNED = BY_KEY["encoded_powershell"], BY_KEY["unsigned_binary"]
BRUTE_FORCE, FORWARDING = BY_KEY["brute_force"], BY_KEY["mailbox_forwarding"]
DOWNLOAD, AUDIT = BY_KEY["mass_download"], BY_KEY["audit_policy_change"]
RANSOMWARE, SCAN = BY_KEY["ransomware_behavior"], BY_KEY["port_scan"]
NEW_ADMIN = BY_KEY["admin_account_created"]
BEACON = replace(
    BY_KEY["dns_beaconing"],
    title="Regular DNS queries to an uncommon domain from {host}",
    description="{host} resolves {domain_bad} at regular intervals; the domain is uncommon in the organization.",
)
PHISHING_CLICK = _kind(
    "phishing_click",
    "User clicked a suspicious link – {user}",
    "{upn} opened {url} from an e-mail; the page was classified as suspicious after the delivery.",
    ("InitialAccess",),
    ("T1566.002",),
    MAIL,
    ("account", "url"),
    {"Url": "{url}"},
)
SPRAY = _kind(
    "password_spray",
    "Password spray against {count} accounts from {ip}",
    "{ip} tried one or two passwords on {count} accounts in an hour.",
    ("CredentialAccess",),
    ("T1110.003",),
    IDENTITY,
    ("ip",),
    {"Accounts": "{count}"},
)
SIGNIN_AFTER_SPRAY = _kind(
    "spray_success",
    "Successful sign-in from an address seen in a password spray – {user}",
    "{upn} signed in from {ip}, an address that had failed on other accounts shortly before.",
    ("InitialAccess",),
    ("T1078",),
    IDENTITY,
    ("account", "ip"),
    {"Location": "countryOrRegion: {country}, city: {city}", "AppDisplayName": "{app}"},
)
CONSENT = _kind(
    "app_consent",
    "Consent to an application with access to the mail – {user}",
    "{upn} granted {app} permission to read and send mail.",
    ("Persistence", "CredentialAccess"),
    ("T1528",),
    CLOUD,
    ("account", "ip"),
    {"Application": "{app}"},
)
ROLE_ADDED = _kind(
    "role_added",
    "Privileged role assigned – {user}",
    "{upn} assigned the role {app} to an account.",
    ("PrivilegeEscalation",),
    ("T1098.003",),
    SENTINEL,
    ("account", "ip"),
    {"Role": "{app}"},
)
CREDENTIALS = _kind(
    "credential_dump",
    "Access to the memory of LSASS on {host}",
    "{process} read the memory of lsass.exe on {host} under {user}.",
    ("CredentialAccess",),
    ("T1003.001",),
    ENDPOINT,
    ("account", "host", "process", "file_hash"),
    {"CommandLine": "{process}"},
)
REMOTE_SERVICE = _kind(
    "remote_service",
    "Service installed remotely on {host}",
    "A service was created on {host} from {ip_internal} with the account {user}.",
    ("LateralMovement", "Execution"),
    ("T1021.002", "T1569.002"),
    ENDPOINT,
    ("account", "host", "ip_internal"),
    {"Service": "{process}"},
)
REMOTE_ACCESS = _kind(
    "supplier_access",
    "Remote access outside the usual hours – {user}",
    "{user} opened a remote session on {host} from {ip} at an unusual hour.",
    ("InitialAccess",),
    ("T1133",),
    SENTINEL,
    ("account", "host", "ip"),
    {"Location": "countryOrRegion: {country}, city: {city}"},
)
UPLOAD = _kind(
    "cloud_upload",
    "Large upload to an external storage service from {host}",
    "{host} sent {count} MB to {domain_bad} in less than an hour.",
    ("Exfiltration",),
    ("T1567.002",),
    SENTINEL,
    ("account", "host", "domain"),
    {"Megabytes": "{count}"},
)
LOG_CLEARED = _kind(
    "log_cleared",
    "Security log cleared on {host}",
    "The Windows security log of {host} was cleared by {user}.",
    ("DefenseEvasion",),
    ("T1070.001",),
    SENTINEL,
    ("account", "host"),
)
REMOVABLE = _kind(
    "removable_media",
    "Program run from a removable drive on {host}",
    "{process} was started from a USB drive on {host} by {user}.",
    ("InitialAccess", "Execution"),
    ("T1091",),
    ENDPOINT,
    ("account", "host", "process", "file_hash"),
)
