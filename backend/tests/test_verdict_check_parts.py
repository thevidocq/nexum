"""The checker reads all that the analyst reads. The data is that of a real case of the simulator (CASE-193): its verdict
passed the check with a question left open that a step answered, a sign-in said to use MFA that did not, 15 connections
where the rows said 40, a domain looked for among the addresses, and English words in the Italian comment."""

import json
import uuid

import httpx

from app.ai import engine
from app.investigation import verdict_check
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_verdict_check import Checker, _start

ALARM = {"title": "Encoded PowerShell command executed on COR-WS-041", "entities": [
    {"type": "account", "value": "g.donati@cantieriortona.it"}, {"type": "host", "value": "COR-WS-041"}]}
LAPTOP = "LAP-G-DONATI (registered, compliant), Edge on Windows 11"
STEPS = [
    {"seq": 18, "kind": "query", "status": "ok", "data": {
        "purpose": "External connections", "row_count": 2,
        "query": 'CommonSecurityLog | where DestinationIP in ("91.208.6.40") or DestinationIP has "files-share.xyz"',
        "columns": ["SourceHostName", "DestinationIP", "Connections"],
        "sample": [["COR-RDS02", "91.208.6.40", 40], ["COR-WS-041", "91.208.6.77", 40]]}},
    {"seq": 20, "kind": "query", "status": "ok", "data": {
        "purpose": "Devices of g.donati", "row_count": 3,
        "columns": ["IPAddress", "City", "DeviceDetail", "AuthenticationRequirement", "FirstEvent"],
        "sample": [["45.141.9.60", "Frankfurt", LAPTOP, "singleFactorAuthentication", "2026-12-26T01:04:00Z"],
                   ["45.141.9.60", "Frankfurt", LAPTOP, "multiFactorAuthentication", "2026-12-23T01:02:00Z"],
                   ["10.70.3.66", "Pescara", LAPTOP, "multiFactorAuthentication", "2026-12-19T03:35:00Z"]]}}]
OPEN = "Gli accessi da Francoforte e dalla località abituale usano lo stesso dispositivo?"
VERDICT = {"outcome": "true_positive_malicious", "summary": "Campagna malevola su COR-WS-041.", "events": [],
           "source_update": {"comment": "Azioni recommended: isolare COR-WS-041."},
           "questions": [{"question": OPEN, "status": "inconclusive", "answer": "Manca un accesso abituale.", "steps": [21]}],
           "evidence": [{"n": 1, "finding": "Due host contattano gli stessi indirizzi.", "steps": [18]}],
           "recommendations": ["Reimpostare le credenziali di g.donati."]}
TRIAGE = {"hypothesis": "Phishing con documento Word.", "category": "malware_execution", "alarms": [
    {"alarm_id": "a1", "ref": "#2216", "title": "Impossible travel activity", "outcome": "benign",
     "why": "I due accessi delle 01:02 e 01:04 usano MFA."},
    {"alarm_id": "a2", "ref": "#2205", "title": "Encoded PowerShell", "why": "Seguono 15 connessioni verso 91.208.6.40."}]}


def _read(**more) -> str:
    return verdict_check.judge_messages(VERDICT, ALARM, STEPS, "Italian", True, **more)[1]["content"]


def _said() -> str:
    return verdict_check.judge_messages(VERDICT, ALARM, STEPS, "Italian", True)[0]["content"]


def test_the_checker_is_given_what_it_needs_to_find_each_error():
    said = _read(triage=TRIAGE)
    parts, rest = said.split("ACTIONS OF THE VERDICT:\n")[1].split("\n\nCLASSIFICATION (as the analyst reads it):\n")
    classified, steps = rest.split("\n\nEVIDENCE:\n")
    given = json.loads(parts)
    assert given["questions"][0] == {k: VERDICT["questions"][0][k] for k in ("question", "status", "answer", "steps")}
    assert given["findings"][0]["steps"] == [18] and given["recommendations"] == VERDICT["recommendations"]
    assert [a["why"] for a in json.loads(classified)["alarms"]] == [a["why"] for a in TRIAGE["alarms"]]
    rows = {s["step"]: s for s in json.loads(steps)}
    assert rows[20]["rows"][0][3] == "singleFactorAuthentication" and rows[18]["rows"][0][2] == 40
    assert 'DestinationIP has "files-share.xyz"' in rows[18]["query"] and "Azioni recommended" in said
    assert "CLASSIFICATION (as" not in _read()  # none known


def test_the_checker_sees_where_each_related_alarm_stands():
    """A verdict that said "#12, closed as malicious" was reported as not shown by the data."""
    step = {"seq": 21, "kind": "related", "status": "ok", "data": {"value": "g.donati", "count": 1, "items": [
        {"id": "x", "reference": "#12", "title": "T", "severity": "high", "state": "closed", "outcome": "true_positive_malicious",
         "matched_as": "account", "matched_value": "g.donati@cantieriortona.it", "first_event_at": "2026-12-26T01:04:00Z",
         "linkable": False}]}}
    alarm = json.loads(verdict_check.evidence([step], True))[0]["alarms"][0]
    assert (alarm["severity"], alarm["state"], alarm["outcome"]) == ("high", "closed", "true_positive_malicious")
    assert alarm["matched_value"] == "g.donati@cantieriortona.it"
    assert alarm["can_be_linked"] is False and "`can_be_linked` false" in _said()
    del step["data"]["items"][0]["linkable"]  # a step from before
    assert "can_be_linked" not in json.loads(verdict_check.evidence([step], True))[0]["alarms"][0]


def test_long_parts_stay_valid_json_and_say_what_is_left_out():
    many = {**VERDICT, "evidence": [{"n": n, "finding": f"{n} " + "x" * 900, "steps": [18]} for n in range(20)]}
    text = verdict_check.parts(many)
    assert len(text) <= verdict_check.PARTS_CHARS
    given = json.loads(text)
    assert given["questions"] and given["left_out_for_length"] == 20 - len(given["findings"]) > 0


def test_the_steps_give_way_to_the_new_parts():
    steps = [{"seq": n, "kind": "query", "status": "ok", "data": {"row_count": 40, "sample": [["y" * 60]] * 40}}
             for n in range(40)]
    short, long = ({**VERDICT, "evidence": [{"n": 1, "finding": "z" * size, "steps": [1]}]} for size in (10, 8000))
    a, b = (len(verdict_check.judge_messages(v, ALARM, steps, "Italian", True)[1]["content"]) for v in (short, long))
    assert b - a < 4000  # not 8,000 more


def test_invented_values_are_looked_for_in_findings_and_answers():
    bad = {**VERDICT, "questions": [{**VERDICT["questions"][0], "answer": "Da 10.9.9.9."}],
           "evidence": [{"n": 1, "finding": "Contatta evil-c2.net.", "steps": [18]}]}
    assert {i["value"] for i in verdict_check.rules(bad, ALARM, STEPS)} == {"10.9.9.9", "evil-c2.net"}
    assert verdict_check.rules(VERDICT, ALARM, STEPS) == []


def test_words_in_another_language_are_an_issue_in_the_comment_and_minor_elsewhere():
    word = {"words": "Azioni recommended", "correction": "Azioni raccomandate", "where": "comment"}
    issues, minor = verdict_check.judge_issues({"about_main_alarm": True, "unsupported": [], "wording": [
        word, dict(word), {"words": "Resultano", "correction": "Risultano", "where": "other"},
        {"words": "malware", "correction": "malware", "where": "comment"}, {"words": "x"}, "odd"]})
    assert issues == [{"level": 2, "code": "wording", "text": "«Azioni recommended» → «Azioni raccomandate»"}]
    assert minor == [{"level": 2, "code": "wording", "text": "«Resultano» → «Risultano»"}]
    assert "Not in the report's language" in verdict_check.feedback(issues)
    assert verdict_check.judge_issues({"about_main_alarm": True, "unsupported": [], "wording": "none"}) == ([], [])


class Reader(Checker):
    """A checker that says what it was given."""

    def __init__(self):
        super().__init__(reject=0)
        self.read: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "llm.local":
            body = json.loads(request.content)
            if [t["function"]["name"] for t in body.get("tools") or []] == ["report_check"]:
                self.read.append(body["messages"][-1]["content"])
        return await super().handle_async_request(request)


async def test_an_investigation_gives_its_classification_and_answers_to_the_checker(client, simulated):  # noqa: F811
    _, run_id = await _start(client, "warn")
    model = Reader()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    assert model.read and all('"questions": [{"question"' in r and "CLASSIFICATION (as" in r for r in model.read)
