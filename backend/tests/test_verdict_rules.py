"""What the rules of the verdict check take for a value of the data (app.investigation.verdict_check, linked)."""

import asyncio
import json

import pytest

from app.ai.prompts import ORIGINAL
from app.investigation import agent, verdict_check
from app.investigation.linked import LinkedAlarms

HASH = "3f786850e387550fdab836ed7e6dc881de23001b7e2a7f3a6d5a2e4e1a2b3c4d"
ALARM = {"title": "t", "entities": [{"type": "host", "value": "OSL-WS-0012.osl.local"}]}


def _step(*cells, **data):
    return {"seq": 3, "kind": "query", "status": "ok", "data": {"row_count": 1, "sample": [list(cells)], **data}}


def _invented(said, *steps, alarm=ALARM, **verdict):
    issues = verdict_check.rules({"summary": f"OSL-WS-0012: {said}", **verdict}, alarm, list(steps))
    return [i["value"] for i in issues if i["code"] == "unknown_value"]


@pytest.mark.parametrize("said", [
    r"The binary `C:\Temp\a.exe` ran.", r"It ran (C:\Temp\a.exe).", r"It ran `C:\Temp\a.exe -k`, then stopped.",
    r"It wrote `HKLM\Software\Run\Evil`.", "It called **https://evil.example.com/a**.", r"**C:\Temp\a.exe**"])
def test_a_value_in_markdown_or_brackets_is_the_value(said):
    assert _invented(said, _step(r"C:\Temp\a.exe -k", r"HKLM\Software\Run\Evil", "https://evil.example.com/a")) == []


def test_a_path_of_the_original_event_or_of_a_json_cell_is_in_the_data():
    said = r"It ran C:\Users\bob\AppData\x.exe."
    escaped = r'{"CommandLine": "C:\\Users\\bob\\AppData\\x.exe -k"}'
    assert _invented(said, alarm={**ALARM, "raw": escaped}) == []
    assert _invented(said, _step(escaped)) == []
    assert _invented(said, _step(r'{"CommandLine": "C:\\Users\\bob\\AppData\\y.exe"}')) == [r"C:\Users\bob\AppData\x.exe"]


@pytest.mark.parametrize(("said", "given"), [
    ("91.51.205.25", "91.51.205.251"), ("10.0.0.1", "110.0.0.12"), ("evil.com", "notevil.com"), (HASH[:40], HASH),
    ("russo@acme.it", "e.russo@acme.it"), (r"C:\Temp\a.ex", r"C:\Temp\a.exe")])
def test_a_value_mistyped_or_cut_is_not_in_the_data(said, given):
    assert _invented(f"from {said} today", _step(given)) == [said]


@pytest.mark.parametrize(("said", "given"), [
    ("91.51.205.251", "91.51.205.251:443"), ("microsoft.com", "login.microsoft.com"), ("e.russo", "OSL\\e.russo"),
    ("acme.it", "e.russo@acme.it"), (r"C:\Temp", r"C:\Temp\a.exe"), ("evil.com", "https://evil.com/a")])
def test_a_part_that_is_a_value_by_itself_is_in_the_data(said, given):
    assert _invented(f"from {said} today", _step(given)) == []


def test_every_text_of_the_verdict_is_read():
    for extra in ({"evidence": [{"n": 1, "finding": "From 6.6.6.6.", "steps": [3]}]},
                  {"recommendations": ["Block 6.6.6.6."]}, {"questions": [{"question": "q", "answer": "By 6.6.6.6."}]},
                  {"reclassification_reason": "Because of 6.6.6.6."}):
        assert _invented("fine.", _step("a"), **extra) == ["6.6.6.6"], extra
    # A page to open is an advice, not a value of the data.
    assert _invented("fine.", _step("a"), recommendations=["Check it on https://www.virustotal.com."]) == []


@pytest.mark.parametrize(("entity", "said", "named"), [
    (("host", "OSL-WS-0012.osl.local"), "OSL-WS-0012 ran it", True), (("ip", "2001:0db8:0000::17"), "From 2001:db8::17", True),
    (("ip", "10.1.1.1"), "From 10[.]1[.]1[.]1", True), (("account", "adm"), "The administrator did", False),
    (("account", "OSL\\e.russo"), "e.russo signed in", True), (("account", "e.russo@acme.it"), "e.russo signed in", True)])
def test_the_main_alarm_is_named_in_any_of_its_forms(entity, said, named):
    alarm = {"title": "t", "entities": [{"type": entity[0], "value": entity[1]}]}
    codes = [i["code"] for i in verdict_check.rules({"summary": said}, alarm, [_step("10.1.1.1", "2001:db8::17")])]
    assert ("main_alarm_absent" not in codes) is named


def test_invented_values_never_hide_the_other_rules():
    said = " ".join(f"6.6.6.{n}" for n in range(1, 15))
    codes = {i["code"] for i in verdict_check.rules({"summary": said, "evidence": [{"n": 1, "finding": "x", "steps": []}]},
                                                    ALARM, [_step("a")])}
    assert codes == {"unknown_value", "main_alarm_absent", "evidence_without_step"}


def _linked():
    return LinkedAlarms([{"key": "ALARM-1", "alarm_id": "a", "ref": "#12", "title": "Rule", "in_this_case": True},
                         {"key": "ALARM-2", "alarm_id": "b", "ref": "#7", "title": "Scan", "in_this_case": True},
                         {"key": "ALARM-3", "alarm_id": "c", "ref": "#120", "title": "Mail", "in_this_case": True}], True)


def test_a_number_of_a_sentence_is_no_incident():
    linked = _linked()
    given = {"alarms": [{"key": "ALARM-1"}, {"key": "ALARM-2"}], "left_out": []}
    assert linked.raising({"reason": "There were 12 failed logons at 7:30 from 10.0.7.1."}, given)[0] == []
    assert [x["ref"] for x in linked.raising({"reason": "Raised by #12 and incident 7."}, given)[0]] == ["#12", "#7"]
    assert len(linked.not_named("Host hit 12 times at 7:00.", given)) == 2
    nothing = linked.explained(linked.chain({"alarms": [], "left_out": []}), "In 12 minutes 300 files were renamed.", [])
    assert nothing["left_out"] == []
    said = linked.explained(linked.chain({"alarms": [], "left_out": []}),
                            "#120 is a newsletter sent by mail, #12 is a rule made by the user.", [])
    assert {x["alarm_id"]: x["reason"] for x in said["left_out"]} == {
        "a": "#12 is a rule made by the user.", "c": "#120 is a newsletter sent by mail"}


def test_a_long_number_alone_is_the_incident():
    linked = LinkedAlarms([{"key": "ALARM-1", "alarm_id": "a", "ref": "#11980", "title": "Rule"}], True)
    given = {"alarms": [{"key": "ALARM-1"}]}
    assert linked.not_named("Together with 11980 it shows the theft.", given) == []
    assert linked.not_named("After 11980.5 seconds, at 1.11980.", given) != []


def test_the_roles_carry_the_number_of_the_incident_too():
    chain = _linked().chain({"role": "before ALARM-2", "alarms": [{"key": "ALARM-1", "role": "follows ALARM-2"}]})
    assert (chain["role"], chain["alarms"][0]["role"]) == ("before #7", "follows #7")


def test_a_part_removed_after_the_check_stays_out():
    had = {"summary": "s", "events": [1], "recommendations": ["r"], "evidence": [1],
           "chain": {"role": None, "alarms": [{"key": "ALARM-1"}], "left_out": []}}
    given = {"summary": "", "events": [], "recommendations": [], "evidence": [],
             "chain": {"role": None, "alarms": [], "left_out": []}}
    assert agent._completed(had, given) == had  # a part was missing: an empty one was forgotten
    after = agent._completed(had, given, removable=("events", "recommendations", "chain"))
    assert after == {**given, "summary": "s", "evidence": [1]}
    assert agent._completed(had, {"summary": "t"}, removable=("chain",)) == {**had, "summary": "t"}  # not given: as before


def test_the_references_go_from_the_comment_not_from_a_command():
    said = "Seen in the logs [1, 2]. It ran `$parts = $line.Split(',')[1]`.\n```\n{\"ids\": [2]}\n```\nEnd [3]."
    assert agent._for_source(said, 3) == ("Seen in the logs. It ran `$parts = $line.Split(',')[1]`.\n```\n{\"ids\": [2]}\n```\n"
                                          "End.")


async def test_two_steps_stored_at_once_keep_their_own_number(monkeypatch):
    """The number of a step is its own, also when another one (an answer of Mentis) is stored meanwhile."""
    from contextlib import asynccontextmanager
    from types import SimpleNamespace

    class Slow:
        def add(self, _step):
            pass

        async def commit(self):
            await asyncio.sleep(0.01)

    @asynccontextmanager
    async def scope(*_a):
        yield Slow()

    monkeypatch.setattr(agent, "session_scope", scope)
    runner = agent.InvestigationRunner(SimpleNamespace(id="r", tenant_id="t", alarm_id="a", question=None, case_id=None))
    first, second = await asyncio.gather(runner.add_step("context", {}), runner.add_step("related", {}))
    assert (first, second) == (1, 2)


def test_the_checker_is_given_the_comment_and_records_that_are_json():
    verdict = {"summary": "s" * 1500, "analysis": "a" * 11000, "source_update": {"comment": "THE COMMENT"},
               "events": [{"title": "e" * 200, "entities": ["x" * 100] * 8}] * 6}
    raw = json.dumps({"filler": "z" * 9000, "last": "LAST FIELD"})
    said = verdict_check.judge_messages(verdict, {**ALARM, "raw": raw}, [], "English", True, ORIGINAL, 32_000)[1]["content"]
    assert "THE COMMENT" in said and "LAST FIELD" in said
    records = [{"text": "r" * 3000, "n": n} for n in range(10)]
    step = {"seq": 1, "kind": "lookup", "status": "ok", "data": {"records": records}}
    [item] = json.loads(verdict_check.evidence([step], True))
    assert 0 < len(item["records"]) < 10 and item["records_shown"] == len(item["records"])
