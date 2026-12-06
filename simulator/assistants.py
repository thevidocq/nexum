"""Emulations of the AI services, for test installations without keys (docs/SIMULATOR.md):

- a language model behind an OpenAI-compatible Chat Completions endpoint: /_sim/llm/v1/chat/completions;
- the Mentis public API (/api/v1): /_sim/mentis/api/v1/{me,customers,chats,...}.

Both are deterministic and plausible, never smart: they exercise Nexum's analysis engine end to end (tool calls,
pseudonyms, Mentis questions, the proposal) without sending anything anywhere.
"""

import json
import re
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse

from simulator import state

router = APIRouter()
NS = uuid.UUID("6a3c3b0e-6f4e-4b4f-9d60-1f2a1c0c0a11")


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


# --- Language model ---------------------------------------------------------------------------

def _alarm(messages: list[dict]) -> dict:
    for m in messages:
        if m.get("role") == "user" and isinstance(m.get("content"), str) and "{" in m["content"]:
            try:
                return json.loads(m["content"][m["content"].index("{"):])
            except ValueError:
                continue
    return {}


def _italian(messages: list[dict]) -> bool:
    return any(m.get("role") == "system" and "Italian" in str(m.get("content")) for m in messages)


def _proposal(alarm: dict, results: dict[str, list], it: bool) -> dict:
    title = alarm.get("title") or "alarm"
    sev = alarm.get("severity") or "medium"
    entities = alarm.get("entities") or []
    who = ", ".join(e["value"] for e in entities[:3]) or ("nessuna entità" if it else "no entity")
    related = sum(len(r) for r in results.get("related_alarms", []) if isinstance(r, list))
    malicious = sev in ("critical", "high")
    techniques = ", ".join(alarm.get("mitre_techniques") or []) or "—"
    if it:
        hypothesis = (f"L'allarme «{title}» coinvolge {who}. Le tecniche osservate ({techniques}) e la severità {sev} "
                      + ("indicano un'attività malevola probabile, da contenere." if malicious
                         else "sono compatibili con un'attività legittima, da confermare con il referente."))
        recommendations = ("Verificare con il referente dell'organizzazione se l'attività era attesa; controllare gli "
                           "accessi delle ultime 24 ore delle entità coinvolte; "
                           + ("isolare l'host e revocare le sessioni dell'utente se confermato." if malicious
                              else "chiudere come benigno se confermato."))
        evidence = [{"finding": f"Entità coinvolte: {who}.", "source": "alarm"},
                    {"finding": f"{related} allarmi correlati negli ultimi 30 giorni.", "source": "related_alarms"}]
        if results.get("organization_context"):
            evidence.append({"finding": "La procedura dell'organizzazione prevede la verifica con il referente prima "
                                        "del contenimento.", "source": "organization_context"})
    else:
        hypothesis = (f"The alarm '{title}' involves {who}. The observed techniques ({techniques}) and severity {sev} "
                      + ("point to likely malicious activity to contain." if malicious
                         else "fit legitimate activity, to be confirmed with the organization's contact."))
        recommendations = ("Check with the organization's contact whether the activity was expected; review the last "
                           "24 hours of sign-ins of the entities involved; "
                           + ("isolate the host and revoke the user's sessions if confirmed." if malicious
                              else "close as benign if confirmed."))
        evidence = [{"finding": f"Entities involved: {who}.", "source": "alarm"},
                    {"finding": f"{related} related alarms in the last 30 days.", "source": "related_alarms"}]
        if results.get("organization_context"):
            evidence.append({"finding": "The organization's procedure requires a check with the contact before "
                                        "containment.", "source": "organization_context"})
    return {"hypothesis": hypothesis, "evidence": evidence, "recommendations": recommendations,
            "impact": None, "proposed_outcome": "true_positive_malicious" if malicious else "benign",
            "confidence": 0.72 if malicious else 0.6}


@router.post("/_sim/llm/v1/chat/completions")
async def chat_completions(request: Request) -> JSONResponse:
    body = await request.json()
    messages = body.get("messages") or []
    tools = {t["function"]["name"] for t in body.get("tools") or []}
    done: dict[str, list] = {}
    names = {c["id"]: c["function"]["name"] for m in messages if m.get("role") == "assistant"
             for c in m.get("tool_calls") or []}
    for m in messages:
        if m.get("role") == "tool":
            try:
                done.setdefault(names.get(m.get("tool_call_id"), "?"), []).append(json.loads(m.get("content") or "null"))
            except ValueError:
                done.setdefault(names.get(m.get("tool_call_id"), "?"), []).append(None)
    alarm = _alarm(messages)
    call: tuple[str, dict] | None = None
    if not tools:
        message = {"role": "assistant", "content": "OK"}
    else:
        entities = alarm.get("entities") or []
        if "related_alarms" in tools and "related_alarms" not in done and entities:
            call = ("related_alarms", {"value": entities[0]["value"]})
        elif "organization_context" in tools and "organization_context" not in done:
            q = ("Qual è la procedura per questo tipo di allarme: " if _italian(messages)
                 else "What is the procedure for this kind of alarm: ") + str(alarm.get("title"))
            call = ("organization_context", {"question": q})
        else:
            call = ("submit_analysis", _proposal(alarm, done, _italian(messages)))
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": f"call_{uuid.uuid4().hex[:12]}", "type": "function",
            "function": {"name": call[0], "arguments": json.dumps(call[1], ensure_ascii=False)}}]}
    prompt = sum(_tokens(json.dumps(m, ensure_ascii=False)) for m in messages)
    return JSONResponse({"id": f"chatcmpl-{uuid.uuid4().hex[:16]}", "object": "chat.completion",
                         "model": body.get("model", "simulated"),
                         "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if call else "stop"}],
                         "usage": {"prompt_tokens": prompt, "completion_tokens": _tokens(json.dumps(message))}})


# --- Mentis public API -------------------------------------------------------------------------

def mentis_customer_id(code: str) -> str:
    return str(uuid.uuid5(NS, f"customer:{code}"))


def _customers() -> list[dict]:
    tl = state.running()
    if tl is None:
        return []
    return [{"id": mentis_customer_id(o.code), "name": o.name, "is_general": False}
            for o in tl.scenario.organizations.values()]


def _authorized(authorization: str | None) -> bool:
    return bool(authorization and authorization.lower().startswith("bearer ") and len(authorization) > 12)


_answers: dict[str, dict] = {}


@router.get("/_sim/mentis/api/v1/me")
async def mentis_me(authorization: str | None = Header(None)) -> JSONResponse:
    if not _authorized(authorization):
        return JSONResponse({"detail": "Invalid API key."}, status_code=401)
    return JSONResponse({"name": "Nexum (simulated)", "kind": "tenant", "scopes": ["chat:ask"],
                         "expires_at": "2099-01-01T00:00:00Z", "customers": _customers()})


@router.get("/_sim/mentis/api/v1/customers")
async def mentis_customers(authorization: str | None = Header(None)) -> JSONResponse:
    if not _authorized(authorization):
        return JSONResponse({"detail": "Invalid API key."}, status_code=401)
    return JSONResponse(_customers())


@router.post("/_sim/mentis/api/v1/chats")
async def mentis_ask(request: Request, authorization: str | None = Header(None)) -> JSONResponse:
    if not _authorized(authorization):
        return JSONResponse({"detail": "Invalid API key."}, status_code=401)
    body = await request.json()
    customer = next((c for c in _customers() if c["id"] == body.get("customer_id")), None)
    if customer is None:
        return JSONResponse({"detail": "Customer not found."}, status_code=404)
    question = str(body.get("question") or "")
    it = bool(re.search(r"\b(il|la|per|questo|procedura|allarme)\b", question, re.IGNORECASE))
    name = customer["name"]
    content = (f"Per {name} la procedura *Gestione allarmi di sicurezza* prevede: verifica con il referente IT di turno "
               "entro 30 minuti [1]; per gli host critici, isolamento solo dopo approvazione del responsabile sicurezza [2]. "
               "Ticket simili sono stati chiusi come attività autorizzata durante le finestre di manutenzione [3]."
               if it else
               f"For {name} the *Security alarm handling* procedure requires a check with the IT contact on duty within "
               "30 minutes [1]; critical hosts are isolated only after the security manager approves [2]. Similar tickets "
               "were closed as authorized activity during maintenance windows [3].")
    citations = [
        {"n": 1, "tenant": name, "document": "Procedura gestione allarmi.pdf", "page": "4", "heading": "Verifica iniziale",
         "text": "Il SOC contatta il referente IT di turno entro 30 minuti dalla segnalazione."},
        {"n": 2, "tenant": name, "document": "Inventario asset critici.xlsx", "page": None, "heading": "Server Tier 1",
         "text": "Isolamento dei sistemi Tier 1 solo con approvazione del responsabile sicurezza."},
        {"n": 3, "tenant": name, "document": "Ticket INC-2291", "page": None, "heading": None,
         "text": "Attività autorizzata durante la finestra di manutenzione mensile."},
    ]
    chat_id, answer_id = str(uuid.uuid4()), str(uuid.uuid4())
    now = datetime.now(UTC).isoformat()
    answer = {"id": answer_id, "role": "assistant", "content": content, "status": "ok", "citations": citations,
              "followups": [], "tenants": [name], "provider_name": "simulated", "model": "simulated",
              "latency_ms": 900, "feedback": None, "created_at": now}
    _answers[answer_id] = answer
    if len(_answers) > 500:
        _answers.pop(next(iter(_answers)))
    pending = {**answer, "status": "pending", "content": "", "citations": []}
    async_ = "respond-async" in (request.headers.get("prefer") or "")
    return JSONResponse({"chat": {"id": chat_id, "title": question[:60]},
                         "question": {"id": str(uuid.uuid4()), "role": "user", "content": question, "status": "ok"},
                         "answer": pending if async_ else answer}, status_code=202 if async_ else 201)


@router.get("/_sim/mentis/api/v1/chats/{chat_id}/messages/{message_id}")
async def mentis_answer(chat_id: str, message_id: str, authorization: str | None = Header(None)) -> JSONResponse:
    if not _authorized(authorization):
        return JSONResponse({"detail": "Invalid API key."}, status_code=401)
    answer = _answers.get(message_id)
    if answer is None:
        return JSONResponse({"detail": "Message not found."}, status_code=404)
    return JSONResponse(answer)
