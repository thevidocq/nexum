"""Pseudonymization of internal entities before a request leaves for an external language model.

Users, hosts and internal IP addresses are replaced by stable placeholders (user-1, host-2, ip-1) in every
string sent; the placeholders are put back in the model's answer before anyone reads it. Public IP
addresses, domains, hashes and MITRE identifiers are kept: they carry the threat intelligence.
"""

import ipaddress
import re
from typing import Any

KINDS = {"account": "user", "mailbox": "user", "host": "host", "ip": "ip"}


def _is_internal_ip(value: str) -> bool:
    try:
        ip = ipaddress.ip_address(value.strip())
    except ValueError:
        return False
    return ip.is_private or ip.is_loopback or ip.is_link_local


class Pseudonymizer:
    def __init__(self, enabled: bool):
        self.enabled = enabled
        self.forward: dict[str, str] = {}
        self.back: dict[str, str] = {}
        self._counts: dict[str, int] = {}
        self._pattern: re.Pattern[str] | None = None

    def register(self, entity_type: str, value: str) -> None:
        if not self.enabled or not value:
            return
        kind = KINDS.get(entity_type)
        if kind is None or (kind == "ip" and not _is_internal_ip(value)):
            return
        variants = {value}
        if kind == "user" and "@" in value:
            variants.add(value.split("@", 1)[0])  # the account name alone appears in descriptions too
        if kind == "host" and "." in value:
            variants.add(value.split(".", 1)[0])
        key = value.lower()
        if key not in self.forward:
            self._counts[kind] = self._counts.get(kind, 0) + 1
            placeholder = f"{kind}-{self._counts[kind]}"
            self.back[placeholder] = value
            for v in variants:
                if len(v) >= 3:
                    self.forward.setdefault(v.lower(), placeholder)
            self._pattern = None

    def _regex(self) -> re.Pattern[str] | None:
        if not self.forward:
            return None
        if self._pattern is None:
            alts = sorted(self.forward, key=len, reverse=True)
            self._pattern = re.compile(r"(?<![\w.-])(" + "|".join(re.escape(a) for a in alts) + r")(?![\w-])", re.IGNORECASE)
        return self._pattern

    def apply(self, obj: Any) -> Any:
        """Replace registered values in every string of obj (str, list, dict)."""
        rx = self._regex() if self.enabled else None
        if rx is None:
            return obj
        if isinstance(obj, str):
            return rx.sub(lambda m: self.forward[m.group(1).lower()], obj)
        if isinstance(obj, list):
            return [self.apply(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.apply(v) for k, v in obj.items()}
        return obj

    def restore(self, obj: Any) -> Any:
        if not self.back:
            return obj
        if isinstance(obj, str):
            return re.sub(r"\b(user|host|ip)-(\d+)\b", lambda m: self.back.get(m.group(0), m.group(0)), obj)
        if isinstance(obj, list):
            return [self.restore(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.restore(v) for k, v in obj.items()}
        return obj
