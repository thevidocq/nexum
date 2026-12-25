"""The answers to an investigation's questions: matched to them, asked for once, and never lost in a correction."""

import json
import uuid

import httpx

from app.ai import engine
from app.investigation import questions
from tests.test_investigation import _triage, simulated  # noqa: F401
from tests.test_verdict_check import Checker, _start

ASKED = ["Which host is 10.0.0.7?", "Which ports were contacted, and which emerge as open?", "Was the scan authorized?"]


def _a(question, answer="Yes.", status="confirmed"):
    return {"question": question, "status": status, "answer": answer, "steps": [3]}


def _texts(given):
    return [a and a["answer"] for a in questions.matched(ASKED, given)]


def test_answers_go_to_their_questions():
    close = "Which ports were contacted, and which emerges as open?"
    assert _texts([_a(ASKED[2], "c"), _a(close, "b"), _a(ASKED[0].upper(), "a")]) == ["a", "b", "c"]
    assert _texts([_a("Host?", "a"), _a("Ports?", "b"), _a("Allowed?", "c")]) == ["a", "b", "c"]  # as many: by position
    assert _texts([_a("Allowed?", "c")]) == [None] * 3  # whose it is cannot be told: never given to another question
    assert _texts([_a(ASKED[1], "b"), _a("Host?", "a"), _a("Allowed?", "c")]) == ["a", "b", "c"]
    assert _texts(None) == _texts({"question": "x"}) == _texts(["x"]) == [None] * 3 and questions.matched([], [_a("x")]) == []


def test_a_correction_keeps_the_other_answers():
    before = [_a(ASKED[0], "a"), _a(ASKED[1], "b"), {"question": ASKED[2], "status": "?"}]
    again = questions.kept(ASKED, before, [_a(ASKED[1], "new", "inconclusive")])
    assert [(a["question"], a["answer"]) for a in again] == [(ASKED[0], "a"), (ASKED[1], "new")]
    assert questions.unanswered(ASKED, again) == [ASKED[2]]
    assert questions.kept(ASKED, before, None) == before[:2] and questions.kept(ASKED, None, None) == []


class Forgetful(Checker):
    """Three questions; the first verdict answers one, then the two asked for; corrected after the check, it gives
    back only one."""

    def __init__(self, never: bool = False):
        super().__init__(reject=1)
        self.never, self.asked_for = never, []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        got = _triage(body) or await super().handle_async_request(request)
        data = got.json()
        call = data["choices"][0]["message"]["tool_calls"][0]["function"]
        args = json.loads(call["arguments"])
        if call["name"] == "classify_alarm":
            args["questions"] = ASKED
        elif call["name"] == "propose_verdict":
            told = [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
            left = [m["missing"]["questions"] for m in told if "questions" in (m.get("missing") or {})]
            self.asked_for = left
            corrected = any(m.get("status") == "check_failed" for m in told)
            args["questions"] = ([_a(ASKED[0], "corrected")] if corrected else [_a(q, "late") for q in ASKED[1:]]
                                 if left and not self.never else [_a(ASKED[0], "first")])
        call["arguments"] = json.dumps(args)
        return httpx.Response(200, json=data)


async def _answers(client, model):
    w, run_id = await _start(client, "block")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    v = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    assert v["check"]["retried"]
    return [(q["status"], q["answer"]) for q in v["questions"]]


async def test_the_missing_answers_are_asked_for_and_kept_through_the_correction(client, simulated):  # noqa: F811
    model = Forgetful()
    assert await _answers(client, model) == [("confirmed", "corrected"), ("confirmed", "late"), ("confirmed", "late")]
    assert len(model.asked_for) == 1 and model.asked_for[0][2:] == ASKED[1:]


async def test_answers_never_given_are_asked_for_once(client, simulated):  # noqa: F811
    model = Forgetful(never=True)
    assert await _answers(client, model) == [("confirmed", "corrected"), ("unverified", None), ("unverified", None)]
    assert len(model.asked_for) == 1
