"""What may be sent to a service outside the organization (threat intelligence such as VirusTotal): public indicators only.
Checked here, before the call: the instructions of the agent say it too, but a text is not a control.

An internal name under a public domain (`server01.company.com`) cannot be told from a public one: it passes."""

import re
from urllib.parse import urlsplit, urlunsplit

from app.domain.names import is_public

_URL = re.compile(r"[a-z][a-z0-9+.-]*://", re.IGNORECASE)
_HASH = re.compile(r"[0-9a-f]{32}|[0-9a-f]{40}|[0-9a-f]{64}|[0-9a-f]{128}", re.IGNORECASE)


def shortened(asked: dict[str, str], sent: dict[str, str]) -> str:
    """Said with the results when a URL went without a part: they are of another address than the one asked about."""
    urls = [sent[k] for k in sent if sent[k] != asked.get(k)]
    return (f"Asked without the URL's query, user name and fragment: the answer is about {', '.join(urls)}, not about the "
            "whole address.") if urls else ""


class NotPublic(ValueError):
    """The value has a meaning only inside the organization."""


def only_public(args: dict[str, str]) -> dict[str, str]:
    """The arguments as they may be sent. A URL goes without its user name, its query and its fragment (they hold tokens
    and people's addresses). Raises NotPublic."""
    return {name: _public(value) for name, value in args.items()}


def _public(value: str) -> str:
    if _HASH.fullmatch(value):
        return value
    if _URL.match(value):
        try:
            u = urlsplit(value)
            host, port = u.hostname or "", u.port
        except ValueError:
            raise NotPublic(value) from None
        if not is_public(host):
            raise NotPublic(value)
        netloc = (f"[{host}]" if ":" in host else host) + (f":{port}" if port else "")
        return urlunsplit((u.scheme, netloc, u.path, "", ""))
    if not is_public(value):
        raise NotPublic(value)
    return value
