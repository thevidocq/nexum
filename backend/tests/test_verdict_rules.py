"""What the rules of the verdict check take for a value of the data (app.investigation.verdict_check, linked)."""

import asyncio
import json

import pytest

from app.ai.prompts import ORIGINAL
from app.investigation import agent, linked, verdict_check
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
                  {"reclassification_reason": "Because of 6.6.6.6."}, {"classification": {"hypothesis": "From 6.6.6.6."}}):
        assert _invented("fine.", _step("a"), **extra) == ["6.6.6.6"], extra


@pytest.mark.parametrize("said", [
    "Check it on https://www.virustotal.com.", "Block 10.0.0.0/8 at the firewall.", "Block 10.0.7.9.", "Write to soc@acme.it.",
    r"Collect C:\Windows\System32\winevt\Logs\Security.evtx.", r"Check HKLM\Software\Microsoft\Windows\CurrentVersion\Run."])
def test_an_advice_may_name_what_no_step_showed(said):
    assert _invented("fine.", _step("a"), recommendations=[said]) == []


def test_the_values_of_a_windows_event_are_read_as_written():
    raw = json.dumps({"Message": "Account Name:\t\tbob@acme.it\r\nSource Network Address:\t10.0.0.5\r\nWorkstation:\r\n"
                                 "host.acme.local", "Query": "a=1.2.3.4", "Path": r"C:\new\tool.exe",
                      "Link": "https://proxy.acme.it/?u=https%3A%2F%2Fevil.com%2Fa"}).replace("=1.2", "\\u003d1.2")
    said = r"bob@acme.it from 10.0.0.5 on host.acme.local, 1.2.3.4, `C:\new\tool.exe`, evil.com"
    assert _invented(said, alarm={**ALARM, "raw": raw}) == []
    assert _invented(said, _step(r"C:\new\tool.exe", raw)) == []


@pytest.mark.parametrize("cell", [
    r"[2026-12-30 10:00:01] proc=C:\temp\new.exe pid=4", r"[INFO] C:\temp\new.exe", r"[IO.File]::ReadAllText('C:\temp\new.exe')",
    json.dumps({"_raw": json.dumps({"p": r"C:\temp\new.exe", "m": "Account:\tbob@acme.it"})}),
    json.dumps({"_raw": json.dumps({"p": r"C:\temp\new.exe", "m": "Account:\tbob@acme.it", "x": "y" * 50})})[:-20]])
def test_a_text_with_backslashes_is_read_as_what_it_is(cell):
    assert _invented(r"It ran C:\temp\new.exe.", _step(cell)) == []
    if "bob" in cell:
        assert _invented("By bob@acme.it.", _step(cell)) == []


def test_a_defanged_address_cut_short_is_its_beginning():
    assert _invented("From hxxps://evil[.]com/qqqq… today", _step("https://evil.com/" + "q" * 80)) == []


def test_a_value_shortened_by_the_verdict_is_its_beginning():
    given = _step(HASH, "https://evil.com/" + "q" * 80)
    assert _invented(f"{HASH[:32]}… and https://evil.com/{'q' * 20}...", given) == []
    assert _invented(f"{HASH[:32]} was seen", given) == [HASH[:32]]
    assert _invented(f"{HASH} and 10.0.0.5", _step(f"SHA256_{HASH}", "ip10.0.0.5")) == []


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
    known = _linked()
    given = {"alarms": [{"key": "ALARM-1"}, {"key": "ALARM-2"}], "left_out": []}
    assert known.raising({"reason": "There were 12 failed logons at 7:30 from 10.0.7.1."}, given)[0] == []
    assert [x["ref"] for x in known.raising({"reason": "Raised by #12 and incident 7."}, given)[0]] == ["#12", "#7"]
    assert len(known.not_named("Host hit 12 times at 7:00.", given)) == 2
    nothing = known.explained(known.chain({"alarms": [], "left_out": []}), "In 12 minutes 300 files were renamed.", [])
    assert nothing["left_out"] == []
    said = known.explained(known.chain({"alarms": [], "left_out": []}),
                            "#120 is a newsletter sent by mail, #12 is a rule made by the user.", [])
    assert {x["alarm_id"]: x["reason"] for x in said["left_out"]} == {
        "a": "#12 is a rule made by the user.", "c": "#120 is a newsletter sent by mail"}


@pytest.mark.parametrize(("said", "name"), [
    ("incidenti 12 e 13", "#13"), ("incident 12, 13 and 14", "#14"), ("incident no. 12", "#12"), ("incident number 12", "#12"),
    ("incidente numero 12", "#12"), ("incident (12)", "#12"), ("incident **12**", "#12"), ("Incident ID 812", "#812"),
    ("caso n. 812", "#812"), ("11980/11981", "#11981"), ("11980/11981", "#11980"), ("id:11980", "#11980"), ("INC-12", "INC-12"),
    ("Incidenti 812 (Scansione) e 813 (Mail)", "#813"), ("incidenti 11 o 12", "#12"), ("incidents 11 or 12", "#12"),
    ("incidenti dal 11 al 12", "#12"), ("alerts: 12, 13", "#13"), ("ticket 812", "#812"),
    ("Together with 11980 it shows", "#11980"), ("**#12**", "#12"), ("#12 e #13", "#13"), ("incidents 12 and 13", "#13")])
def test_an_incident_named_in_a_text(said, name):
    assert linked.names_incident(said, name)


@pytest.mark.parametrize(("said", "name"), [
    ("12 failed logons", "#12"), ("at 12:30", "#12"), ("10.0.7.1", "#7"),
    ("in this case 12 hosts", "#12"), ("in 12 minutes", "#12"),
    ("30/12/2026", "#2026"), ("2026-12-30", "#2026"), ("After 11980.5 s", "#11980"),
    ("1.11980", "#11980"), ("the alarm at 7:30", "#7"),
    ("12%", "#12"), ("#120", "#12"), ("/24 and 12 alarms", "#12")])
def test_a_number_that_is_no_incident(said, name):
    assert not linked.names_incident(said, name)


def test_the_incidents_of_a_list_need_no_more_than_their_number():
    given = {"alarms": [{"key": "ALARM-1"}, {"key": "ALARM-2"}]}
    found, unknown = _linked().raising({"incidents": ["12", 7, "99"], "reason": ""}, given)
    assert [x["ref"] for x in found] == ["#12", "#7"] and unknown == ["99"]


def test_the_reason_of_an_alarm_ends_where_the_next_one_begins():
    known = _linked()
    said = known.explained(known.chain({"alarms": [], "left_out": []}), "Incident 12 is a scan, incident 120 is spam.", [])
    assert {x["alarm_id"]: x["reason"] for x in said["left_out"]} == {"a": "12 is a scan", "c": "120 is spam."}


def test_the_roles_carry_the_number_of_the_incident_too():
    chain = _linked().chain({"role": "before ALARM-2", "alarms": [{"key": "ALARM-1", "role": "follows ALARM-2"}]})
    assert (chain["role"], chain["alarms"][0]["role"]) == ("before #7", "follows #7")


def test_a_part_removed_because_the_check_asked_stays_out():
    had = {"summary": "s", "events": [1], "recommendations": ["r"], "evidence": [1],
           "chain": {"role": None, "alarms": [{"key": "ALARM-1"}], "left_out": []}}
    given = {"summary": "", "events": [], "recommendations": [], "evidence": [],
             "chain": {"role": None, "alarms": [], "left_out": []}}

    def after(*codes):
        return agent._completed(had, given, agent._removable({"issues": [{"code": c} for c in codes]}))

    assert agent._completed(had, given) == had  # a part was missing: an empty one was forgotten
    assert after() == after("main_alarm_absent") == had
    assert after("unsupported") == {**had, "events": [], "recommendations": []}  # never a link: an alarm would leave its case
    assert after("evidence_without_step") == {**had, "evidence": []}
    without = {**given, "chain": {"alarms": [], "left_out": [{"key": "ALARM-1", "reason": "Another host."}]}}
    assert agent._completed(had, without)["chain"] == without["chain"]  # no longer linked, and said why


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


def test_a_long_analysis_of_another_alarm_loses_its_last_findings():
    step = {"seq": 2, "of_alarm": "#12", "alarm_step": 4, "kind": "analysis", "status": "ok",
            "data": {"ref": "#12", "evidence": [f"{n} " + "f" * 700 for n in range(18)]}}
    [item] = json.loads(verdict_check.evidence([step], True))
    assert item["of_alarm"] == "#12" and item["evidence_shown"] == len(item["evidence"]) > 9
    step = {**step, "kind": "query", "data": {"sample": [["x" * 20_000]], "text": "t"}}
    [item] = json.loads(verdict_check.evidence([step], True))
    assert (item["of_alarm"], item["alarm_step"]) == ("#12", 4)
