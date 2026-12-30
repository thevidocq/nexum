"""The verdict of a case is checked against the data of its alarms, not only their conclusions (app.investigation.alarm_steps).
As in CASE-193: a sign-in told as MFA whose row said single factor, and a count of the first minutes told as the total."""

import json
import uuid

import httpx
from psycopg.types.json import Json

from app.ai import engine
from app.investigation import verdict_check
from tests.conftest import owner_conn
from tests.test_case_analyses import Agent, _mixed, _runs, _start
from tests.test_investigation import simulated  # noqa: F401  (fixture)

SIGN_INS = {"purpose": "Sign-ins", "query": "SigninLogs", "columns": ["At", "Factor"], "row_count": 2,
            "sample": [["01:02", "multiFactorAuthentication"], ["01:04", "singleFactorAuthentication"]],
            "start": "2026-12-26T00:30:00Z", "end": "2026-12-26T02:00:00Z"}

PERIOD = "[searched: 2026-12-26 00:30 to 2026-12-26 02:00 UTC]"


class Reader(Agent):
    """Keeps what the checker was given."""

    def __init__(self):
        super().__init__()
        self.read: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            if [t["function"]["name"] for t in body.get("tools") or []] == ["report_check"]:
                self.read.append(body["messages"][-1]["content"])
        return await super().handle_async_request(request)


def _found(run: dict) -> None:
    """The investigation of the alarm read two sign-ins, cited them, and ran a query that it did not cite."""
    verdict = {**run["result"]["verdict"], "evidence": [{"n": 1, "finding": "Two sign-ins with MFA.", "steps": [90]}],
               "events": [], "questions": [
                   {"question": "Was MFA used?", "status": "confirmed", "answer": "By one of the two.", "steps": [90]},
                   {"question": "Is the address known?", "status": "inconclusive", "answer": "Not looked up."}],
               "check": {"status": "issues", "issues": [{"level": 2, "code": "unsupported", "text": "«Both with MFA»: one."},
                                                        {"level": 1, "code": "main_alarm_absent"}]}}
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET result = %s WHERE id = %s", (Json({**run["result"], "verdict": verdict}), run["id"]))
        for seq, data in ((90, SIGN_INS), (91, {**SIGN_INS, "purpose": "Not cited"})):
            c.execute("INSERT INTO investigation_steps (id, tenant_id, alarm_id, run_id, seq, kind, status, data, version) "
                      "SELECT %s, tenant_id, alarm_id, id, %s, 'query', 'ok', %s, 1 FROM ai_runs WHERE id = %s",
                      (uuid.uuid4(), seq, Json(data), run["id"]))


async def test_the_checker_of_a_case_reads_the_rows_behind_its_alarms(client, simulated):  # noqa: F811
    _, a, _ = await _mixed(client)
    lead = await _start(client, a["Travel"])
    agent = Reader()
    assert await engine.run_analysis(lead, transport=agent) == "waiting"
    for p in _runs("r.trigger = 'case'"):
        assert await engine.run_analysis(p["id"], transport=agent) == "succeeded"
    travel = next(p for p in _runs("r.trigger = 'case'") if p["title"] == "Travel")
    _found(travel)
    agent.read.clear()
    assert await engine.run_analysis(lead, transport=agent) == "succeeded"

    steps = json.loads(agent.read[-1].split("\n\nEVIDENCE:\n")[1])
    [behind] = [s for s in steps if "of_alarm" in s]  # the one cited, of the alarm; no number of this investigation
    assert behind["alarm_step"] == 90 and "step" not in behind and behind["purpose"] == "Sign-ins"
    assert behind["period"] == {"from": SIGN_INS["start"], "to": SIGN_INS["end"]}
    assert "singleFactorAuthentication" in json.dumps(behind)
    # The case is given what the alarm's investigation verified, and what its check did not support.
    given = next(x for x in agent.given["case"]["analyses"] if x["title"] == "Travel")
    assert given["answers"] == [{"question": "Was MFA used?", "status": "confirmed", "answer": f"By one of the two. {PERIOD}"}]
    assert given["evidence"] == [f"Two sign-ins with MFA. {PERIOD}"]
    assert given["check_issues"] == ["«Both with MFA»: one."] and given["open_questions"] == ["Is the address known?"]


def test_the_steps_behind_the_alarms_stay_when_not_all_fit():
    def step(n, **more):
        return {"seq": n, "kind": "query", "status": "ok", "data": {"row_count": 40, "sample": [["x" * 60]] * 40}, **more}
    behind = {**step(None), "of_alarm": "#2216", "alarm_step": 14}
    out = json.loads(verdict_check.evidence([behind, *(step(n) for n in range(1, 41))], True))
    assert [s["alarm_step"] for s in out if s.get("of_alarm") and "rows" in s] == [14]
    assert out[0]["left_out_for_length"] and out[-1]["step"] == 40
