"""The verdict check: rules without a model, the checker model's report, block mode (sent back once, then approval
needs an acknowledgement), and a checker that fails without failing the investigation."""

import json
import time
import uuid

import httpx
import pytest

from app.ai import engine
from app.ai.settings import GUARDRAIL_BOUNDS
from app.investigation import agent, check_values, verdict_check
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider, world
from tests.test_investigation import Fakes, simulated  # noqa: F401  (fixture)

ALARM = {"title": "Unsigned binary executed from a temporary folder", "entities": [
    {"type": "account", "value": "e.russo@ospedalesanluca.it"}, {"type": "host", "value": "OSL-WS-0012"},
    {"type": "file", "value": "rundll64.exe"}]}
STEPS = [{"seq": 3, "kind": "query", "status": "ok", "data": {"purpose": "Sign-ins", "row_count": 2,
                                                              "sample": [["91.51.205.251", "Bucharest"]]}}]


def test_rules_find_invented_values_and_a_verdict_about_another_alarm():
    verdict = {"summary": "Impossible travel is a false positive: sign-ins from 91.51.205.251 and 10.9.9.9.",
               "source_update": {"comment": "Contact admin@evil.example."}}
    issues = verdict_check.rules(verdict, ALARM, STEPS)
    assert {"level": 1, "code": "unknown_value", "value": "10.9.9.9"} in issues
    assert {"level": 1, "code": "unknown_value", "value": "admin@evil.example"} in issues
    assert not any(i.get("value") == "91.51.205.251" for i in issues)  # in a step
    assert {"level": 1, "code": "main_alarm_absent"} in issues
    # Read as Mentis reads values: an address with its port, a defanged address, a Windows path, a domain.
    steps = [{"seq": 4, "data": {"sample": [["91.51.205.251:443", "C:\\Users\\e.russo\\AppData\\Local\\Temp\\rundll64.exe"]]}}]
    known = {"summary": "OSL-WS-0012 ran C:\\Users\\e.russo\\AppData\\Local\\Temp\\rundll64.exe; e.russo signed in "
                        "from 91[.]51[.]205[.]251, then beaconed to evil-c2.net."}
    assert verdict_check.rules(known, ALARM, steps) == [{"level": 1, "code": "unknown_value", "value": "evil-c2.net"}]
    about = {"summary": "rundll64.exe on OSL-WS-0012 is the signed Windows binary renamed by an updater."}
    assert verdict_check.rules(about, ALARM, STEPS) == []
    short = {"summary": "The account e.russo ran the updater."}  # an account by its short form
    assert verdict_check.rules(short, ALARM, STEPS) == []


def test_the_rules_read_values_as_mentis_does_and_stay_quick_on_a_whole_investigation():
    given = ["91.51.205.251 on port 443", "10.0.0.5", "https://evil.example.com/a", "D41D8CD98F00B204E9800998ECF8427E",
             "2001:0db8:0000::17"]
    said = ("91.51.205.251:443 91.51.205.251:8443 10.0.0.6 evil.example.com other.example.net "
            "d41d8cd98f00b204e9800998ecf8427e 2001:db8::17 00:11:22:aa:bb:cc")
    found = [i["text"] for i in check_values.check(said, {}, given)
             if i["value_kind"] in verdict_check.CHECKED_KINDS and not i.get("elsewhere")]
    assert verdict_check._not_given(said, given) == found
    assert {"91.51.205.251:8443", "10.0.0.6", "other.example.net", "00:11:22:aa:bb:cc"} == set(found)
    row = ["2026-12-23T20:58:43.1234567Z", "OSL-WS-0087.osl.local", "OSL\\r.colombo", "193.229.128.226",
           "Logon type 3, status 0xc000006d"]
    steps = [{"seq": n, "kind": "query", "status": "ok", "data": {"sample": [row] * 50}} for n in range(20)]
    verdict = {"analysis": "From 193.229.128.226 there were 461 failed sign-ins to OSL-WS-0087 at 21:58 on 23/12/2026. " * 6}
    began = time.perf_counter()
    verdict_check.rules(verdict, ALARM, steps)
    assert time.perf_counter() - began < 8  # minutes, when each value was compared with the words around every other


def test_two_sentences_without_the_space_are_no_domain():
    said = "e.russo: i log non.resultano sufficienti. OSL-WS-0012 contacted evil-login.com, dc9.corp and bad.shop"
    found = {i["value"] for i in verdict_check.rules({"analysis": said}, ALARM, STEPS)}
    assert found == {"evil-login.com", "dc9.corp", "bad.shop"}


def test_the_checkers_report_becomes_issues():
    issues, minor = verdict_check.judge_issues({
        "about_main_alarm": False, "main_alarm_note": "It judges the sign-ins.", "unsupported": [
            {"statement": "Cloud sign-ins only", "reason": "No step."}, {"statement": " "},  # no importance: important
            {"statement": "In 10 minutes", "reason": "The query covers a day.", "importance": "minor"}]})
    assert minor == [{"level": 2, "code": "unsupported", "text": "«In 10 minutes»: The query covers a day."}]
    assert issues == [{"level": 2, "code": "not_main_alarm", "text": "It judges the sign-ins."},
                      {"level": 2, "code": "unsupported", "text": "«Cloud sign-ins only»: No step."}]
    assert verdict_check.judge_issues({"about_main_alarm": True, "unsupported": []}) == ([], [])
    many = [{"statement": f"{i} {n}", "reason": "r", "importance": i} for n in range(9) for i in ("important", "minor")]
    assert [len(x) for x in verdict_check.judge_issues({"about_main_alarm": True, "unsupported": many})] == [4, 4]


class Checker(Fakes):
    """The fake investigation, and a checker that rejects the first verdict (or fails)."""

    def __init__(self, reject: int = 1, fail: bool = False, down_after_check: bool = False):
        super().__init__()
        self.down_after_check = down_after_check
        self.reject, self.fail, self.checks = reject, fail, 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            if [t["function"]["name"] for t in body.get("tools") or []] == ["report_check"]:
                self.checks += 1
                if self.fail:
                    return httpx.Response(503, text="down")
                bad = self.checks <= self.reject
                args = {"about_main_alarm": not bad, "main_alarm_note": "It judges another alarm." if bad else "",
                        "unsupported": []}
                msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "k", "type": "function", "function": {
                    "name": "report_check", "arguments": json.dumps(args)}}]}
                return httpx.Response(200, json={"choices": [{"message": msg}],
                                                 "usage": {"prompt_tokens": 5, "completion_tokens": 5}})
            if self.down_after_check and self.checks:
                return httpx.Response(523, text="origin unreachable")
        return await super().handle_async_request(request)


async def _start(client, mode: str, **section) -> tuple[dict, str]:
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}, "verdict_check": {"mode": mode, "provider_id": None, **section}}})
    assert r.status_code == 200, r.text
    started = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")
    return w, started.json()["id"]


async def test_block_sends_the_verdict_back_once_then_approval_needs_an_acknowledgement(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "block")
    model = Checker(reject=2)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    assert model.checks == 2  # the first verdict was sent back with the issues, the second still flagged
    sent_back = [m["content"] for b in model.sent for m in b["messages"] if m.get("role") == "tool"
                 and "check_failed" in (m.get("content") or "")]
    assert sent_back and "does not assess the main alarm" in sent_back[0]
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    check = inv["result"]["verdict"]["check"]
    assert check["mode"] == "block" and check["status"] == "issues" and check["retried"] and check["judge"] == "ok"
    assert check["issues"] == [{"level": 1, "code": "main_alarm_absent"},  # "Account compromise." names no entity
                               {"level": 2, "code": "not_main_alarm", "text": "It judges another alarm."}]
    assert check["checker"] == "Local vLLM · qwen"
    url = f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/approve"
    refused = await client.post(url, json={"version": inv["version"]})
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "verdict_check_unacknowledged"
    assert (await client.post(url, json={"version": inv["version"], "acknowledge_check": True})).status_code == 204
    with owner_conn() as c:
        changes = c.execute("SELECT changes FROM audit_log WHERE action = 'investigation.verdict.approved' "
                            "ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert changes["check_issues_acknowledged"] == 2


class Undecided(Checker):
    """The agent finds that the data does not decide."""

    async def handle_async_request(self, request):  # noqa: ANN001, ANN201
        got = await super().handle_async_request(request)
        if request.url.host != "llm.local":
            return got
        return httpx.Response(got.status_code, text=got.text.replace("true_positive_malicious", "undetermined"))


async def test_an_undetermined_verdict_is_always_an_analysts(client, simulated, monkeypatch):  # noqa: F811
    w, run_id = await _start(client, "warn")
    model = Undecided()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    offered = next(t["function"]["parameters"] for b in model.sent for t in b["tools"]
                   if t["function"]["name"] == "propose_verdict")
    assert "undetermined" in offered["properties"]["outcome"]["enum"]
    assert "only when the logs that would show the activity are missing" in offered["properties"]["outcome"]["description"]
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    inv = (await client.get(url)).json()[0]
    verdict = inv["result"]["verdict"]
    assert verdict["outcome"] is None and verdict["needs_analyst"] and inv["review_state"] == "needs_analyst"
    checked = verdict_check.judge_messages(verdict, ALARM, [], "Italian", False)[1]["content"]
    assert '"outcome": "undetermined"' in checked
    assert (await client.post(f"{url}/{run_id}/approve", json={"version": inv["version"]})).status_code == 204
    assert (await client.get(f"/api/v1/alarms/{w['alarm']}")).json()["outcome"] is None  # chosen when the alarm is closed


async def test_a_checker_that_fails_does_not_fail_the_investigation(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Checker(fail=True)) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    check = inv["result"]["verdict"]["check"]
    assert check["judge"] == "unavailable" and check["mode"] == "warn"
    # Warn: the verdict is shown with what the rules found; approving needs no acknowledgement.
    ok = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations/{run_id}/approve",
                           json={"version": inv["version"]})
    assert ok.status_code == 204, ok.text


def test_the_same_report_of_the_checker_is_shown_once():
    """A small checker model repeated one statement four times: one issue, the others kept."""
    from app.investigation import verdict_check

    same = {"statement": "…su 40 host interni…", "reason": "Il MAIN ALARM non specifica quanti host."}
    issues, _ = verdict_check.judge_issues({"about_main_alarm": True, "unsupported": [
        same, dict(same), {**same, "reason": " Il MAIN ALARM non  specifica quanti host. "},
        {"statement": "server free esterno", "reason": "Non nei documenti."}, same]})
    assert [i["text"] for i in issues] == ["«…su 40 host interni…»: Il MAIN ALARM non specifica quanti host.",
                                           "«server free esterno»: Non nei documenti."]


def test_evidence_resting_only_on_steps_that_showed_nothing_is_flagged():
    from app.investigation.agent import InvestigationRunner
    run = InvestigationRunner.__new__(InvestigationRunner)
    run.seqs, run.void = {2, 3, 4}, {2, 4}  # 2 refused, 4 failed
    assert run._shown([2, 3, 4, 9, "3"]) == [3]  # 9 unknown, "3" not a number
    verdict = {"summary": "e.russo on OSL-WS-0012.", "evidence": [
        {"n": 1, "finding": "No sign-in.", "steps": run._shown([2])}, {"n": 2, "finding": "One row.", "steps": [3]}]}
    assert verdict_check.rules(verdict, ALARM, STEPS) == [{"level": 1, "code": "evidence_without_step", "ns": [1]}]


def test_a_statement_the_checker_finds_shown_is_no_issue():
    long = "The step shows another account. " * 20
    issues, minor = verdict_check.judge_issues({"about_main_alarm": True, "unsupported": [
        {"statement": "No other events", "reason": "Supported by step 34.", "finding": "shown", "importance": "minor"},
        {"statement": "Run by r.colombo", "reason": long, "finding": "contradicted", "importance": "important"},
        {"statement": "In 10 minutes", "reason": "No step.", "finding": "not_shown", "importance": "minor"}]})
    assert [i["text"][:18] for i in issues] == ["«Run by r.colombo»"] and issues[0]["text"].endswith("another account.")
    assert [i["text"] for i in minor] == ["«In 10 minutes»: No step."]


def _query(seq: int, rows: int, width: int = 1, **data) -> dict:
    return {"seq": seq, "kind": "query", "status": "ok", "data": {
        "purpose": f"Look {seq}", "columns": ["IPAddress"], "row_count": rows,
        "sample": [[f"91.0.{seq}.{n}" + "x" * width] for n in range(rows)], **data}}


def test_the_checker_reads_the_rows_the_agent_read_and_the_steps_the_verdict_cites():
    steps = [_query(n, 40, width=60) for n in range(1, 41)]
    out = json.loads(verdict_check.evidence(steps, True, {2, 5}))
    shown = [x["step"] for x in out if "step" in x]
    assert shown[:2] == [2, 5] and shown[-1] == 40  # those cited, however old, then the latest
    assert all(len(x["rows"]) == 40 for x in out if "step" in x)
    left = {x["step"]: x for x in out[0]["left_out_for_length"]}
    assert set(left) | set(shown) == set(range(1, 41)) and left[1]["row_count"] == 40
    wide = json.loads(verdict_check.evidence([_query(1, 50, width=900)], True))[0]  # rows left out, valid JSON
    assert 0 < wide["rows_shown"] == len(wide["rows"]) < 50 and wide["row_count"] == 50
    closed = json.loads(verdict_check.evidence([_query(1, 3, top_values={"IPAddress": [["91.0.1.0", 3]]})], False))[0]
    assert "rows" not in closed and closed["top_values"]["IPAddress"][0][0] == "91.0.1.0"


def test_a_query_step_keeps_as_many_rows_as_the_agent_is_given():
    from app.investigation import review
    assert review.SAMPLE_ROWS == GUARDRAIL_BOUNDS["model_rows"][1]  # the most the agent may be given


async def test_warn_corrects_the_verdict_once_before_the_analyst_unless_switched_off(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    model = Checker(reject=1)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    check = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]["check"]
    assert model.checks == 2 and check["retried"] and check["mode"] == "warn"
    assert not any(i["code"] == "not_main_alarm" for i in check["issues"])  # corrected: no longer there


async def test_warn_without_the_correction_shows_the_verdict_as_it_is(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn", correct=False)
    model = Checker(reject=1)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    check = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]["check"]
    assert model.checks == 1 and not check["retried"] and any(i["code"] == "not_main_alarm" for i in check["issues"])


async def test_a_model_that_fails_while_correcting_does_not_lose_the_verdict(client, simulated, monkeypatch):  # noqa: F811
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Checker(down_after_check=True)) == "succeeded"
    verdict = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    assert verdict["summary"] and verdict["check"]["status"] == "issues" and not verdict["check"]["retried"]
    # It says that it is the earlier one, and an analyst decides.
    assert verdict["check"]["issues"][0]["code"] == "not_revised" and len(verdict["check"]["issues"]) > 1
    assert verdict["needs_analyst"]


class OddChecker(Checker):
    """A checker whose report cannot be read: cut at its length limit, or in a shape no reply has."""

    def __init__(self, choice: dict, times: int = 99):
        super().__init__()
        self.choice, self.times, self.rooms = choice, times, []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            if [t["function"]["name"] for t in body.get("tools") or []] == ["report_check"]:
                self.rooms.append(body.get("max_tokens") or body.get("max_completion_tokens"))
                if len(self.rooms) > self.times:
                    return await super().handle_async_request(request)
                return httpx.Response(200, json={"choices": [self.choice]})
        return await super().handle_async_request(request)


@pytest.mark.parametrize("choice", [
    {"finish_reason": "length", "message": {"content": None, "tool_calls": [{"id": "k", "function": {
        "name": "report_check", "arguments": '{"about_main_alarm": false, "unsupported": [{"statement": "Clo'}}]}},
    {"message": {"content": None, "tool_calls": [{"id": "k", "type": "function"}]}},
    {"message": None}], ids=["cut", "no function", "no message"])
async def test_a_report_that_cannot_be_read_is_no_passed_check(client, simulated, monkeypatch, choice):  # noqa: F811
    said = []
    monkeypatch.setattr(agent, "emit", lambda event, **f: said.append((event, f.get("error_code"))))
    w, run_id = await _start(client, "warn")
    checker = OddChecker(choice)
    assert await engine.run_analysis(uuid.UUID(run_id), transport=checker) == "succeeded"
    reasons = {code for event, code in said if event == "ai.verdict.check_unavailable"}
    if choice.get("finish_reason"):
        # Cut at the model's own limit: asked again once, with less reasoning; as long again, it is not read.
        assert checker.rooms[0] == 32_000 and reasons == {"reply_truncated"}
        assert len(checker.rooms) == 2 * sum(event == "ai.verdict.checked" for event, _ in said)
    else:
        assert len(checker.rooms) >= 2 and len(reasons) == 1 and None not in reasons
    check = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]["check"]
    assert check["judge"] == "unavailable" and check["reason"] in reasons


async def test_a_report_missing_once_is_read_at_the_second_try(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn")
    checker = OddChecker({"finish_reason": "stop", "message": {"content": "All fine."}}, times=1)
    checker.reject = 0
    assert await engine.run_analysis(uuid.UUID(run_id), transport=checker) == "succeeded"
    check = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]["check"]
    assert check["judge"] == "ok" and len(checker.rooms) >= 2


class DownAfterIncomplete(Fakes):
    """The model proposes a verdict without its severity and its events, then its server goes down."""

    proposed = False

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        if self.proposed:
            return httpx.Response(523, text="origin unreachable")
        got = await super().handle_async_request(request)
        data = got.json()
        call = data["choices"][0]["message"]["tool_calls"][0]["function"]
        if call["name"] == "propose_verdict":
            self.proposed = True
            args = json.loads(call["arguments"])
            call["arguments"] = json.dumps({**{k: v for k, v in args.items() if k not in ("severity", "events")},
                                            "outcome": "benign", "confidence": 0.99, "questions": [
                                                {**args["questions"][0], "status": "ruled_out"}]})
        return httpx.Response(200, json=data)


async def test_an_incomplete_verdict_is_not_lost_when_the_model_goes_down(client, simulated, monkeypatch):  # noqa: F811
    """It is an analyst's to decide, also where the policy approves benign verdicts on its own."""
    monkeypatch.setattr(engine, "RETRY_AFTER_S", 0)
    w, run_id = await _start(client, "warn")
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {"approval": {
        **t["effective"]["approval"], "source_updates": "automatic", "auto_min_confidence": 50}}})
    assert r.status_code == 200, r.text
    assert await engine.run_analysis(uuid.UUID(run_id), transport=DownAfterIncomplete()) == "succeeded"
    inv = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]
    verdict = inv["result"]["verdict"]
    assert verdict["outcome"] == "benign" and verdict["source_update"]["comment"] and verdict["severity"] is None
    assert verdict["check"]["judge"] == "unavailable"
    assert verdict["needs_analyst"] and inv["review_state"] == "needs_analyst"
