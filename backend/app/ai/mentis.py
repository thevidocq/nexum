"""Client of the Mentis public API (Mentis 0.11 or later, `/api/v1`, API key with the permission *Ask questions*).

A Mentis *customer* holds an organization's knowledge base (procedures, assets, tickets, integrations);
an organization in Nexum is mapped to one Mentis customer. Calls used:
  GET  /api/v1/me                                   the key and the customers it reaches
  GET  /api/v1/customers                            the customers it reaches
  POST /api/v1/chats  (Prefer: respond-async)       a question on one customer -> 202, pending answer
  GET  /api/v1/chats/{chat}/messages/{message}      poll the answer until status is not "pending"
An answer: status (ok | not_found | declined | error), content (Markdown with [n] marks), citations.
"""

import asyncio
import time
from typing import Any

import httpx

from app.ai.llm import NOT_SENDABLE, LlmError
from app.core import outbound
from app.core.storable import storable

TIMEOUT = httpx.Timeout(connect=10, read=60, write=30, pool=10)
POLL_EVERY = 2.0
PASSAGE_CHARS = 4000  # of a cited passage (a Mentis passage is about 1,500)
DEFAULT_WAIT_S = 600.0  # the setting "mentis.answer_minutes" (10) when none is given


def _api(url: str) -> str:
    url = url.rstrip("/")
    return url if url.endswith("/api/v1") else f"{url}/api/v1"


def _raise_for(resp: httpx.Response) -> None:
    if resp.status_code == 401:
        raise LlmError("mentis_auth_failed", "Mentis refused the API key.", 401)
    if resp.status_code == 403:
        raise LlmError("mentis_forbidden", "The Mentis API key lacks the permission to ask questions.", 403)
    if resp.status_code == 404:
        raise LlmError("mentis_not_found", "Mentis customer not found for this key, or Mentis older than 0.11.", 404)
    if resp.status_code == 429:
        raise LlmError("mentis_rate_limited", "Mentis rate limit reached.", 429)
    if resp.status_code >= 400:
        raise LlmError("mentis_unavailable" if resp.status_code >= 500 else "mentis_error",
                       f"HTTP {resp.status_code}", resp.status_code)


async def _call(method: str, url: str, key: str | None, transport: httpx.AsyncBaseTransport | None,
                **kw: Any) -> Any:
    headers = {"authorization": f"Bearer {key or ''}", **kw.pop("headers", {})}
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=outbound.transport(transport)) as client:
            resp = await client.request(method, url, headers=headers, **kw)
    except httpx.TimeoutException as exc:
        raise LlmError("mentis_timeout", "Mentis did not answer in time.") from exc
    except (httpx.HTTPError, *NOT_SENDABLE) as exc:
        raise LlmError("mentis_unreachable", type(exc).__name__) from exc
    _raise_for(resp)
    try:
        return resp.json()
    except ValueError as exc:
        raise LlmError("mentis_bad_response", "Unexpected response from Mentis.") from exc


async def me(url: str, key: str | None, transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    data = await _call("GET", f"{_api(url)}/me", key, transport)
    if not isinstance(data, dict):
        raise LlmError("mentis_bad_response", "Unexpected response from Mentis.")
    return data


async def customers(url: str, key: str | None, transport: httpx.AsyncBaseTransport | None = None) -> list[dict[str, Any]]:
    """The Mentis customers the key reaches (the General Knowledge Base excluded)."""
    data = await _call("GET", f"{_api(url)}/customers", key, transport)
    if not isinstance(data, list):
        return []
    return [{"id": str(c["id"]), "name": c["name"]} for c in data if isinstance(c, dict) and not c.get("is_general")]


def _answer(given: Any) -> dict[str, Any]:
    """An answer as the API gives it, or `mentis_bad_response`: the investigation goes on without it."""
    if not isinstance(given, dict) or not isinstance(given.get("content") or "", str) \
            or (given.get("status") == "pending" and not given.get("id")):
        raise LlmError("mentis_bad_response", "Unexpected response from Mentis.")
    return given


async def ask(url: str, key: str | None, customer_id: str | None, question: str,
              transport: httpx.AsyncBaseTransport | None = None, wait_s: float = DEFAULT_WAIT_S) -> tuple[dict[str, Any], int]:
    """Ask one question on one Mentis customer and wait for the answer, at most `wait_s` seconds (the
    setting *Wait for an answer*). Returns (answer, duration in ms)."""
    if not customer_id:
        raise LlmError("mentis_no_knowledge_base", "The organization has no Mentis customer mapped.")
    start = time.perf_counter()
    base = _api(url)
    exchange = await _call("POST", f"{base}/chats", key, transport,
                           json={"customer_id": customer_id, "question": question[:4000], "use_general": True},
                           headers={"prefer": "respond-async"})
    try:
        chat_id, answer = exchange["chat"]["id"], exchange["answer"]
    except (KeyError, TypeError) as exc:
        raise LlmError("mentis_bad_response", "Unexpected response from Mentis.") from exc
    answer = _answer(answer)
    while answer.get("status") == "pending":
        if time.perf_counter() - start > wait_s:
            raise LlmError("mentis_timeout", "Mentis did not answer in time.")
        await asyncio.sleep(POLL_EVERY)
        answer = _answer(await _call("GET", f"{base}/chats/{chat_id}/messages/{answer['id']}", key, transport))
    ms = round((time.perf_counter() - start) * 1000)
    if answer.get("status") == "error":
        # Mentis says why in the answer ("The answer could not be generated: <reason>"): kept for the trace.
        raise LlmError("mentis_answer_failed", str(answer.get("content") or "Mentis could not answer.")[:300])
    cites = [{"n": c.get("n"), "document": c.get("document") or c.get("integration"), "page": c.get("page"),
              "version": c.get("version"), "heading": c.get("heading"), "text": str(c.get("text") or "")[:PASSAGE_CHARS]}
             for c in answer.get("citations") or [] if isinstance(c, dict)]
    return storable({"status": answer.get("status"), "content": answer.get("content") or "", "citations": cites}), ms
