"""A verdict that says the work goes on is no final one: asked for once more, and never in the place of one that was final."""

import json
import uuid

import httpx
import pytest

from app.ai import engine
from app.investigation import verdict_check
from app.investigation.agent import InvestigationRunner
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import Checker, _start

WRONG = {"statement": "All sign-ins failed", "reason": "Step 3 shows one that succeeded.", "finding": "contradicted",
         "importance": "important"}
PROGRESS = "Still to check the sign-ins before a verdict."


class Scripted(Checker):
    """The agent writes the verdicts of `says`, one after the other (the last one again), and the checker reports on them: the
    first has a wrong statement, one in progress is not final."""

    def __init__(self, *says: str):
        super().__init__(reject=0)
        self.says, self.written, self.told = says, 0, []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if [t["function"]["name"] for t in body.get("tools") or []] == ["report_check"]:
            self.checks += 1
            final = self.says[min(self.written, len(self.says)) - 1] != PROGRESS
            args = {"about_main_alarm": True, "finished": final, "finished_note": "" if final else "It is still checking.",
                    "unsupported": [WRONG] if self.checks == 1 else []}
            return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": None, "tool_calls": [
                {"id": "k", "type": "function", "function": {"name": "report_check", "arguments": json.dumps(args)}}]}}]})
        self.told = [m.get("content") or "" for m in body["messages"] if m["role"] == "tool"]
        got = await super().handle_async_request(request)
        reply = got.json()
        for call in reply["choices"][0]["message"].get("tool_calls") or []:
            if call["function"]["name"] == "propose_verdict":
                args = json.loads(call["function"]["arguments"])
                args["summary"] = self.says[min(self.written, len(self.says) - 1)]
                call["function"]["arguments"] = json.dumps(args)
                self.written += 1
        return httpx.Response(200, json=reply)


async def _verdict(client, model: Scripted, **section) -> dict:
    w, run_id = await _start(client, "warn", **section)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    return (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]


async def test_a_correction_left_unfinished_is_asked_for_once_more(client, simulated):  # noqa: F811
    model = Scripted("First.", PROGRESS, "Final.")
    verdict = await _verdict(client, model)
    assert model.written == model.checks == 3 and verdict["summary"] == "Final."
    assert sum("not_final" in t for t in model.told) == 1
    assert not {i["code"] for i in verdict["check"]["issues"]} & {"unfinished", "not_finished"}


async def test_an_unfinished_verdict_never_replaces_the_one_that_was_final(client, simulated):  # noqa: F811
    model = Scripted("First.", PROGRESS)
    verdict = await _verdict(client, model)
    assert model.written == 3 and verdict["summary"] == "First." and verdict["needs_analyst"]
    codes = [i["code"] for i in verdict["check"]["issues"]]
    assert codes[0] == "not_finished" and "unsupported" in codes and "unfinished" not in codes


async def test_one_never_finished_is_shown_as_such_for_an_analyst(client, simulated):  # noqa: F811
    verdict = await _verdict(client, Scripted(PROGRESS))
    assert verdict["summary"] == PROGRESS and verdict["needs_analyst"]
    assert {"level": 2, "code": "unfinished", "text": "It is still checking."} in verdict["check"]["issues"]


async def test_without_the_correction_it_is_only_flagged(client, simulated):  # noqa: F811
    model = Scripted(PROGRESS)
    verdict = await _verdict(client, model, correct=False)
    assert model.written == 1 and verdict["needs_analyst"]
    assert any(i["code"] == "unfinished" for i in verdict["check"]["issues"])


def test_the_guardrail_can_be_switched_off_and_an_older_report_is_read():
    assert not verdict_check.judge_issues({"about_main_alarm": True, "finished": False}, finished=False)[0]
    assert not verdict_check.judge_issues({"about_main_alarm": True})[0]


@pytest.mark.parametrize(("first", "then", "stands"), [(True, False, "a"), (False, True, "b"), (True, True, "b")])
def test_the_verdict_that_stands_is_the_last_final_one(first, then, stands):
    run = InvestigationRunner.__new__(InvestigationRunner)
    run.checked, run.checked_at, run.seq = None, 0, 5
    for name, final in (("a", first), ("b", then)):
        issues = [] if final else [{"level": 2, "code": "unfinished", "text": ""}]
        run._stands({"summary": name}, {"issues": issues, "minor": []}, retried=False)
    assert run.checked["summary"] == stands
