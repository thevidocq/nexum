"""The classification says what the verdict says: what the steps show to be wrong in it is corrected, and the first text
kept beside it. The data is that of CASE-193: 15 connections in the classification, 40 in the rows."""

import json
import uuid

import httpx

from app.ai import engine
from app.investigation import corrections, verdict_check
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import _start
from tests.test_verdict_check_parts import ALARM, STEPS, TRIAGE, VERDICT, Reader

WHY = "Seguono 40 connessioni verso 91.208.6.40."


def test_only_what_is_wrong_is_replaced_and_the_first_text_stays():
    given = {"hypothesis": TRIAGE["hypothesis"], "rationale": "Nothing to correct: it has none.", "alarms": [
        {"incident": "#2205", "why": WHY}, {"incident": "#9999", "why": "No such alarm."},
        {"incident": "#2216", "why": TRIAGE["alarms"][0]["why"]}]}
    fixed = corrections.of(TRIAGE, given, "it")
    assert fixed == {"alarms": {"a2": WHY}}
    now = corrections.applied(TRIAGE, fixed)
    assert [a["why"] for a in now["alarms"]] == [TRIAGE["alarms"][0]["why"], WHY]
    assert now["before"] == {"alarms": {"a2": TRIAGE["alarms"][1]["why"]}} and "before" not in TRIAGE
    # Corrected again by a follow-up: the first text is still the one written before the queries.
    again = corrections.applied(now, {"hypothesis": "Altro.", "alarms": {"a2": "Seguono 41 connessioni."}})
    assert again["before"] == {"hypothesis": TRIAGE["hypothesis"], "alarms": {"a2": TRIAGE["alarms"][1]["why"]}}


def test_whatever_the_model_sends_is_read():
    for odd in (None, "none", [], {}, {"alarms": "none"}, {"alarms": ["x", {}]}, {"hypothesis": 3 * " "}):
        assert corrections.of(TRIAGE, odd, "it") == {}
    assert corrections.of(None, {"hypothesis": "x"}, "it") == {} and corrections.applied(TRIAGE, {}) is TRIAGE
    assert corrections.merged(None, "odd") == {}


def test_a_verdict_given_again_keeps_its_corrections():
    one = {"hypothesis": "A", "alarms": [{"incident": "#2205", "why": WHY}]}
    two = {"alarms": [{"incident": "#2216", "why": "Un accesso senza MFA."}, {"incident": "#2205", "why": "Altro."}]}
    fixed = corrections.of(TRIAGE, corrections.merged(one, two), "it")
    assert fixed == {"hypothesis": "A", "alarms": {"a1": "Un accesso senza MFA.", "a2": "Altro."}}


def test_a_value_invented_in_a_correction_is_found():
    bad = {**VERDICT, "classification": {"alarms": {"a2": "Verso 10.9.9.9."}}}
    assert [i.get("value") for i in verdict_check.rules(bad, ALARM, STEPS)] == ["10.9.9.9"]


class Correcting(Reader):
    """An investigator whose verdict corrects the classification's hypothesis."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        response = await super().handle_async_request(request)
        if request.url.host != "llm.local":
            return response
        body = json.loads(response.content)
        for call in body["choices"][0]["message"].get("tool_calls") or []:
            if call["function"]["name"] == "propose_verdict":
                args = json.loads(call["function"]["arguments"])
                call["function"]["arguments"] = json.dumps({**args, "classification": {"hypothesis": "A stolen session."}})
        return httpx.Response(response.status_code, json=body)


async def _latest(client, w) -> dict:
    return (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]


async def test_the_correction_is_on_the_classification_and_the_checker_reads_it(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn")
    model = Correcting()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    inv = await _latest(client, w)
    triage = next(s for s in inv["steps"] if s["kind"] == "triage")["data"]
    assert triage["hypothesis"] == "A stolen session." and triage["before"] == {"hypothesis": "Account takeover."}
    assert triage["stage"] == "classification" and "classification" not in inv["result"]["verdict"]
    assert all("A stolen session." in r.split("CLASSIFICATION (as")[1].split("EVIDENCE:")[0] for r in model.read)


async def test_without_a_correction_the_classification_stays_as_it_was(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Reader()) == "succeeded"
    triage = next(s for s in (await _latest(client, w))["steps"] if s["kind"] == "triage")["data"]
    assert triage["hypothesis"] == "Account takeover." and "before" not in triage


async def test_a_follow_up_corrects_the_classification_of_its_investigation(client, simulated):  # noqa: F811
    w, run_id = await _start(client, "warn")
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Reader()) == "succeeded"
    r = await client.post(f"/api/v1/alarms/{w['alarm']}/investigations", json={"request": "Was the session stolen?"})
    assert r.status_code < 300, r.text
    assert await engine.run_analysis(uuid.UUID(r.json()["id"]), transport=Correcting()) == "succeeded"
    runs = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()
    [triage] = [s["data"] for run in runs for s in run["steps"] if s["kind"] == "triage"]
    assert triage["hypothesis"] == "A stolen session." and triage["before"] == {"hypothesis": "Account takeover."}
