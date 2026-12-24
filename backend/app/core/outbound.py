"""Outbound HTTP to addresses an administrator typed (language model servers, Mentis, a SIEM's REST address).

Every request goes through `GuardedTransport`: the host is resolved once, every address it resolves to is checked
and the connection goes to the checked address (with the right Host header and TLS name), so DNS rebinding cannot
swap it afterwards. Refused whatever the settings: loopback, link-local (cloud metadata), multicast, reserved
addresses and Nexum's own services, found by their `nexum-*` aliases in docker-compose.yml (the same rule as the
integrations' client, `app.integrations.http`). Private
networks stay allowed here: self-hosted models (Ollama, vLLM) and on-premise SIEMs live there. Redirects are never
followed by the clients built here.
"""

import asyncio
import ipaddress

import httpx

from app.integrations import http as guard


class DestinationRefused(httpx.ConnectError):
    """The address points where Nexum never sends a request."""


class GuardedTransport(httpx.AsyncBaseTransport):
    def __init__(self, inner: httpx.AsyncBaseTransport | None = None, *, allow_private: bool = True):
        self._inner = inner or httpx.AsyncHTTPTransport()
        self._allow_private = allow_private

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        port = request.url.port or (443 if request.url.scheme == "https" else 80)
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            ips = await asyncio.to_thread(guard._resolve, host, port)  # noqa: SLF001 - the shared resolver
        if not ips:
            raise DestinationRefused(f"{host} does not resolve", request=request)
        for ip in ips:
            problem = guard.destination_problem(ip, self._allow_private)
            if problem:
                raise DestinationRefused(f"{host} points to {problem}", request=request)
        if ips[0] != host:
            request.url = request.url.copy_with(host=ips[0])
            if request.url.scheme == "https":
                request.extensions = {**request.extensions, "sni_hostname": host}
        return await self._inner.handle_async_request(request)

    async def aclose(self) -> None:
        await self._inner.aclose()


def valid_address(url: str) -> bool:
    """An http(s) address a request can be sent to: a host, a port that is a number, no character a URL cannot have."""
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, UnicodeError):
        return False
    return parsed.scheme in ("https", "http") and bool(parsed.host)


def transport(given: httpx.AsyncBaseTransport | None) -> httpx.AsyncBaseTransport:
    """The transport for an outbound client: tests pass their own (mock) transport, production gets the guard."""
    return given if given is not None else GuardedTransport()
