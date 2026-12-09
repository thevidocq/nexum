"""What the investigation should verify for each category of alarm: guidance for the model's queries, not the
queries themselves (the model writes them on the source's real schema, in its query language).

The organization's own instructions (AI settings, `investigation.instructions`) and procedures (Mentis, in the
classification) come on top of these.
"""

GUIDANCE: dict[str, list[str]] = {
    "identity_access": [
        "Sign-in history of the account in the days before and after: results, source addresses, countries, "
        "applications, MFA used or not.",
        "Other accounts signing in from the same addresses.",
        "What the account changed after the suspicious sign-in: mailbox rules and forwarding, MFA methods, "
        "application consents, role assignments.",
    ],
    "phishing_email": [
        "Who else received the message (sender, subject, links, attachments) and who opened or clicked.",
        "Sign-ins and mailbox activity of the recipients after delivery.",
        "Whether the sender or the links appear elsewhere in the organization's logs.",
    ],
    "malware_execution": [
        "The process chain on the host: parent, command line, user, file origin, hash.",
        "Whether the same file or hash ran on other devices.",
        "What the process did next: network connections, files written, persistence, logons.",
    ],
    "ransomware_impact": [
        "File activity on the host: mass renames, new extensions, deletions, shadow copy removal.",
        "The account that ran it and its logons on other hosts in the same period.",
        "Whether the same pattern started on other devices (spread).",
    ],
    "lateral_movement": [
        "Logons of the account across hosts: types (network, remote interactive), sources, failures.",
        "Remote execution tools and services created on the target hosts.",
        "The first host involved and how the account got there.",
    ],
    "exfiltration": [
        "Volume and destinations of outbound data from the account or host, compared with its usual activity.",
        "File access and downloads before the transfer; mailbox forwarding and external sharing.",
        "Whether the destinations are known to the organization.",
    ],
    "network_threat": [
        "Traffic of the source address: destinations, ports, volume, time pattern.",
        "Hosts that talked to the same external address or domain.",
        "Whether the source is internal, a known scanner or an asset of the organization.",
    ],
    "policy_violation": [
        "What exactly was done, by whom, from where, and whether it was authorised or recurring.",
        "Similar events of the same account in the recent past.",
    ],
}
GENERAL = [
    "Activity of the alarm's entities (accounts, hosts, addresses) before and after the alarm.",
    "Whether the same entities appear in other alarms or events.",
]


def for_category(category: str) -> list[str]:
    return GUIDANCE.get(category, GENERAL)
