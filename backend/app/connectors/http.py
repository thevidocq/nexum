"""HTTP for connectors: timeouts, retries with exponential backoff and jitter, Retry-After, error recording.

Every failed exchange is reported to `on_error` (the runner writes it to `connector_errors`) and counted.
Errors are normalised to the codes of docs/LOGGING.md: auth_failed, permission_denied, not_found,
rate_limited, timeout, server_error, conflict, invalid_response, network (not_supported: the connector has no such
operation).
"""

import asyncio
import random
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.core import outbound

RETRYABLE = {"rate_limited", "timeout", "server_error", "network"}
MAX_RETRY_AFTER = 300


# What a plugin's code raises on content of a shape it does not know (a number where a text is expected).
ODD_CONTENT = (ArithmeticError, AttributeError, LookupError, TypeError, ValueError)


class ConnectorError(Exception):
    def __init__(self, code: str, message: str, *, http_status: int | None = None, vendor_code: str | None = None,
                 endpoint: str | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.vendor_code = vendor_code
        self.endpoint = endpoint

    @property
    def retryable(self) -> bool:
        return self.code in RETRYABLE


@dataclass
class HttpStats:
    calls: int = 0
    rate_limited: int = 0
    retries: int = 0


@dataclass
class ErrorReport:
    operation: str
    endpoint: str | None
    http_status: int | None
    vendor_code: str | None
    error_code: str
    attempt: int
    will_retry: bool
    message: str


def odd_content(exc: Exception) -> ConnectorError:
    return ConnectorError("invalid_response", f"the source answered with unexpected content ({type(exc).__name__})")


def classify(status: int) -> str:
    if status == 401:
        return "auth_failed"
    if status == 403:
        return "permission_denied"
    if status == 404:
        return "not_found"
    if status == 429:
        return "rate_limited"
    if status in (409, 412):
        return "conflict"
    if status >= 500:
        return "server_error"
    return "invalid_response"


def _endpoint(url: str) -> str:
    """Path only: query strings can carry tokens and are never recorded."""
    return httpx.URL(url).copy_with(query=None, fragment=None).path[:300]


def _vendor_message(resp: httpx.Response) -> str | None:
    """The source's own explanation of a refused request (error.message and its inner errors), bounded."""
    try:
        body = resp.json()
    except ValueError:
        return None
    err = body.get("error") if isinstance(body, dict) else None
    parts: list[str] = []
    while isinstance(err, dict) and len(parts) < 4:
        if err.get("message"):
            parts.append(str(err["message"]))
        err = err.get("innererror") or err.get("innerError")
    # Splunk: {"messages": [{"type": "FATAL", "text": "..."}]}
    for m in (body.get("messages") or [])[:4] if isinstance(body, dict) and isinstance(body.get("messages"), list) else []:
        if isinstance(m, dict) and m.get("text"):
            parts.append(str(m["text"]))
    return " ".join(parts)[:500] or None


def _vendor_code(resp: httpx.Response) -> str | None:
    try:
        body = resp.json()
    except ValueError:
        return None
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return str(err.get("code") or "")[:100] or None
    if isinstance(err, str):
        return err[:100]
    return None


@dataclass
class SourceHttp:
    client: httpx.AsyncClient
    on_error: Callable[[ErrorReport], Awaitable[None]] | None = None
    max_attempts: int = 4
    base_backoff: float = 1.0
    stats: HttpStats = field(default_factory=HttpStats)
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep

    async def request(self, method: str, url: str, *, operation: str, once: bool = False, **kwargs: Any) -> httpx.Response:
        """`once`: a write that adds something each time it arrives (a comment). After a timeout or a server error the
        source may have done it: it is not sent again here, but by the outbox, which first looks for what is there."""
        attempt = 0
        while True:
            attempt += 1
            self.stats.calls += 1
            wait: float | None = None
            try:
                resp = await self.client.request(method, url, **kwargs)
            except httpx.TimeoutException as exc:
                err = ConnectorError("timeout", f"{operation}: timed out", endpoint=_endpoint(url))
                cause: Exception = exc
            except httpx.TransportError as exc:
                err = ConnectorError("network", f"{operation}: {type(exc).__name__}", endpoint=_endpoint(url))
                cause = exc
            except (UnicodeError, OverflowError, httpx.InvalidURL) as exc:
                # A character no header or host name can hold (a token pasted with "…"), a port that does not exist.
                err = ConnectorError("configuration", f"{operation}: the address or the credentials hold a character or "
                                     "a port that cannot be used: enter them again")
                cause = exc
            else:
                if resp.status_code < 400:
                    return resp
                code = classify(resp.status_code)
                # A request the source cannot run says why (a query's syntax, an unknown column): the agent needs it.
                why = _vendor_message(resp) if code == "invalid_response" else None
                err = ConnectorError(code, f"{operation}: HTTP {resp.status_code}" + (f": {why}" if why else ""),
                                     http_status=resp.status_code,
                                     vendor_code=_vendor_code(resp), endpoint=_endpoint(url))
                cause = err
                if code == "rate_limited":
                    self.stats.rate_limited += 1
                    wait = _retry_after(resp)
            will_retry = err.retryable and attempt < self.max_attempts and (not once or err.code == "rate_limited")
            if self.on_error is not None:
                await self.on_error(ErrorReport(operation, err.endpoint, err.http_status, err.vendor_code, err.code,
                                                attempt, will_retry, err.message))
            if not will_retry:
                raise err from cause
            self.stats.retries += 1
            if wait is None:
                wait = self.base_backoff * (2 ** (attempt - 1)) * (0.5 + random.random())  # noqa: S311 - jitter
            await self.sleep(min(wait, MAX_RETRY_AFTER))

    async def get_json(self, url: str, *, operation: str, **kwargs: Any) -> Any:
        return _json(await self.request("GET", url, operation=operation, **kwargs), operation, url)

    async def post_json(self, url: str, *, operation: str, **kwargs: Any) -> Any:
        return _json(await self.request("POST", url, operation=operation, **kwargs), operation, url)

    async def put_json(self, url: str, *, operation: str, **kwargs: Any) -> Any:
        return _json(await self.request("PUT", url, operation=operation, **kwargs), operation, url)


def _retry_after(resp: httpx.Response) -> float | None:
    value = resp.headers.get("retry-after")
    if value and value.strip().isdigit():
        return float(value)
    return None


# What JSON may hold and PostgreSQL stores in no text: the null character and halves of a surrogate pair. Log content
# is written by attackers: one such character must not stop the import, nor a query's rows from being kept.
_UNSTORABLE = re.compile("[\x00\ud800-\udfff]")
_MAYBE_UNSTORABLE = re.compile(rb"\\u0000|\\u[dD][89a-fA-F]")


def storable(value: Any) -> Any:
    """The same data with those characters replaced by U+FFFD, in keys and values."""
    if isinstance(value, str):
        return _UNSTORABLE.sub("\ufffd", value)
    if isinstance(value, dict):
        return {storable(k): storable(v) for k, v in value.items()}
    if isinstance(value, list):
        return [storable(v) for v in value]
    return value


def _json(resp: httpx.Response, operation: str, url: str) -> Any:
    try:
        body = resp.json()
        return storable(body) if _MAYBE_UNSTORABLE.search(resp.content) else body
    except ValueError as exc:
        raise ConnectorError("invalid_response", f"{operation}: response is not JSON", http_status=resp.status_code,
                             endpoint=_endpoint(url)) from exc


def new_client(transport: httpx.AsyncBaseTransport | None = None) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0), transport=outbound.transport(transport),
                             headers={"User-Agent": "Nexum"}, follow_redirects=False)
