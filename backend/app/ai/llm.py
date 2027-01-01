"""Language model clients with tool calling: Anthropic Messages, OpenAI Chat Completions (OpenAI, Mistral, Azure OpenAI,
OpenAI-compatible endpoints such as vLLM or Ollama, and the simulator's emulation).

One internal message format:
  {"role": "system"|"user", "content": str}
  {"role": "assistant", "content": str | None, "tool_calls": [{"id", "name", "arguments": dict}]}
  {"role": "tool", "tool_call_id": str, "name": str, "content": str}
An assistant message can also carry `blocks`: the reply as Anthropic gave it, with the model's reasoning, which goes back
unchanged (Reply.message). What a model does not accept is learned from its refusals (app/ai/adapt.py).
"""

import contextlib
import copy
import json
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.ai import adapt, mistral
from app.ai.providers import ProviderAccess
from app.ai.tool_args import as_schema
from app.core import outbound
from app.core.storable import storable

CHARS_PER_TOKEN = 4  # of a reply, when the provider does not count its reasoning apart
TIMEOUT = httpx.Timeout(connect=10, read=120, write=30, pool=10)
# How long a model may send nothing before its turn is given up: at the first try, and at each one after a silence.
SILENCE_S = (120.0, 240.0, 300.0)
# Not among httpx's own errors: an address that is not one, a key with characters a header cannot have.
NOT_SENDABLE = (httpx.InvalidURL, UnicodeEncodeError)
ANTHROPIC_URL = "https://api.anthropic.com/v1"
OPENAI_URL = "https://api.openai.com/v1"
# The endpoint a provider kind uses when none is set; the kinds without one need it.
DEFAULT_ENDPOINTS: dict[str, str | None] = {"anthropic": ANTHROPIC_URL, "openai": OPENAI_URL,
                                            "mistral": mistral.URL,
                                            "azure_openai": None, "openai_compatible": None}
MODEL = re.compile(r"\bmodel\b|deployment", re.IGNORECASE)
# The model (Azure: the deployment) does not exist for this key. A refusal of something else names the model too ("this
# model's maximum context length is…", "not supported with this model").
MODEL_ERROR = re.compile(r"(?:\bmodel\b|deployment).{0,200}(?:not found|not exist|not a valid|not available|no access|invalid)"
                         r"|(?:invalid|unknown|no such|not found).{0,30}(?:\bmodel\b|deployment)|model_not_found",
                         re.IGNORECASE | re.DOTALL)
CONTEXT_ERROR = re.compile(r"context.{0,3}length|context window|prompt is too long|prompt contains \d+ tokens", re.IGNORECASE)
# The account has no credit or quota left (Anthropic "credit balance", OpenAI "insufficient_quota").
BILLING_ERROR = re.compile(r"credit balance|insufficient_quota|billing", re.IGNORECASE)
# OpenAI lists every model of the account: keep the ones that answer chat completions.
NOT_CHAT = re.compile(r"embedding|tts|whisper|dall-e|davinci|babbage|moderation|image|audio|realtime|transcribe|"
                      r"search|computer-use", re.IGNORECASE)


class LlmError(Exception):
    def __init__(self, code: str, message: str, status: int | None = None, body: str = ""):
        super().__init__(storable(message))
        self.code = code
        self.status = status
        self.body = body  # what the provider answered, to read which setting it refuses
        self.retry_after: float | None = None  # seconds the provider asks to wait


@dataclass
class Reply:
    text: str | None
    tool_calls: list[dict[str, Any]] = field(default_factory=list)
    input_tokens: int = 0  # every input token, cached ones included
    output_tokens: int = 0
    duration_ms: int = 0
    asked_before: int = 0  # of input_tokens, those of the turn's first request, when it was asked twice
    cached_tokens: int = 0  # input read from the provider's prompt cache (billed at a fraction)
    truncated: bool = False  # the reply stopped at its length limit: a tool call in it may be cut
    reasoning_tokens: int = 0  # of output_tokens, the reasoning: as the provider counts it, else from its text
    answer_chars: int = 0  # length of the text and of the tool calls as they were written
    blocks: list[dict[str, Any]] | None = None  # the reply as given, when it holds the model's reasoning (Anthropic)

    def message(self) -> dict[str, Any]:
        """The reply as the assistant's message of the conversation."""
        m: dict[str, Any] = {"role": "assistant", "content": self.text if self.tool_calls else self.text or ""}
        if self.tool_calls:
            m["tool_calls"] = self.tool_calls
        if self.blocks:
            m["blocks"] = self.blocks
        return m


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
    code = {401: "llm_auth_failed", 402: "llm_no_credit", 403: "llm_auth_failed", 404: "llm_not_found",
            429: "llm_rate_limited"}.get(
        resp.status_code, "llm_unavailable" if resp.status_code >= 500 else "llm_request_rejected")
    try:
        detail = json.dumps(resp.json())[:300]
    except ValueError:
        detail = _page_title(resp.text) or resp.text[:300]
    if BILLING_ERROR.search(detail):
        code = "llm_no_credit"
    elif resp.status_code in (400, 413, 422) and CONTEXT_ERROR.search(detail):
        code = "context_exceeded"
    elif (resp.status_code == 404 and MODEL.search(detail)) or (resp.status_code == 400 and MODEL_ERROR.search(detail)):
        code = "llm_model_not_found"
    error = LlmError(code, f"HTTP {resp.status_code}: {detail}", resp.status_code, resp.text[:4000])
    with contextlib.suppress(ValueError):  # a date is not read
        error.retry_after = float(resp.headers.get("retry-after", ""))
    return error


@contextlib.contextmanager
def _reading() -> Iterator[None]:
    """A reply in a shape no reply has is the model's failure, never one of Nexum's own."""
    try:
        yield
    except (AttributeError, IndexError, KeyError, TypeError) as exc:
        raise LlmError("llm_bad_response", "Unexpected response from the model.") from exc


def _patience(silence_s: float) -> httpx.Timeout:
    return httpx.Timeout(connect=TIMEOUT.connect, read=silence_s, write=TIMEOUT.write, pool=TIMEOUT.pool)


async def chat(p: ProviderAccess, messages: list[dict[str, Any]], tools: list[dict[str, Any]],
               *, force: str | None = None, transport: httpx.AsyncBaseTransport | None = None,
               silence_s: float = SILENCE_S[0]) -> Reply:
    """One turn of the model, as long as the model's setting allows (`adapt.reply_limit`). `force`: the name of the
    tool the model must call (the turn that closes a run)."""
    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=_patience(silence_s), transport=outbound.transport(transport)) as client:
            reply = await _adapted(client, p, messages, tools, force)
            if force and not reply.tool_calls and not reply.truncated and adapt.FORCED_TOOL in adapt.left_out(p):
                # A tool that can only be asked for: asked once more in words, in this turn only.
                first = reply
                reply = await _adapted(client, p, [*messages, first.message(), {"role": "user", "content":
                                       f"Call {force} now, with your answer in it."}], tools, force)
                reply.input_tokens += first.input_tokens
                reply.asked_before = first.input_tokens
                reply.output_tokens += first.output_tokens
                reply.cached_tokens += first.cached_tokens
    except httpx.TimeoutException as exc:
        raise LlmError("llm_timeout", "The model did not answer in time.") from exc
    except (httpx.HTTPError, *NOT_SENDABLE) as exc:
        raise LlmError("llm_unreachable", f"{type(exc).__name__}") from exc
    reply.duration_ms = round((time.perf_counter() - start) * 1000)
    reply.text = storable(reply.text)
    schemas = {t["name"]: t.get("parameters") or {} for t in tools}
    for call in reply.tool_calls:
        call["name"] = storable(call["name"])
        args = as_schema(storable(call.get("arguments") or {}), schemas.get(call["name"], {}))
        call["arguments"] = args if isinstance(args, dict) else {}  # a list, a number: no argument by name in it
    return reply


async def _adapted(client: httpx.AsyncClient, p: ProviderAccess, messages, tools, force: str | None) -> Reply:
    """The request, sent again without a setting that the model says it does not accept (each at most once), with
    another level of reasoning, or with
    the reply's limit that it says is its maximum (lower each time)."""
    ask = _anthropic if p.kind == "anthropic" else _openai
    while True:
        skip = adapt.left_out(p)
        sent = {adapt.TEMPERATURE, adapt.MAX_TOKENS} - skip
        if p.kind in ("anthropic", "mistral"):
            sent.discard(adapt.MAX_TOKENS)
        if force and tools:
            sent |= {adapt.FORCED_TOOL} - skip
        if adapt.effort(p):
            sent.add(adapt.EFFORT)
        if any(m.get("blocks") for m in messages):
            sent.add(adapt.STALE_THINKING)
        try:
            return await ask(client, p, messages, tools, adapt.reply_limit(p), force, skip)
        except LlmError as exc:
            if exc.status in (400, 422) and exc.code != "context_exceeded" and adapt.shorter(p, exc.body or str(exc)):
                continue
            what = adapt.refused(p, exc.body or str(exc), sent) if exc.status in (400, 422) else None
            if what is None:
                raise
            if what == adapt.STALE_THINKING:
                for m in messages:
                    m.pop("blocks", None)  # the calls and the texts stay, without the reasoning


@dataclass
class Model:
    id: str
    label: str
    context_window: int | None = None  # when the provider says it


def _window(m: dict[str, Any]) -> int | None:
    """A model's context window as its listing says it: Anthropic `max_input_tokens`, vLLM and SGLang
    `max_model_len`, Mistral `max_context_length`, some servers `context_length` (as in Mentis)."""
    for k in ("max_input_tokens", "max_model_len", "context_length", "max_context_length"):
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
            listed = {str(m["id"]): _window(m) for m in resp.json().get("data", [])
                      if m.get("id") and (kind != "mistral" or mistral.usable(m))}
            return [Model(i, i, listed[i]) for i in sorted(listed, reverse=True)
                    if kind != "openai" or not NOT_CHAT.search(i)]
    except httpx.TimeoutException as exc:
        raise LlmError("llm_timeout", "The provider did not answer in time.") from exc
    except (httpx.HTTPError, *NOT_SENDABLE) as exc:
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
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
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
                  force: str | None, skip: set[str]) -> Reply:
    limit = "max_completion_tokens" if adapt.MAX_TOKENS in skip else "max_tokens"
    turns = _openai_messages(messages)
    body: dict[str, Any] = {"messages": mistral.conversation(turns) if p.kind == "mistral" else turns, limit: max_tokens}
    if adapt.TEMPERATURE not in skip:
        body["temperature"] = 0.1
    if effort := adapt.effort(p):  # the OpenAI field
        body["reasoning_effort"] = effort
    if tools:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["parameters"]}} for t in tools]
        if force and adapt.FORCED_TOOL not in skip:
            body["tool_choice"] = {"type": "function", "function": {"name": force}}
    headers = {"content-type": "application/json"}
    if p.kind == "azure_openai":
        url = f"{p.endpoint}/openai/deployments/{p.model}/chat/completions?api-version={p.api_version or '2024-10-21'}"
        headers["api-key"] = p.api_key or ""
    else:
        url = f"{(p.endpoint or DEFAULT_ENDPOINTS[p.kind] or OPENAI_URL).rstrip('/')}/chat/completions"
        body["model"] = p.model
        if p.api_key:
            headers["authorization"] = f"Bearer {p.api_key}"
    body["stream"] = True
    if p.kind != "mistral":  # Mistral reports the usage without being asked
        body["stream_options"] = {"include_usage": True}
    got = await _post(client, url, body, headers)
    with _reading():
        return _openai_reply(_openai_joined(got) if isinstance(got, list) else got)


def _openai_reply(data: dict[str, Any]) -> Reply:
    choice = data["choices"][0]
    msg = choice["message"]
    calls = []
    written = len(_plain(msg.get("content")) or "")
    for c in msg.get("tool_calls") or []:
        args = c["function"].get("arguments") or "{}"
        written += len(args if isinstance(args, str) else json.dumps(args))
        if isinstance(args, str):  # some servers give the object itself (Mistral's API allows both)
            try:
                args = json.loads(args)
            except ValueError:
                args = {}
        calls.append({"id": c.get("id") or c["function"]["name"], "name": c["function"]["name"], "arguments": args})
    usage = data.get("usage") or {}
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)  # automatic on OpenAI
    reasoned = ((usage.get("completion_tokens_details") or {}).get("reasoning_tokens")
                or _reasoning_chars(msg) // CHARS_PER_TOKEN)
    return Reply(_plain(msg.get("content")), calls, usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0,
                 cached_tokens=cached or 0, truncated=choice.get("finish_reason") in ("length", "model_length"),
                 reasoning_tokens=reasoned, answer_chars=written)


def _reasoning_chars(msg: dict[str, Any]) -> int:
    """The length of a reply's reasoning, when the server gives its text: a field of its own (vLLM, Ollama, a stream
    already joined) or parts of the content (Mistral)."""
    if isinstance(msg.get("reasoning_chars"), int):
        return msg["reasoning_chars"]
    own = msg.get("reasoning_content") or msg.get("reasoning")
    found = len(own) if isinstance(own, str) else 0
    for part in msg["content"] if isinstance(msg.get("content"), list) else []:
        if isinstance(part, dict) and part.get("type") == "thinking":
            said = part.get("thinking")
            found += sum(len(str(x.get("text") or "")) for x in said if isinstance(x, dict)) if isinstance(said, list) \
                else len(str(said or ""))
    return found


def _plain(content: Any) -> str | None:
    """A reply's text; of one given in parts, the texts (not the model's reasoning)."""
    if isinstance(content, list):
        content = "".join(str(c.get("text") or "") for c in content if isinstance(c, dict) and c.get("type") == "text")
    return content or None


def _openai_joined(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Streamed chunks joined into the shape of a whole reply: content, tool calls, finish reason, usage."""
    content: list[str] = []
    calls: list[dict[str, Any]] = []
    at: dict[int | None, dict[str, Any]] = {}  # the call each index is writing now
    finish = None
    reasoned = 0
    usage: dict[str, Any] = {}
    for e in events:
        if e.get("usage"):
            usage = e["usage"]
        for ch in e.get("choices") or []:
            delta = ch.get("delta") or {}
            reasoned += _reasoning_chars(delta)
            if delta.get("content"):
                content.append(_plain(delta["content"]) or "")
            for c in delta.get("tool_calls") or []:
                fn = c.get("function") or {}
                call = at.get(c.get("index"))
                # Some servers give no index, or the same one to each of several calls: another id with a name is another.
                if call is None or (fn.get("name") and c.get("id") and call["id"] not in (None, c["id"])):
                    call = at[c.get("index")] = {"id": None, "function": {"name": "", "arguments": ""}}
                    calls.append(call)
                call["id"] = c.get("id") or call["id"]
                call["function"]["name"] += fn.get("name") or ""
                given = fn.get("arguments") or ""
                call["function"]["arguments"] += given if isinstance(given, str) else json.dumps(given)
            if ch.get("finish_reason"):
                finish = ch["finish_reason"]
    if not events:
        return {}
    msg: dict[str, Any] = {"content": "".join(content) or None, "reasoning_chars": reasoned}
    if calls:
        msg["tool_calls"] = calls
    return {"choices": [{"message": msg, "finish_reason": finish}], "usage": usage}


# --- Anthropic Messages -------------------------------------------------------------------

def _anthropic_messages(messages: list[dict[str, Any]]) -> tuple[str, list[dict[str, Any]]]:
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    out: list[dict[str, Any]] = []
    for m in messages:
        if m["role"] == "system":
            continue
        if m["role"] == "assistant":
            if m.get("blocks"):
                out.append({"role": "assistant", "content": list(m["blocks"])})
                continue
            blocks: list[dict[str, Any]] = []
            if (m.get("content") or "").strip():
                blocks.append({"type": "text", "text": m["content"]})
            blocks += [{"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["arguments"]}
                       for c in m.get("tool_calls") or []]
            if blocks:  # a reply without a text or a call (cut before it wrote any) is refused as an empty message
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
                     force: str | None, skip: set[str]) -> Reply:
    system, msgs = _anthropic_messages(messages)
    # The instructions and the conversation so far are cached: each turn pays in full only what is new.
    body: dict[str, Any] = {"model": p.model, "max_tokens": max_tokens,
                            "system": [{"type": "text", "text": system, "cache_control": CACHE}] if system else [],
                            "messages": msgs}
    if adapt.TEMPERATURE not in skip:
        body["temperature"] = 0.1
    if effort := adapt.effort(p):
        body["output_config"] = {"effort": effort}
    _cache_last(msgs)
    if tools:
        body["tools"] = [{"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
                         for t in tools]
        if force and adapt.FORCED_TOOL not in skip:
            body["tool_choice"] = {"type": "tool", "name": force}
    headers = {"x-api-key": p.api_key or "", "anthropic-version": "2023-06-01", "content-type": "application/json"}
    body["stream"] = True
    got = await _post(client, f"{(p.endpoint or ANTHROPIC_URL).rstrip('/')}/messages", body, headers)
    with _reading():
        return _anthropic_reply(_anthropic_joined(got) if isinstance(got, list) else got)


def _anthropic_reply(data: dict[str, Any]) -> Reply:
    text_parts = [b["text"] for b in data.get("content", []) if b.get("type") == "text"]
    calls = [{"id": b["id"], "name": b["name"], "arguments": b.get("input") or {}}
             for b in data.get("content", []) if b.get("type") == "tool_use"]
    usage = data.get("usage") or {}
    cached = usage.get("cache_read_input_tokens", 0) or 0
    thought = sum(len(b.get("thinking") or "") for b in data.get("content", []) if b.get("type") == "thinking")
    written = sum(map(len, text_parts)) + (data.get("call_chars") or sum(len(json.dumps(c["arguments"])) for c in calls))
    total_in = (usage.get("input_tokens", 0) or 0) + (usage.get("cache_creation_input_tokens", 0) or 0) + cached
    return Reply("\n".join(text_parts) or None, calls, total_in, usage.get("output_tokens") or 0, cached_tokens=cached,
                 truncated=data.get("stop_reason") in ("max_tokens", "model_context_window_exceeded"),
                 reasoning_tokens=thought // CHARS_PER_TOKEN, answer_chars=written,
                 blocks=copy.deepcopy(data["content"]) if any(b.get("type") in ("thinking", "redacted_thinking")
                                                              for b in data.get("content", [])) else None)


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
            elif delta.get("type") == "thinking_delta":
                block = blocks.setdefault(e["index"], {"type": "thinking"})
                block["thinking"] = (block.get("thinking") or "") + delta.get("thinking", "")
            elif delta.get("type") == "signature_delta":
                blocks.setdefault(e["index"], {"type": "thinking"})["signature"] = delta.get("signature", "")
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
    return {"content": [blocks[i] for i in sorted(blocks)], "usage": usage, "stop_reason": stop,
            "call_chars": sum(len(x) for parts in partial.values() for x in parts)}

