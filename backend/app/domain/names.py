"""What a name on a network is: public, or one that has a meaning only inside an organization."""

import ipaddress
from pathlib import Path

# The top-level domains in use, from the Public Suffix List.
PUBLIC_ENDINGS = frozenset((Path(__file__).parent / "tlds.txt").read_text(encoding="ascii").split())
# The endings of internal and reserved names.
INTERNAL_ENDINGS = frozenset({
    "local", "localdomain", "lan", "corp", "internal", "intranet", "home", "private", "domain", "ad", "onion", "arpa",
    "test", "example", "invalid", "localhost"})


def is_public(host: str) -> bool:
    """An address routed on the Internet, or a full name under a public ending."""
    host = host.strip().strip("[]").rstrip(".").lower()
    try:
        ip = ipaddress.ip_address(host.split("%")[0])
    except ValueError:
        ending = host.rpartition(".")
        public = ending[2] in PUBLIC_ENDINGS or ending[2].startswith("xn--")
        return bool(ending[0]) and public and ending[2] not in INTERNAL_ENDINGS
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast
