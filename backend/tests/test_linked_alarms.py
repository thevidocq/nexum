"""The alarms a verdict links: those found while investigating too, and always by their number in the texts."""

import json
import uuid

import httpx

from app.ai import engine
from app.investigation import verdict_check
from app.investigation.linked import LinkedAlarms, without
from tests.conftest import make_alarm, owner_conn, sign_in
from tests.test_ai import _provider, world
from tests.test_investigation import Fakes, _triage, simulated  # noqa: F401  (fixture)


def _linked(*refs) -> LinkedAlarms:
    return LinkedAlarms([{"key": f"ALARM-{n}", "alarm_id": str(uuid.uuid4()), "ref": r, "title": f"Title {n}"}
                         for n, r in enumerate(refs, 1)], True)


def test_a_key_in_a_text_becomes_the_incidents_number():
    linked = _linked("#1198", "#1205", None)
    given = {"summary": "ALARM-1 (#1198) and alarm-2 belong; ALARM-3 does not. No C2 and no ALARM-9, nor ALARM-12.",
             "evidence": [{"finding": "#1205 (ALARM-2) shares the hash."}],
             "chain": {"alarms": [{"key": "ALARM-1", "role": "Impact"}]}}
    named = linked.named(given)
    assert named["summary"] == ("#1198 and #1205 belong; “Title 3” does not. No C2 and no ALARM-9, nor ALARM-12.")
    assert named["evidence"][0]["finding"] == "#1205 shares the hash." and named["chain"] == given["chain"]


def test_a_linked_incident_the_comment_does_not_name_is_told():
    linked = _linked("#1198", "#120")
    chain = {"alarms": [{"key": "ALARM-1"}, {"key": "ALARM-2"}]}
    assert linked.not_named("Same attack as incident 1198; see 1205.", chain) == ["#120 (Title 2)"]
    assert linked.not_named("Incidents #1198 and #120.", chain) == [] == linked.not_named("None.", {"alarms": []})


def test_the_severity_is_raised_only_by_related_incidents():
    linked = _linked("#1198", "#120", None)
    linked.confirmed = [{"alarm_id": "c", "ref": "#77", "title": "In the case"}]
    chain = {"alarms": [{"key": "ALARM-1"}, {"key": "ALARM-3"}]}

    def raising(incidents, reason=""):
        found, other = linked.raising({"incidents": incidents, "reason": reason}, chain)
        return [x["title"] for x in found], other

    assert raising(["ALARM-1", "#77 (In the case)"]) == (["Title 1", "In the case"], [])
    assert raising(["“Title 3”"]) == (["Title 3"], [])  # without a number, by its title
    assert raising(["#120", "ALARM-2"]) == ([], ["#120", "ALARM-2"])  # assessed, not linked
    assert raising([], "Same host as #1198, which encrypted it.") == (["Title 1"], [])  # named in the reason only
    assert raising([], "Not #11980.") == ([], []) == raising(None)
    assert linked.raising(None, chain) == linked.raising({"incidents": "x"}, None) == ([], [])


class Finder(Fakes):
    """A model that meets a second host, looks for its alarms and links the one it finds; its first comment leaves the
    incident out."""

    def __init__(self, proves: bool = True):
        super().__init__()
        self.proves = proves  # cites the step that ties the alarm
        self.found: list[dict] = []
        self.sent_back: list[str] = []

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        results = [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
        if not results:
            name, args = "related_alarms", {"value": "OSL-WS-0087"}
        else:
            self.found = results[0]["alarms"]
            self.sent_back = [json.dumps(r) for r in results[1:]]
            keys = [a["key"] for a in self.found if "key" in a]
            ties = {"steps": [results[0]["step"]]} if self.proves else {}
            comment = "Ransomware on two hosts" + (f", see {keys[0]}." if len(self.sent_back) > 1 else ".")
            name, args = "propose_verdict", {
                "outcome": "true_positive_malicious", "confidence": 0.9, "summary": f"Same attack as {keys[0]}.",
                "analysis": "In order.", "evidence": [], "category": "ransomware_impact",
                "severity": {"value": "critical", "reason": "It encrypted a second host.",
                             "incidents": [keys[0] if len(self.sent_back) > 1 else "#9999"]}, "questions": [],
                "events": [{"title": "Rename", "status": "confirmed", "steps": [1, 2, 3]}],
                "source_update": {"comment": comment},
                "chain": {"role": "Impact", "alarms": [{"key": keys[0], "role": "Impact", **ties}]}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"t{len(results)}", "type": "function", "function": {
            "name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 9, "completion_tokens": 5}})


async def _found(client, model: Finder) -> tuple[dict, uuid.UUID, uuid.UUID]:
    w = world()
    with owner_conn() as c:
        c.execute("UPDATE connectors SET simulated = true, config = config || '{\"workspace_name\": \"bo-sentinel\"}' "
                  "WHERE id = %s", (w["k"],))
    other = make_alarm(w["tid"], w["bo"], w["k"], "Ransomware on OSL-WS-0087")  # shares nothing with the investigated one
    closed = make_alarm(w["tid"], w["bo"], w["k"], "An old closed one")
    with owner_conn() as c:
        for a, ref in ((other, "#1198"), (closed, "#1001")):
            c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s, %s, 'host', 'OSL-WS-0087')",
                      (w["tid"], a))
            c.execute("UPDATE alarms SET external_ref = %s WHERE id = %s", (ref, a))
        c.execute("UPDATE alarms SET state = 'closed', outcome = 'benign', closed_at = now() WHERE id = %s", (closed,))
    await sign_in(client, "admin@acme.test")
    pid = await _provider(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "provider": {"provider_id": pid}, "verdict_check": {"mode": "off"}}})
    run_id = (await client.post(f"/api/v1/alarms/{w['alarm']}/investigations")).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "succeeded"
    return w, other, closed


async def test_an_alarm_found_while_investigating_joins_the_case_to_verify(client, simulated):  # noqa: F811
    model = Finder()
    w, other, closed = await _found(client, model)
    assert {a["reference"]: "key" in a for a in model.found} == {"#1198": True, "#1001": False}
    with owner_conn() as c:  # the check of the verdict knows it too
        items = c.execute("SELECT data->'items' FROM investigation_steps WHERE kind = 'related'").fetchone()[0]
    assert {a["reference"]: a["linkable"] for a in items} == {"#1198": True, "#1001": False}
    # First the guidance of the threat it found, then what the verdict lacks.
    assert len(model.sent_back) == 2 and "another_threat" in model.sent_back[0]
    assert "#1198 (Ransomware on OSL-WS-0087)" in model.sent_back[1]
    verdict = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    assert verdict["summary"] == "Same attack as #1198." and verdict["source_update"]["comment"].endswith("see #1198.")
    assert "#9999" in model.sent_back[1]  # raised by an incident that is not related: sent back
    assert verdict["severity"]["change"] == "raised"
    assert verdict["severity"]["incidents"] == [{"alarm_id": str(other), "ref": "#1198", "title": "Ransomware on OSL-WS-0087"}]
    with owner_conn() as c:
        rows = dict(c.execute("SELECT id, (case_id, case_status)::text FROM alarms WHERE id = ANY(%s)",
                              ([w["alarm"], other, closed],)).fetchall())
        queued = c.execute("SELECT count(*) FROM ai_runs WHERE status = 'queued'").fetchone()[0]
    assert rows[w["alarm"]] == rows[other] and "to_verify" in rows[other] and rows[closed] == "(,)"
    assert queued == 0  # the linked alarm was assessed: no automatic follow-up


async def test_a_link_with_no_step_that_ties_it_is_not_one(client, simulated):  # noqa: F811
    model = Finder(proves=False)
    w, other, _ = await _found(client, model)
    assert any("chain.alarms.steps" in x and "#1198" in x for x in model.sent_back)  # asked for once
    assert sum("chain.alarms.steps" in x for x in model.sent_back) == 1
    verdict = (await client.get(f"/api/v1/alarms/{w['alarm']}/investigations")).json()[0]["result"]["verdict"]
    chain = verdict["chain"]
    assert chain["alarms"] == [] and [a["ref"] for a in chain["unproven"]] == ["#1198"]
    # Given to the verdict, so that no run is started for it again; not decided, and it raises nothing.
    assert str(other) in chain["offered"] and str(other) not in chain["assessed"]
    assert verdict["severity"]["incidents"] == []
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM cases").fetchone()[0] == 0  # a link without proof makes no case
        assert c.execute("SELECT count(*) FROM guardrail_events WHERE guardrail = 'proven_links'").fetchone()[0] == 1


def _tied(needs_proof: bool = True) -> LinkedAlarms:
    linked = _linked("#11", "#12", None)
    linked.needs_proof, linked.data = needs_proof, {3, 5}
    return linked


def test_a_link_cites_a_step_that_holds_data():
    linked = _tied()
    given = {"alarms": [{"key": "ALARM-1", "role": "R", "steps": [3, 9]}, {"key": "ALARM-2", "role": "R", "steps": [9]},
                        {"key": "ALARM-3", "role": "R"}]}
    chain = linked.chain(given)
    assert [(a["ref"], a["steps"]) for a in chain["alarms"]] == [("#11", [3])]
    assert [a["title"] for a in chain["unproven"]] == ["Title 2", "Title 3"]
    assert linked.untraced(given) == ["ALARM-2 (#12)", "ALARM-3 (Title 3)"]
    assert chain["assessed"] == [chain["alarms"][0]["alarm_id"]] and len(chain["offered"]) == 3
    # Given again without its steps, a link keeps those it had.
    assert linked.chain({"alarms": [{"key": "ALARM-1", "role": "R"}]})["alarms"][0]["steps"] == [3]
    # The guardrail off: every link counts, as given.
    off = _tied(False).chain(given)
    assert len(off["alarms"]) == 3 and off["unproven"] == []


def test_a_link_the_checker_finds_not_shown_is_for_an_analyst():
    linked = _tied()
    chain = linked.chain({"alarms": [{"key": "ALARM-1", "role": "R", "steps": [3]},
                                     {"key": "ALARM-2", "role": "R", "steps": [5]}]})
    first, second = (a["alarm_id"] for a in chain["alarms"])
    untied = linked.not_shown(chain, [{"incident": "#12 (Title 2)", "reason": "Only the same technique."},
                                      {"incident": "#99", "reason": "Unknown."}, "x"])
    assert untied == [{"alarm_id": second, "ref": "#12", "text": "Only the same technique."}]
    assert linked.not_shown(None, untied) == [] == linked.not_shown(chain, "x")
    issue = {"level": 2, "code": "link_not_shown", **untied[0]}
    assert "#12" in verdict_check.feedback([issue])
    check, taken = verdict_check.without_links({"issues": [issue], "status": "issues"})
    assert check == {"issues": [], "status": "ok"} and taken == [issue]
    verdict = {"chain": chain, "severity": {"to": "high", "incidents": [{"alarm_id": first}, {"alarm_id": second}]}}
    without(verdict, taken)
    assert [a["alarm_id"] for a in verdict["chain"]["alarms"]] == [first] and second not in verdict["chain"]["assessed"]
    assert verdict["chain"]["unproven"][0]["why"] == "Only the same technique."
    assert verdict["severity"]["incidents"] == [{"alarm_id": first}]


def test_an_alarm_taken_out_without_a_reason_gets_the_one_already_known():
    linked = LinkedAlarms([{"key": f"ALARM-{n}", "alarm_id": str(n), "ref": f"#1{n}", "title": "A title", "in_this_case": n != 5}
                           for n in range(1, 6)], True)
    chain = linked.chain({"alarms": [{"key": "ALARM-1", "role": "Impact"}], "left_out": []})
    comment = "#11 is the attack, unlike #12 and #13.\n- #13 comes from a known device; the scan is planned. See #15."
    got = linked.explained(chain, comment, [
        {"ref": "#12", "unlike": [{"ref": "#11", "reason": "A compliant device."}]}, {"ref": "#14", "unlike": []}])
    # Its own investigation's, then the sentence of the comment that is not about the attack; #14 is named by neither.
    assert got["left_out"] == [{"alarm_id": "2", "reason": "A compliant device."},
                               {"alarm_id": "3", "reason": "#13 comes from a known device;"}]
    assert linked.explained(None, comment, []) is None
    # One sentence for several: each has its piece, or the whole when it says the same of all.
    several = "On the same host, #12 documents a scan, #13 the change of the audit and #14 the beacon."
    assert [x["reason"] for x in linked.explained(chain, several, [])["left_out"]] == [
        "#12 documents a scan", "#13 the change of the audit", "#14 the beacon."]
    both = linked.explained(chain, "#12 and #13 come from known devices.", [])["left_out"]
    assert both[0]["reason"] == "#12 and #13 come from known devices."


def test_each_alarm_has_its_reason_and_the_comment_names_its_own_incident_too():
    linked = LinkedAlarms([{"key": f"ALARM-{n}", "alarm_id": str(n), "ref": r, "title": f"Title {n}", "in_this_case": n != 3}
                           for n, r in enumerate(("#11", "#12", "#13", None), 1)], True, own="#10 (Main)")
    given = {"alarms": [{"key": "ALARM-1", "role": "Impact", "reason": " Same host as ALARM-2 (step 2). "}],
             "left_out": [{"key": "alarm-2", "reason": "A planned scan."}, {"key": "ALARM-1", "reason": "Linked: ignored."},
                          {"key": "ALARM-9", "reason": "Unknown."}, {"key": "ALARM-4"}, "x"]}
    chain = linked.chain(given)
    assert chain["alarms"][0]["reason"] == "Same host as #12."
    assert chain["left_out"] == [{"alarm_id": "2", "reason": "A planned scan."}]
    assert linked.unexplained(given) == ["ALARM-4 (Title 4)"]  # not the one outside the case
    assert linked.unexplained(None) == [] == linked.unexplained({**given, "alarms": [{"key": "ALARM-4"}, {"key": "ALARM-1"}]})
    assert linked.not_named("See #11.", given) == ["#10 (Main)"] and linked.not_named("#10 and #11.", given) == []
    assert linked.not_named("Alone.", {"alarms": []}) == []  # it goes to its own incident only
    assert linked.chain({"left_out": "none"})["left_out"] == []
