"""Language model clients with tool calling: Anthropic Messages, OpenAI Chat Completions (OpenAI, Azure OpenAI,
OpenAI-compatible endpoints such as vLLM or Ollama, and the simulator's emulation).

One internal message format:
  {"role": "system"|"user", "content": str}
  {"role": "assistant", "content": str | None, "tool_calls": [{"id", "name", "arguments": dict}]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
"""

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai.providers import ProviderAccess
from app.core import outbound

TIMEOUT = httpx.Timeout(connect=10, read=120, write=30, pool=10)
ANTHROPIC_URL = "https://api.anthropic.com/v1"
OPENAI_URL = "https://api.openai.com/v1"
# The endpoint a provider kind uses when none is set; the kinds without one need it.
DEFAULT_ENDPOINTS: dict[str, str | None] = {"anthropic": ANTHROPIC_URL, "openai": OPENAI_URL,
                                            "azure_openai": None, "openai_compatible": None}
MODEL_ERROR = re.compile(r"\bmodel\b|deployment", re.IGNORECASE)
# The account has no credit or quota left (Anthropic "credit balance", OpenAI "insufficient_quota").
BILLING_ERROR = re.compile(r"credit balance|insufficient_quota|billing", re.IGNORECASE)
# OpenAI lists every model of the account: keep the ones that answer chat completions.
NOT_CHAT = re.compile(r"embedding|tts|whisper|dall-e|davinci|babbage|moderation|image|audio|realtime|transcribe|"
                      r"search|computer-use", re.IGNORECASE)


class LlmError(Exception):
    def __init__(self, code: str, message: str, status: int | None = None):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass
class Reply:
    text: str | None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0  # every input token, cached ones included
    output_tokens: int = 0
    duration_ms: int = 0
    cached_tokens: int = 0  # input read from the provider's prompt cache (billed at a fraction)
    truncated: bool = False  # the reply stopped at max_tokens: a tool call in it may be cut


def _page_title(text: str) -> str | None:
    """An HTML error page (a proxy's: Cloudflare, nginx) reduced to its title, e.g. "504: Gateway time-out"."""
    if "<html" not in text[:2000].lower():
        return None
    found = re.search(r"<title[^>]*>(.*?)</title>", text, re.IGNORECASE | re.DOTALL)
    title = re.sub(r"\s+", " ", found.group(1)).strip() if found else ""
    return f"HTML page: {title[:200]}" if title else "HTML page"


async def _post(client: httpx.AsyncClient, url: str, body: dict[str, Any], headers: dict[str, str]
                ) -> dict[str, Any] | list[dict[str, Any]]:
    """The reply streamed (server-sent events), so it arrives as the model writes it: no proxy on the way (nginx,
    Caddy, Cloudflare) closes a connection that would otherwise stay silent until a long reply ends, and the read
    timeout counts from the last data received, not from the request. Returns the events, or the JSON body of a
    server that answers without streaming."""
    async with client.stream("POST", url, json=body, headers=headers) as resp:
        if resp.status_code >= 400:
            await resp.aread()
            raise _error(resp)
        if "text/event-stream" not in resp.headers.get("content-type", ""):
            await resp.aread()
            try:
                return resp.json()
            except ValueError as exc:
                raise LlmError("llm_bad_response", "Unexpected response from the model.") from exc
        events: list[dict[str, Any]] = []
        async for line in resp.aiter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                event = json.loads(payload)
            except ValueError:
                continue
            if isinstance(event, dict) and (event.get("type") == "error" or event.get("error") and "choices" not in event):
                err = event.get("error") or {}
                message = err.get("message") if isinstance(err, dict) else str(err)
                raise LlmError("llm_unavailable", f"Stream error: {str(message)[:300]}")
            events.append(event)
        return events


def _error(resp: httpx.Response) -> LlmError:
    code = {401: "llm_auth_failed", 403: "llm_auth_failed", 404: "llm_not_found", 429: "llm_rate_limited"}.get(
        resp.status_code, "llm_unavailable" if resp.status_code >= 500 else "llm_request_rejected")
    try:
        detail = json.dumps(resp.json())[:300]
    except ValueError:
        detail = _page_title(resp.text) or resp.text[:300]
    if BILLING_ERROR.search(detail):
        code = "llm_no_credit"
    elif resp.status_code in (400, 404) and MODEL_ERROR.search(detail):
        code = "llm_model_not_found"
    return LlmError(code, f"HTTP {resp.status_code}: {detail}", resp.status_code)


async def chat(p: ProviderAccess, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
               *, force: str | None = None, max_tokens: int = 2000,
               transport: httpx.AsyncBaseTransport | None = None) -> Reply:
    """One turn of the model. `force`: the name of the tool the model must call (the turn that closes a run)."""
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=outbound.transport(transport)) as client:
            if p.kind == "anthropic":
                reply = await _anthropic(client, p, messages, tools, max_tokens, force)
            else:
                reply = await _openai(client, p, messages, tools, max_tokens, force)
    except httpx.TimeoutException as exc:
        raise LlmError("llm_timeout", "The model did not answer in time.") from exc
    except httpx.HTTPError as exc:
        raise LlmError("llm_unreachable", f"{type(exc).__name__}") from exc
    reply.duration_ms = round((time.perf_counter() - start) * 1000)
    schemas = {t["name"]: t.get("parameters") or {} for t in tools}
    for call in reply.tool_calls:
        call["arguments"] = as_schema(call.get("arguments") or {}, schemas.get(call["name"], {}))
    return reply


def as_schema(value: Any, schema: dict[str, Any]) -> Any:
    """A tool call's arguments in the shape its schema declares. Some models (small local ones especially) send an
    array or an object as text: the JSON text of it (`"[\"Q1\", \"Q2\"]"`) or, for a list, one item per line.
    Read as the schema says, so no caller iterates a string character by character."""
    kind = schema.get("type")
    if kind == "array":
        if isinstance(value, str):
            value = _decoded(value, list)
            if isinstance(value, str):
                value = [line.strip().lstrip("-*•").strip() for line in value.splitlines()]
                value = [line for line in value if line]
        if isinstance(value, list):
            return [as_schema(v, schema.get("items") or {}) for v in value]
        return value
    if kind == "object":
        if isinstance(value, str):
            value = _decoded(value, dict)
        if isinstance(value, dict):
            props = schema.get("properties") or {}
            return {k: as_schema(v, props.get(k) or {}) for k, v in value.items()}
    return value


def _decoded(text: str, kind: type) -> Any:
    """`text` as JSON when it is the JSON of `kind`, else unchanged."""
    try:
        data = json.loads(text)
    except ValueError:
        return text
    return data if isinstance(data, kind) else text


@dataclass
class Model:
    id: str
    label: str
    context_window: int | None = None  # when the provider says it


def _window(m: dict[str, Any]) -> int | None:
    """A model's context window as its listing says it: Anthropic `max_input_tokens`, vLLM and SGLang
    `max_model_len`, some servers `context_length` (as in Mentis)."""
    for k in ("max_input_tokens", "max_model_len", "context_length"):
        v = m.get(k)
        if isinstance(v, int) and not isinstance(v, bool) and v > 0:
            return v
    return None


async def list_models(kind: str, endpoint: str | None, api_key: str | None, api_version: str | None = None,
                      *, transport: httpx.AsyncBaseTransport | None = None) -> list[Model]:
    """The models (Azure: the deployments) the key can call, newest first as the provider lists them."""
    base = (endpoint or DEFAULT_ENDPOINTS.get(kind) or "").rstrip("/")
    if not base:
        raise LlmError("endpoint_required", "The endpoint is required for this provider.")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT, transport=outbound.transport(transport)) as client:
            if kind == "anthropic":
                return await _anthropic_models(client, base, api_key)
            if kind == "azure_openai":
                resp = await client.get(f"{base}/openai/deployments", params={"api-version": "2022-12-01"},
                                        headers={"api-key": api_key or ""})
                if resp.status_code >= 400:
                    raise _error(resp)
                return [Model(d["id"], f"{d['id']} · {d.get('model', '')}".rstrip(" ·"))
                        for d in resp.json().get("data", []) if d.get("id")]
            headers = {"authorization": f"Bearer {api_key}"} if api_key else {}
            resp = await client.get(f"{base}/models", headers=headers)
            if resp.status_code >= 400:
                raise _error(resp)
            listed = {str(m["id"]): _window(m) for m in resp.json().get("data", []) if m.get("id")}
            return [Model(i, i, listed[i]) for i in sorted(listed, reverse=True)
                    if kind != "openai" or not NOT_CHAT.search(i)]
    except httpx.TimeoutException as exc:
        raise LlmError("llm_timeout", "The provider did not answer in time.") from exc
    except httpx.HTTPError as exc:
        raise LlmError("llm_unreachable", f"{type(exc).__name__}") from exc
    except (ValueError, KeyError, AttributeError) as exc:
        raise LlmError("llm_bad_response", "Unexpected model list from the provider.") from exc


async def model_limits(endpoint: str | None, model: str, *,
                       transport: httpx.AsyncBaseTransport | None = None) -> dict[str, Any]:
    """The context window of a model served by Ollama, when the model list does not give it (as in Mentis):
    `/api/show` gives a `num_ctx` set on the model ("ollama"), else the model's maximum ("ollama_max"), which
    Ollama may serve with less (OLLAMA_CONTEXT_LENGTH). Empty when the server does not say it."""
    base = (endpoint or "").rstrip("/")
    base = base[:-3] if base.endswith("/v1") else base
    if not base or not model:
        return {}
    try:
        async with httpx.AsyncClient(timeout=10, transport=outbound.transport(transport)) as client:
            resp = await client.post(f"{base}/api/show", json={"model": model})
        data = resp.json() if resp.status_code == 200 else {}
    except (httpx.HTTPError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    found = re.search(r"(?m)^\s*num_ctx\s+(\d+)", str(data.get("parameters") or ""))
    if found and int(found.group(1)) > 0:
        return {"context_window": int(found.group(1)), "source": "ollama"}
    info = data.get("model_info")
    for k, v in info.items() if isinstance(info, dict) else ():
        if k.endswith(".context_length") and isinstance(v, int) and not isinstance(v, bool) and v > 0:
            return {"context_window": v, "source": "ollama_max"}
    return {}


async def _anthropic_models(client: httpx.AsyncClient, base: str, api_key: str | None) -> list[Model]:
    headers = {"x-api-key": api_key or "", "anthropic-version": "2023-06-01"}
    models: list[Model] = []
    params: dict[str, Any] = {"limit": 100}
    for _ in range(5):  # at most 500 models
        resp = await client.get(f"{base}/models", params=params, headers=headers)
        if resp.status_code >= 400:
            raise _error(resp)
        page = resp.json()
        models += [Model(m["id"], m.get("display_name") or m["id"], _window(m)) for m in page.get("data", [])]
        if not page.get("has_more"):
            break
        params["after_id"] = page.get("last_id")
    return models


# --- OpenAI Chat Completions --------------------------------------------------------------

def _openai_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for m in messages:
        if m["role"] == "assistant":
            msg: dict[str, Any] = {"role": "assistant", "content": m.get("content")}
            if m.get("tool_calls"):
                msg["tool_calls"] = [{"id": c["id"], "type": "function",
                                      "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}}
                                     for c in m["tool_calls"]]
            out.append(msg)
        elif m["role"] == "tool":
            out.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


async def _openai(client: httpx.AsyncClient, p: ProviderAccess, messages, tools, max_tokens,
                  force: str | None = None) -> Reply:
    body: dict[str, Any] = {"messages": _openai_messages(messages), "max_tokens": max_tokens, "temperature": 0.1}
    if p.reasoning != "default":
        # The OpenAI field, also read by Ollama, llama.cpp and vLLM; "none" turns thinking off.
        body["reasoning_effort"] = "none" if p.reasoning == "off" else p.reasoning
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["parameters"]}} for t in tools]
        if force:
            body["tool_choice"] = {"type": "function", "function": {"name": force}}
    headers = {"content-type": "application/json"}
    if p.kind == "azure_openai":
        url = f"{p.endpoint}/openai/deployments/{p.model}/chat/completions?api-version={p.api_version or '2024-10-21'}"
        headers["api-key"] = p.api_key or ""
    else:
        url = f"{(p.endpoint or OPENAI_URL).rstrip('/')}/chat/completions"
        body["model"] = p.model
        if p.api_key:
            headers["authorization"] = f"Bearer {p.api_key}"
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    got = await _post(client, url, body, headers)
    data = _openai_joined(got) if isinstance(got, list) else got
    try:
        choice = data["choices"][0]
        msg = choice["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LlmError("llm_bad_response", "Unexpected response from the model.") from exc
    calls = []
    for c in msg.get("tool_calls") or []:
        try:
            args = json.loads(c["function"].get("arguments") or "{}")
        except ValueError:
            args = {}
        calls.append({"id": c.get("id") or c["function"]["name"], "name": c["function"]["name"], "arguments": args})
    usage = data.get("usage") or {}
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)  # automatic on OpenAI
    return Reply(msg.get("content"), calls, usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0),
                 cached_tokens=cached or 0, truncated=choice.get("finish_reason") == "length")


def _openai_joined(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Streamed chunks joined into the shape of a whole reply: content, tool calls (by index), finish reason, usage."""
    content: list[str] = []
    calls: dict[int, dict[str, Any]] = {}
    finish = None
    usage: dict[str, Any] = {}
    for e in events:
        if e.get("usage"):
            usage = e["usage"]
        for ch in e.get("choices") or []:
            delta = ch.get("delta") or {}
            if delta.get("content"):
                content.append(delta["content"])
            for c in delta.get("tool_calls") or []:
                call = calls.setdefault(c.get("index", len(calls)), {"id": None, "function": {"name": "", "arguments": ""}})
                if c.get("id"):
                    call["id"] = c["id"]
                fn = c.get("function") or {}
                call["function"]["name"] += fn.get("name") or ""
                call["function"]["arguments"] += fn.get("arguments") or ""
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
    if not events:
        return {}
    msg: dict[str, Any] = {"content": "".join(content) or None}
    if calls:
        msg["tool_calls"] = [calls[i] for i in sorted(calls)]
    return {"choices": [{"message": msg, "finish_reason": finish}], "usage": usage}


# --- Anthropic Messages -------------------------------------------------------------------

def _anthropic_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    out: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "system":
            continue
        if m["role"] == "assistant":
            blocks: list[dict[str, Any]] = []
            if m.get("content"):
                blocks.append({"type": "text", "text": m["content"]})
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]}
                       for c in m.get("tool_calls") or []]
            out.append({"role": "assistant", "content": blocks})
        elif m["role"] == "tool":
            block = {"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": m["content"]}
            if out and out[-1]["role"] == "user" and isinstance(out[-1]["content"], list):
                out[-1]["content"].append(block)
            else:
                out.append({"role": "user", "content": [block]})
        else:
            out.append({"role": "user", "content": m["content"]})
    return system, out


CACHE = {"type": "ephemeral"}


def _cache_last(msgs: list[dict[str, Any]]) -> None:
    """Prompt caching: a breakpoint on the last block of the conversation, so the next turn (which sends the same
    conversation plus one exchange) reads it from the cache instead of paying it again."""
    if not msgs:
        return
    last = msgs[-1]
    if isinstance(last["content"], str):
        last["content"] = [{"type": "text", "text": last["content"]}]
    if last["content"]:
        last["content"][-1] = {**last["content"][-1], "cache_control": CACHE}


async def _anthropic(client: httpx.AsyncClient, p: ProviderAccess, messages, tools, max_tokens,
                     force: str | None = None) -> Reply:
    system, msgs = _anthropic_messages(messages)
    # The instructions and the conversation so far are cached: each turn pays in full only what is new.
    body: dict[str, Any] = {"model": p.model, "max_tokens": max_tokens,
                            "system": [{"type": "text", "text": system, "cache_control": CACHE}] if system else [],
                            "messages": msgs, "temperature": 0.1}
    _cache_last(msgs)
    if tools:
        body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                         for t in tools]
        if force:
            body["tool_choice"] = {"type": "tool", "name": force}
    headers = {"x-api-key": p.api_key or "", "anthropic-version": "2023-06-01", "content-type": "application/json"}
    body["stream"] = True
    got = await _post(client, f"{(p.endpoint or ANTHROPIC_URL).rstrip('/')}/messages", body, headers)
    data = _anthropic_joined(got) if isinstance(got, list) else got
    text_parts = [b["text"] for b in data.get("content", []) if b.get("type") == "text"]
    calls = [{"id": b["id"], "name": b["name"], "arguments": b.get("input") or {}}
             for b in data.get("content", []) if b.get("type") == "tool_use"]
    usage = data.get("usage") or {}
    cached = usage.get("cache_read_input_tokens", 0) or 0
    total_in = (usage.get("input_tokens", 0) or 0) + (usage.get("cache_creation_input_tokens", 0) or 0) + cached
    return Reply("\n".join(text_parts) or None, calls, total_in, usage.get("output_tokens", 0), cached_tokens=cached,
                 truncated=data.get("stop_reason") == "max_tokens")


def _anthropic_joined(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Streamed events joined into the shape of a whole message: content blocks, stop reason, usage."""
    blocks: dict[int, dict[str, Any]] = {}
    partial: dict[int, list[str]] = {}
    usage: dict[str, Any] = {}
    stop = None
    for e in events:
        kind = e.get("type")
        if kind == "message_start":
            usage.update((e.get("message") or {}).get("usage") or {})
        elif kind == "content_block_start":
            blocks[e["index"]] = dict(e.get("content_block") or {})
            if blocks[e["index"]].get("type") == "text":
                blocks[e["index"]]["text"] = blocks[e["index"]].get("text") or ""
        elif kind == "content_block_delta":
            delta = e.get("delta") or {}
            if delta.get("type") == "text_delta":
                blocks.setdefault(e["index"], {"type": "text", "text": ""})["text"] += delta.get("text", "")
            elif delta.get("type") == "input_json_delta":
                partial.setdefault(e["index"], []).append(delta.get("partial_json", ""))
        elif kind == "message_delta":
            stop = (e.get("delta") or {}).get("stop_reason") or stop
            usage.update({k: v for k, v in (e.get("usage") or {}).items() if v is not None})
    for i, parts in partial.items():
        try:
            blocks[i]["input"] = json.loads("".join(parts) or "{}")
        except (ValueError, KeyError):
            blocks.setdefault(i, {})["input"] = {}
    return {"content": [blocks[i] for i in sorted(blocks)], "usage": usage, "stop_reason": stop}

