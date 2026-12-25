"""What surrounds a suspicious sign-in, so that an investigation can decide: an attacker's moves in the mailbox and on the
account after it, or the user's own VPN and device, seen from the same address on the days before."""

from datetime import datetime, timedelta
from typing import Any

from simulator import truth

Row = dict[str, Any]
CHANGES = "AuditLogs"
SCHEMAS: dict[str, list[tuple[str, str]]] = {
    CHANGES: [("TimeGenerated", "datetime"), ("OperationName", "string"), ("Category", "string"), ("Result", "string"),
              ("InitiatedBy", "string"), ("TargetResources", "string"), ("IPAddress", "string"),
              ("AdditionalDetails", "string")],
}
UNKNOWN_DEVICE = "unregistered device, Firefox on Linux"
KEYS = ("impossible_travel", "anonymous_ip")


def known_device(user: str) -> str:
    return f"LAP-{user.replace('.', '-').upper()} (registered, compliant), Edge on Windows 11"


def signin(t: datetime, v: dict[str, str], what: str, app: str, mfa: str) -> Row:
    return {"TimeGenerated": t, "UserPrincipalName": v["upn"], "IPAddress": v["ip"], "Location": v["country"],
            "City": v["city"], "AppDisplayName": app, "ResultType": "0", "AuthenticationRequirement": mfa,
            "DeviceDetail": known_device(v["user"]) if what == truth.AUTHORIZED else UNKNOWN_DEVICE}


def around(t0: datetime, v: dict[str, str], what: str) -> dict[str, list[Row]]:
    """`t0`: the suspicious sign-in."""
    if what == truth.AUTHORIZED:  # the VPN of the organization leaves from there: with MFA first, as on other days
        before = [t0 - timedelta(days=d, minutes=2) for d in range(4)]
        return {"SigninLogs": [signin(t, v, what, "VPN Gateway", "multiFactorAuthentication") for t in before]}

    def mailbox(minutes: int, operation: str, parameters: str) -> Row:
        return {"TimeGenerated": t0 + timedelta(minutes=minutes), "UserId": v["upn"], "Operation": operation,
                "ClientIP": v["ip"], "Parameters": parameters, "OfficeWorkload": "Exchange"}
    return {
        "OfficeActivity": [mailbox(2, "MailItemsAccessed", "Folder=Inbox; Items=412"),
                           mailbox(6, "New-InboxRule", f"Name=.; ForwardTo=archive@{v['domain_bad']}; DeleteMessage=True")],
        CHANGES: [{"TimeGenerated": t0 + timedelta(minutes=4), "OperationName": "User registered security info",
                   "Category": "UserManagement", "Result": "success", "InitiatedBy": v["upn"], "TargetResources": v["upn"],
                   "IPAddress": v["ip"], "AdditionalDetails": "Method=Authenticator app; Phone=new device"}],
    }
