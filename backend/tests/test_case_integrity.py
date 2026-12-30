"""What must hold for a case whatever happens around it: a decision is the analyst's, a verdict decides only what it was
given, and no action leaves an alarm, a case or a verdict that nobody can work on."""

import asyncio
import datetime as dt
import json
import uuid

import pytest

from app.ai import engine, standing, turns
from app.cases import analyses, chains, grouping
from app.core.db import session_scope
from app.investigation import review
from app.models import Alarm, Case
from tests.conftest import owner_conn, sign_in
from tests.test_case_analyses import Agent, _mixed, _runs, _start
from tests.test_case_grouping import _alarm, _case, _group, _row, _set, _world
from tests.test_case_own_life import _add_run, _judged, _take_out
from tests.test_investigation import simulated  # noqa: F401  (fixture)

C = "/api/v1/cases"
H = {"X-Nexum-Client": "web"}


def _sql(query, *args):
    with owner_conn() as c:
        cur = c.execute(query, args)
        return cur.fetchall() if cur.description else None


async def _set_ai(client, **sections):
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", headers=H, json={"version": t["version"], "sections": {
        k: {**t["effective"][k], **v} for k, v in sections.items()}})
    assert r.status_code == 200, r.text


AUTOMATIC = {"enabled": True, "min_severity": "low"}


async def _grouped(client, n=1):
    """A case grouped at arrival: the alarm of the world and `n` others on the same account."""
    w = _world()
    others = [_alarm(w, f"Inbox rule {i}", hours_ago=1 + i / 10, account="a.ferri") for i in range(n)]
    await _group()
    await sign_in(client, "admin@acme.test")
    return w, others, _row(w["alarm"], "case_id")


def _ids(case_id):
    return {r[0] for r in _sql("SELECT id FROM alarms WHERE case_id = %s", case_id)}


# --- The decision is the analyst's -------------------------------------------------------------------------

async def test_a_verdict_after_a_rejection_is_never_approved_by_the_policy(client):
    w, _, case = await _grouped(client)
    lead = _case(case, "main_alarm_id")
    admin = _sql("SELECT id FROM users WHERE email = 'admin@acme.test'")[0][0]
    await _add_run(w, lead, case_id=case, review_state="rejected", reviewed_by=admin, trigger="automatic")
    for _ in range(2):  # the next one, and one that Nexum starts after that is still not decided
        again = await _add_run(w, lead, case_id=case, trigger="automatic")
        async with session_scope("tenant", w["tid"]) as db:
            assert await review._analyst_decides(db, again, "benign") is True


async def _rejected(client, w, case):
    lead = _case(case, "main_alarm_id")
    offered = [str(x) for x in _ids(case) - {lead}]
    run = await _add_run(w, lead, case_id=case, trigger="automatic", result={"verdict": {
        "outcome": "benign", "confidence": 0.8, "chain": {"alarms": [], "assessed": offered, "offered": offered}}})
    r = await client.post(f"/api/v1/alarms/{lead}/investigations/{run}/reject", headers=H,
                          json={"version": 1, "reason": "Not benign.", "investigate_again": False})
    assert r.status_code == 204, r.text


async def test_a_rejection_without_a_new_investigation_starts_none(client):
    w, _, case = await _grouped(client, 2)
    await _set_ai(client, automatic=AUTOMATIC)
    await _rejected(client, w, case)
    assert not _runs("r.status = 'queued'")


async def test_an_alarm_that_joins_after_a_rejection_starts_a_new_investigation(client):
    w, _, case = await _grouped(client, 2)
    await _set_ai(client, automatic=AUTOMATIC)
    await _rejected(client, w, case)
    late = _alarm(w, "Token theft", hours_ago=0.1, account="a.ferri")
    await _group()
    assert _row(late, "case_id") == case
    [run] = _runs("r.status = 'queued'")
    assert run["question"] is None and run["investigation_id"] == run["id"] and run["case_id"] == case


async def test_it_starts_one_also_when_it_is_the_alarm_to_go_on_with(client):
    """The main alarm was closed by hand after the rejection: the one that joins is the first open one of the case."""
    w, _, case = await _grouped(client, 2)
    await _set_ai(client, automatic=AUTOMATIC)
    await _rejected(client, w, case)
    _set(_case(case, "main_alarm_id"), state="closed", outcome="benign")
    late = _alarm(w, "Token theft", hours_ago=3, account="a.ferri")
    await _group()
    assert _row(late, "case_id") == case
    [run] = _runs("r.status = 'queued'")
    assert run["alarm_id"] == late and run["case_id"] == case


async def test_the_policy_never_answers_for_an_alarm_an_analyst_closed(client, monkeypatch):
    w, _, _ = await _grouped(client, 0)
    await _set_ai(client, approval={"source_updates": "automatic", "auto_min_confidence": 50},
                  guardrails={"auto_needs_data": False, "auto_needs_check": False})
    verdict = {"outcome": "benign", "confidence": 0.95, "source_update": {"comment": "Benign."}}
    run = await _add_run(w, w["alarm"], result={"verdict": verdict})
    _set(w["alarm"], state="closed", outcome="true_positive_malicious")
    async with session_scope("tenant", w["tid"]) as db:
        assert await review.auto_approve(db, run, w["alarm"], verdict) is False
    _set(w["alarm"], state="new", outcome=None)
    async with session_scope("tenant", w["tid"]) as db:  # the same on an open one is approved
        assert await review.auto_approve(db, run, w["alarm"], verdict) is True


# --- A verdict decides only what it was given --------------------------------------------------------------

async def _by_hand(client, w, *titles):
    ids = [_alarm(w, t, hours_ago=0.2, account=f"{t.lower()}@x.test") for t in titles]
    r = await client.post(C, headers=H, json={"alarm_ids": [str(x) for x in ids], "name": "By hand"})
    assert r.status_code == 201, r.text
    return ids, uuid.UUID(r.json()["id"])


@pytest.mark.parametrize("state", ["waiting", "running"])
async def test_an_approval_leaves_open_the_alarms_merged_after_the_verdict(client, state):
    w, others, case = await _grouped(client)
    lead = _case(case, "main_alarm_id")
    waiting = {"review_state": "awaiting"} if state == "waiting" else {"status": "running", "review_state": None}
    run = await _add_run(w, lead, case_id=case, **waiting)
    came, other = await _by_hand(client, w, "One", "Two")
    r = await client.post(f"{C}/{case}/merge", headers=H, json={"other_id": str(other), "version": _case(case, "version"),
                                                               "other_version": _case(other, "version")})
    assert r.status_code == 200, r.text
    assert {_row(a, "case_status") for a in came} == {"to_verify"}  # the verdict says nothing of them
    if state == "running":
        _sql("UPDATE ai_runs SET status = 'succeeded', review_state = 'awaiting' WHERE id = %s", run)
    r = await client.post(f"/api/v1/alarms/{lead}/investigations/{run}/approve", headers=H,
                          json={"version": _runs(f"r.id = '{run}'")[0]["version"], "comment": "Benign."})
    assert r.status_code == 204, r.text
    assert _row(lead, "state") == "closed" and {_row(a, "state") for a in came} == {"new"}
    assert _case(case, "state") != "closed"


async def test_merged_alarms_stay_confirmed_where_no_verdict_was_given(client):
    w, _, case = await _grouped(client)
    came, other = await _by_hand(client, w, "One", "Two")
    r = await client.post(f"{C}/{case}/merge", headers=H, json={"other_id": str(other), "version": _case(case, "version"),
                                                               "other_version": _case(other, "version")})
    assert r.status_code == 200 and {_row(a, "case_status") for a in came} == {"confirmed"}


async def test_a_verdict_that_comes_with_the_merged_case_decides_only_on_that(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    mine, case = await _by_hand(client, w, "One", "Two")
    came, other = await _by_hand(client, w, "Three", "Four")
    await _add_run(w, _case(other, "main_alarm_id"), case_id=other)
    r = await client.post(f"{C}/{case}/merge", headers=H, json={"other_id": str(other), "version": _case(case, "version"),
                                                               "other_version": _case(other, "version")})
    assert r.status_code == 200, r.text
    assert {_row(a, "case_status") for a in mine} == {"to_verify"} and {_row(a, "case_status") for a in came} == {"confirmed"}


@pytest.mark.parametrize("how", ["added", "created"])
async def test_the_verdict_an_alarm_brings_decides_only_on_it(client, how):
    w = _world()
    await sign_in(client, "admin@acme.test")
    judged = _alarm(w, "Judged", hours_ago=0.1, account="z.neri")
    run = await _add_run(w, judged)
    if how == "added":
        mine, case = await _by_hand(client, w, "One", "Two")
        r = await client.post(f"{C}/{case}/alarms", headers=H,
                              json={"alarm_id": str(judged), "version": _case(case, "version")})
        assert r.status_code == 200, r.text
    else:
        mine = [_alarm(w, t, hours_ago=0.2, account=f"{t}@x.test") for t in ("one", "two")]
        r = await client.post(C, headers=H, json={"alarm_ids": [str(x) for x in (*mine, judged)], "name": "By hand"})
        assert r.status_code == 201, r.text
        case = uuid.UUID(r.json()["id"])
    assert _runs(f"r.id = '{run}'")[0]["case_id"] == case
    assert {_row(a, "case_status") for a in mine} == {"to_verify"} and _row(judged, "case_status") == "confirmed"
    r = await client.post(f"/api/v1/alarms/{judged}/investigations/{run}/approve", headers=H,
                          json={"version": _runs(f"r.id = '{run}'")[0]["version"], "comment": "Benign."})
    assert r.status_code == 204, r.text
    assert _row(judged, "state") == "closed" and {_row(a, "state") for a in mine} == {"new"}


async def test_an_investigation_that_failed_is_no_verdict_on_the_others(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    failed = _alarm(w, "Failed", hours_ago=0.1, account="z.neri")
    await _add_run(w, failed, status="failed", review_state="needs_analyst", error_code="ai_timeout")
    other = _alarm(w, "Other", hours_ago=0.2, account="o@x.test")
    r = await client.post(C, headers=H, json={"alarm_ids": [str(failed), str(other)], "name": "By hand"})
    assert r.status_code == 201 and _row(other, "case_status") == "confirmed", r.text


async def test_an_alarm_put_in_a_case_by_hand_is_decided_with_it(client):
    """As one that Nexum groups: its own verdict waits for the case's, and that of the case says nothing of it."""
    w, others, case = await _grouped(client)
    run = await _add_run(w, _case(case, "main_alarm_id"), case_id=case)
    alone = _alarm(w, "Token theft", hours_ago=0.1, account="z.neri")
    own = await _add_run(w, alone)
    r = await client.post(f"{C}/{case}/alarms", headers=H, json={"alarm_id": str(alone), "version": _case(case, "version")})
    assert r.status_code == 200, r.text
    states = {r["id"]: r["review_state"] for r in _runs()}
    assert states == {run: "awaiting", own: "in_case"} and _row(alone, "case_status") == "to_verify"
    _set(others[0], state="closed", outcome="benign", case_id=None, case_status=None)
    r = await client.post(f"{C}/{case}/alarms", headers=H,
                          json={"alarm_id": str(others[0]), "version": _case(case, "version")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "case_alarm_closed", r.text


# --- What an analyst asks for ------------------------------------------------------------------------------

async def _ask(client, alarm):
    r = await client.post(f"/api/v1/alarms/{alarm}/investigations", headers=H, json={"request": "Check the VPN."})
    assert r.status_code == 201, r.text
    return _runs(f"r.id = '{r.json()['id']}'")[0]


async def test_a_request_on_an_alarm_is_answered_on_that_alarm(client, simulated):  # noqa: F811
    w, a, case = await _mixed(client)
    lead = await _judged(client, w, a, case)
    main = _case(case, "main_alarm_id")
    asked = await _ask(client, main)  # it has an investigation of its own, beside the case's
    assert asked["case_id"] is None and _runs(f"r.id = '{lead}'")[0]["review_state"] == "awaiting"
    _sql("DELETE FROM ai_runs WHERE id = %s", asked["id"])
    await _take_out(client, case, main)
    asked = await _ask(client, main)
    assert asked["case_id"] is None and asked["alarm_id"] == main
    # On the case that goes on without that alarm: about one that is still in it.
    r = await client.post(f"{C}/{case}/investigations", headers=H, json={"request": "And now?"})
    assert r.status_code == 201 and _row(uuid.UUID(r.json()["alarm_id"]), "case_id") == case, r.text


async def test_a_request_on_an_alarm_with_no_investigation_of_its_own_is_the_cases(client):
    w, _, case = await _grouped(client)
    lead = _case(case, "main_alarm_id")
    await _add_run(w, lead, case_id=case)
    assert (await _ask(client, lead))["case_id"] == case


async def test_a_verdict_starts_again_when_its_alarm_left_while_it_was_made(client, simulated):  # noqa: F811
    w, a, case = await _mixed(client)
    await _set_ai(client, automatic=AUTOMATIC)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    for r in _runs("r.trigger = 'case'"):
        await engine.run_analysis(r["id"], transport=Agent())

    class Leaves(Agent):
        left = None

        async def handle_async_request(self, request):
            if self.left is None and request.url.host == "llm.local":
                self.left = _case(case, "main_alarm_id")
                await _take_out(client, case, self.left)
            return await super().handle_async_request(request)

    agent = Leaves()
    assert await engine.run_analysis(lead, transport=agent) == "succeeded"
    assert _row(agent.left, "case_id") is None and _runs(f"r.id = '{lead}'")[0]["review_state"] == "superseded"
    [again] = _runs(f"r.case_id = '{case}' AND r.status = 'queued'")
    assert again["alarm_id"] == _case(case, "main_alarm_id") != agent.left


async def test_a_case_started_again_right_after_a_stop_has_all_its_analyses(client, simulated):  # noqa: F811
    """The analyses that were going on end stopped: they are made again for the new run, once."""
    w, a, case = await _mixed(client)
    first = await _start(client, a["Travel"])
    await engine.run_analysis(first, transport=Agent())
    going = _runs("r.trigger = 'case'")[0]
    _sql("UPDATE ai_runs SET status = 'running' WHERE id = %s", going["id"])
    lead = _runs(f"r.id = '{first}'")[0]
    r = await client.post(f"/api/v1/alarms/{lead['alarm_id']}/investigations/{first}/stop", headers=H)
    assert r.status_code in (200, 202, 204), r.text
    again = await _start(client, a["Travel"])
    assert await engine.run_analysis(again, transport=Agent()) == "waiting"
    _sql("UPDATE ai_runs SET status = 'failed', error_code = 'stopped' WHERE id = %s", going["id"])
    for r in _runs(f"r.case_run_id = '{again}' AND r.status = 'queued'"):
        await engine.run_analysis(r["id"], transport=Agent())
    assert await engine.run_analysis(again, transport=Agent()) == "waiting"
    [made] = _runs(f"r.case_run_id = '{again}' AND r.status = 'queued'")
    assert made["alarm_id"] == going["alarm_id"]
    await engine.run_analysis(made["id"], transport=Agent())
    assert await engine.run_analysis(again, transport=Agent()) == "succeeded"


async def test_what_an_automatic_case_waits_for_does_not_start_once_turned_off(client, simulated):  # noqa: F811
    w, a, case = await _mixed(client)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    made = [r["id"] for r in _runs("r.trigger = 'case'")]
    _sql("UPDATE organizations SET active = false WHERE id = %s", w["bo"])
    async with session_scope("platform") as db:
        assert set(await turns.waiting(db)) == set(made)  # an analyst asked for it: it goes on
    _sql("UPDATE ai_runs SET trigger = 'automatic' WHERE id = %s", lead)
    async with session_scope("platform") as db:
        assert await turns.waiting(db) == []
    assert await engine.run_analysis(made[0], transport=Agent()) == "queued"


async def test_what_waits_for_its_organization_is_not_late(client):
    w = _world()
    await _add_run(w, w["alarm"], status="queued", review_state=None, trigger="automatic",
                   created_at=dt.datetime.now(dt.UTC) - dt.timedelta(hours=5))
    await sign_in(client, "admin@acme.test")

    async def analyses_():
        page = (await client.get("/api/v1/status")).json()
        return next(x for x in page["pipeline"] if x["name"] == "analyses")["status"]

    assert await analyses_() != "ok"
    _sql("UPDATE organizations SET active = false WHERE id = %s", w["bo"])
    assert await analyses_() == "ok"


async def test_the_limit_of_a_case_is_recorded_once(client, simulated):  # noqa: F811
    w, a, case = await _mixed(client, case_analyses=1)
    lead = await _start(client, a["Travel"])
    await engine.run_analysis(lead, transport=Agent())
    before = _sql("SELECT count(*) FROM guardrail_events WHERE guardrail = 'case_analyses'")[0][0]
    apart = str(a["Travel again"])
    for r in _runs("r.trigger = 'case'"):
        _sql("UPDATE ai_runs SET status = 'succeeded', review_state = 'in_case', result = %s WHERE id = %s",
             json.dumps({"verdict": {"outcome": "benign", "chain": {"alarms": [], "left_out": [
                 {"alarm_id": apart, "reason": "Another trip."}]}}}), r["id"])
    for _ in range(3):  # handed over, back in the queue, handed over again
        assert await analyses.waits(lead) is False
    assert _sql("SELECT count(*) FROM guardrail_events WHERE guardrail = 'case_analyses'")[0][0] == before + 1


async def test_alike_alarms_of_a_case_made_by_hand_are_assessed(client):
    w = _world()
    await sign_in(client, "admin@acme.test")
    ids = [_alarm(w, "Travel", hours_ago=h, account="a.ferri") for h in (0.2, 0.1)]
    other = _alarm(w, "Ransomware", hours_ago=0.1, account="k.verdi")
    for x in ids:
        _set(x, rule_name="Travel", grouping_checked_at="now()")
    r = await client.post(C, headers=H, json={"alarm_ids": [str(x) for x in (*ids, other)], "name": "By hand"})
    assert r.status_code == 201, r.text
    async with session_scope("tenant", w["tid"]) as db:
        alarm = await db.get(Alarm, ids[0])
        covered = await analyses.covered(db, alarm)
        assert covered == {str(ids[1])}
        assert [c["alarm_id"] for c in await chains.candidates(db, alarm, covered)] == [str(ids[1])]
        # Of the case's own verdict they are not: they are the analyst's choice.
        assert not {c["alarm_id"] for c in await chains.candidates(db, alarm)} & {str(x) for x in (*ids, other)}


# --- Nothing left that nobody can work on ------------------------------------------------------------------

async def _close(client, alarm, outcome="duplicate", of=None):
    r = await client.post(f"/api/v1/alarms/{alarm}/close", headers=H, json={
        "outcome": outcome, "note": "As the other.", "version": _row(alarm, "version"),
        **({"duplicate_of": str(of)} if of else {})})
    assert r.status_code == 200, r.text


async def test_a_case_whose_alarms_are_closed_as_duplicates_does_not_stay_open(client):
    w, [other], case = await _grouped(client)
    outside = _alarm(w, "Elsewhere", account="z.neri")
    await _close(client, other, of=outside)
    assert _sql("SELECT count(*) FROM cases")[0][0] == 0  # nobody decided it: one alarm is not a case
    assert _row(w["alarm"], "case_id") is None and _row(w["alarm"], "state") == "new"


async def test_a_case_handled_by_hand_to_the_end_stays_closed(client):
    w, [other], case = await _grouped(client)
    await _close(client, w["alarm"], outcome="true_positive_malicious")
    await _close(client, other, of=w["alarm"])
    assert (_case(case, "state"), _case(case, "outcome")) == ("closed", "true_positive_malicious")


async def test_a_decided_case_closes_with_its_last_alarm_a_duplicate_too(client):
    w, [other], case = await _grouped(client)
    _sql("UPDATE cases SET status = 'confirmed' WHERE id = %s", case)
    outside = _alarm(w, "Elsewhere", account="z.neri")
    for x in (other, w["alarm"]):
        await _close(client, x, of=outside)
    assert (_case(case, "state"), _case(case, "outcome")) == ("closed", "duplicate")


async def test_the_case_an_alarm_followed_is_the_one_its_case_continues(client):
    w, _, case = await _grouped(client)
    alone = _alarm(w, "Later", account="z.neri")
    second = _alarm(w, "Later still", account="z.neri")
    _set(alone, follows_case_id=case)
    r = await client.post(C, headers=H, json={"alarm_ids": [str(alone), str(second)]})
    assert r.status_code == 201 and _case(uuid.UUID(r.json()["id"]), "continues_case_id") == case, r.text


async def test_a_merge_never_makes_two_cases_follow_each_other(client):
    """This one continues `between`, which continues the merged one."""
    w, _, case = await _grouped(client)
    _, between = await _by_hand(client, w, "One", "Two")
    _, other = await _by_hand(client, w, "Three", "Four")
    _sql("UPDATE cases SET continues_case_id = %s WHERE id = %s", between, case)
    _sql("UPDATE cases SET continues_case_id = %s WHERE id = %s", other, between)
    r = await client.post(f"{C}/{case}/merge", headers=H, json={"other_id": str(other), "version": _case(case, "version"),
                                                               "other_version": _case(other, "version")})
    assert r.status_code == 200, r.text
    assert (_case(case, "continues_case_id"), _case(between, "continues_case_id")) == (between, None)


async def test_what_followed_a_merged_case_follows_the_one_it_is_in(client):
    w, _, case = await _grouped(client)
    _, other = await _by_hand(client, w, "One", "Two")
    follower = _alarm(w, "Later", account="z.neri")
    _set(follower, follows_case_id=other)
    r = await client.post(f"{C}/{case}/merge", headers=H, json={"other_id": str(other), "version": _case(case, "version"),
                                                               "other_version": _case(other, "version")})
    assert r.status_code == 200 and _row(follower, "follows_case_id") == case, r.text


async def test_a_dismissed_merge_is_proposed_again_only_for_a_new_alarm(client):
    from app.cases.membership import propose_merge
    w, others, case = await _grouped(client)
    came, other = await _by_hand(client, w, "One", "Two")

    async def propose(alarm):
        async with session_scope("tenant", w["tid"]) as db:
            done = await propose_merge(db, await db.get(Case, case), await db.get(Case, other), await db.get(Alarm, alarm))
            await db.commit()
            return done

    assert await propose(came[0]) is True
    pid = _sql("SELECT id FROM case_merge_proposals WHERE status = 'open'")[0][0]
    assert (await client.post(f"{C}/{case}/merge-proposals/{pid}/dismiss", headers=H)).status_code == 204
    assert await propose(came[0]) is False and await propose(others[0]) is False
    assert await propose(_alarm(w, "New", account="z.neri")) is True


async def test_an_occurrence_leaves_a_case_only_with_its_series(client):
    w, [other], case = await _grouped(client)
    again = _alarm(w, "Again", account="a.ferri")
    _set(again, duplicate_of=other, state="in_series", case_id=case, case_status="to_verify")
    r = await client.post(f"{C}/{case}/alarms/{again}/detach", headers=H, json={"version": _case(case, "version")})
    assert r.status_code == 422 and r.json()["error"]["code"] == "alarm_is_duplicate", r.text
    _set(again, case_status="confirmed")
    r = await client.post(f"/api/v1/alarms/{again}/separate", headers=H, json={"version": _row(again, "version")})
    assert r.status_code == 200 and _row(again, "case_status") == "to_verify", r.text  # nobody said it is of the attack


async def test_confirmed_in_24_hours_counts_what_was_confirmed_then(client):
    w, _, case = await _grouped(client)
    lead = _case(case, "main_alarm_id")
    run = await _add_run(w, lead, case_id=case, review_state="approved")
    _sql("UPDATE cases SET status = 'confirmed', updated_at = now() WHERE id = %s", case)
    for days, expected in ((3, 0), (0, 1)):
        _sql("UPDATE ai_runs SET reviewed_at = now() - make_interval(days => %s) WHERE id = %s", days, run)
        assert (await client.get(f"{C}/trend")).json()["confirmed_24h"] == expected


async def test_purging_the_cases_gives_the_alarms_back_their_verdicts(client):
    """As a case dissolved: an alarm's own verdict is decided on the alarm; one about several alarms is of none."""
    w, _, case = await _grouped(client, 2)
    lead = _case(case, "main_alarm_id")
    second, third = _ids(case) - {lead}
    own = await _add_run(w, second, review_state="in_case", result={"verdict": {"outcome": "benign", "needs_analyst": False}})
    unsure = await _add_run(w, third, review_state="in_case", result={"verdict": {"needs_analyst": True}})
    decided = await _add_run(w, lead, case_id=case, of_case=True, review_state="approved")
    of_all = await _add_run(w, lead, case_id=case, of_case=True)
    queued = {await _add_run(w, lead, status="queued", review_state=None, **k): bool(k) for k in ({}, {"case_id": case})}
    r = await client.post("/api/v1/settings/data/purge", headers=H, json={"alarms": False})
    assert r.status_code == 200 and r.json()["cases"] == 1, r.text
    runs = {r["id"]: r for r in _runs()}
    assert runs[own]["review_state"] == "awaiting" and runs[unsure]["review_state"] == "needs_analyst"
    assert runs[decided]["review_state"] == "approved" and runs[of_all]["review_state"] == "superseded"
    assert {runs[i]["status"] for i, of_case in queued.items() if of_case} == {"failed"}
    assert {runs[i]["status"] for i, of_case in queued.items() if not of_case} == {"queued"}
    async with session_scope("tenant", w["tid"]) as db:
        assert (await standing.latest(db, second)).id == own


# --- Two at once -------------------------------------------------------------------------------------------

async def _against(w, holder, other):
    """`other` runs into the locks of `holder`, which then goes on to its end."""
    async with session_scope("tenant", w["tid"]) as db:
        steps = holder(db)
        await anext(steps)
        task = asyncio.create_task(other)
        await asyncio.wait([task], timeout=0.7)
        with pytest.raises(StopAsyncIteration):
            await anext(steps)
        await db.commit()
    return await task


@pytest.mark.parametrize("what", ["closed", "merged"])
async def test_the_grouping_looks_at_the_case_again_once_it_has_it(client, what):
    w, _, case = await _grouped(client)
    late = _alarm(w, "Token theft", account="a.ferri")
    ids = _ids(case)

    async def analyst(db):
        from sqlalchemy import text

        from app.cases.locks import lock_cases
        await lock_cases(db, [case])
        yield
        if what == "closed":
            await db.execute(text("UPDATE alarms SET state = 'closed', outcome = 'benign' WHERE case_id = :c"), {"c": case})
            await db.execute(text("UPDATE cases SET state = 'closed', outcome = 'benign' WHERE id = :c"), {"c": case})
        else:
            await db.execute(text("UPDATE alarms SET case_id = NULL, case_status = NULL WHERE case_id = :c"), {"c": case})
            await db.execute(text("DELETE FROM cases WHERE id = :c"), {"c": case})

    async def group():
        async with session_scope("platform") as db:
            return await grouping.run(db)

    await _against(w, analyst, group())
    if what == "closed":
        assert _row(late, "case_id") is None and _row(late, "follows_case_id") == case
        assert _case(case, "state") == "closed"
    else:  # the others are alone again: a case with them
        assert _row(late, "case_id") not in (None, case) and _row(next(iter(ids)), "case_id") == _row(late, "case_id")


async def test_a_note_never_deadlocks_with_a_colleague_on_the_same_case(client):
    from tests.test_lock_order import _meanwhile
    w, [other], case = await _grouped(client)
    admin = _sql("SELECT id FROM users WHERE email = 'admin@acme.test'")[0][0]
    for x in (other, w["alarm"]):
        _set(x, owner_id=admin, state="acknowledged")
    r = await _meanwhile(w, other, client.post(f"/api/v1/alarms/{w['alarm']}/journal", headers=H,
                                               json={"type": "note", "body": "Seen."}))
    assert r.status_code == 201, r.text


async def test_stopping_every_investigation_never_deadlocks_with_the_end_of_one(client):
    from sqlalchemy import text

    from app.ai import runs
    from app.cases.locks import lock_with_case
    w, _, case = await _grouped(client)
    lead = _case(case, "main_alarm_id")
    run = await _add_run(w, lead, case_id=case, status="queued", review_state=None)

    async def end(db):
        await lock_with_case(db, lead, case)
        yield
        await db.execute(text("UPDATE ai_runs SET status = 'succeeded' WHERE id = :r"), {"r": run})

    assert await _against(w, end, runs.stop_all("console")) == (0, 0)


async def test_an_approval_and_a_removal_from_the_case_never_deadlock(client):
    w, others, case = await _grouped(client, 2)
    lead = _case(case, "main_alarm_id")
    run = await _add_run(w, lead, case_id=case)

    async def removal(db):
        from app.cases.locks import alarms_in, lock_cases, lock_series
        await lock_cases(db, [case])
        await lock_series(db, await alarms_in(db, [case]))
        yield
        await standing.give_back(db, case, lead)

    r = await _against(w, removal, client.post(f"/api/v1/alarms/{lead}/investigations/{run}/approve", headers=H,
                                               json={"version": 1, "comment": "Benign."}))
    assert r.status_code in (204, 409), r.text
