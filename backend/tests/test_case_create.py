"""A case an analyst builds by hand (POST /api/v1/cases): its alarms, its name, who has it, and its investigation."""

import asyncio
import uuid
from datetime import UTC, datetime

from app.ai import runs as inv_runs
from app.core.db import session_scope
from app.models import AiRun, Alarm
from app.sync import outbox
from tests.conftest import make_alarm, make_connector, make_organization, make_user, owner_conn, sign_in
from tests.test_ai import browser, world
from tests.test_cases import _entity, _row, _set

URL = "/api/v1/cases"


def _member(w, email, role="analyst"):
    uid = make_user(email, role, w["tid"])
    with owner_conn() as c:
        c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)",
                  (uid, w["bo"], w["tid"]))
    return uid


def _alarms(w, n=2):
    return [str(w["alarm"]), *(str(make_alarm(w["tid"], w["bo"], w["k"], f"Alarm {i}", "low")) for i in range(1, n))]


def _count(table):
    with owner_conn() as c:
        return c.execute(f"SELECT count(*) FROM {table}").fetchone()[0]  # noqa: S608 - fixed names


async def _refused(client, code, alarms, **body):
    r = await client.post(URL, json={"alarm_ids": alarms, "lead_alarm_id": alarms[0], **body})
    assert r.status_code in (403, 404, 409, 422) and r.json()["error"]["code"] == code, r.text
    assert _count("cases") == 0  # nothing is left behind
    return r.json()["error"]


async def test_created_with_its_name_owner_and_note(client):
    w = world()
    me = _member(w, "ana@acme.test")
    ids = _alarms(w, 3)
    follower = make_alarm(w["tid"], w["bo"], w["k"], "Again")  # repeats the second: it follows it
    _set(follower, duplicate_of=ids[1], state="in_series")
    await sign_in(client, "ana@acme.test")
    r = await client.post(URL, json={"alarm_ids": ids, "lead_alarm_id": ids[1], "name": "  Supplier access ",
                                     "note": "Called by the customer", "owner_id": str(me)})
    assert r.status_code == 201, r.text
    case = (await client.get(f"{URL}/{r.json()['id']}")).json()
    assert (case["name"], case["title"], case["reason"], case["status"]) == ("Supplier access", "Supplier access", "manual",
                                                                              "to_verify")
    assert case["severity"] == "high" and case["lead"]["id"] == ids[1] and case["alarm_count"] == 3
    assert case["duplicate_count"] == 1 and case["subjects"]
    assert {a["case_status"] for a in case["alarms"]} == {"confirmed"} and case["to_verify"] == 0
    assert {str(_row(i, "owner_id")) for i in ids} == {str(me)} and _row(ids[0], "state") == "acknowledged"
    journal = (await client.get(f"/api/v1/alarms/{ids[1]}/journal")).json()
    assert any(e["type"] == "note" and e["body"] == "Called by the customer" for e in journal)
    with owner_conn() as c:
        action, who = c.execute("SELECT action, actor_id FROM audit_log WHERE action = 'case.created'").fetchone()
    assert who == me


async def test_the_name_is_searched_sorted_and_kept(client):
    w = world()
    _member(w, "ana@acme.test")
    await sign_in(client, "ana@acme.test")
    ids = _alarms(w, 3)
    named = (await client.post(URL, json={"alarm_ids": ids, "lead_alarm_id": ids[0], "name": "Zeta"})).json()
    others = [str(make_alarm(w["tid"], w["bo"], w["k"], f"Other {i}")) for i in range(2)]
    _entity(w["tid"], others[0], "account", "bruno")
    plain = (await client.post(URL, json={"alarm_ids": others, "lead_alarm_id": others[0]})).json()

    async def listed(**params):
        return [c["id"] for c in (await client.get(URL, params=params)).json()]

    assert await listed(sort="title") == [plain["id"], named["id"]]
    assert await listed(sort="-title") == [named["id"], plain["id"]]
    assert await listed(q="zeta") == [named["id"]] and await listed(q="a.ferri") == [named["id"]]
    case = (await client.get(f"{URL}/{named['id']}")).json()
    r = await client.post(f"{URL}/{named['id']}/alarms/{ids[2]}/detach", json={"version": case["version"]})
    assert r.json()["name"] == "Zeta" == r.json()["title"]
    mine, other = [(await client.get(f"{URL}/{i}")).json() for i in (named["id"], plain["id"])]
    assert other["name"] is None and other["title"] == "Alarms correlated on bruno"
    r = await client.post(f"{URL}/{mine['id']}/merge", json={"version": mine["version"], "other_id": other["id"],
                                                             "other_version": other["version"]})
    assert r.status_code == 200 and r.json()["name"] == "Zeta" == r.json()["title"]


async def test_the_alarms_it_refuses(client):
    w = world()
    _member(w, "ana@acme.test")
    await sign_in(client, "ana@acme.test")
    a, b, c = _alarms(w, 3)
    await _refused(client, "case_too_small", [a])
    await _refused(client, "case_too_small", [a, a])
    await _refused(client, "case_lead_missing", [a, b], lead_alarm_id=c)
    await _refused(client, "alarm_not_found", [a, str(uuid.uuid4())])
    other = make_organization(w["tid"], "Other")
    theirs = str(make_alarm(w["tid"], other, make_connector(w["tid"], other, "O"), "Theirs"))
    await _refused(client, "alarm_not_found", [a, theirs])  # out of the analyst's organizations
    _set(c, duplicate_of=b, state="in_series")
    assert (await _refused(client, "case_alarm_duplicate", [a, c]))["details"]["ref"] == _row(c, "external_ref")
    with owner_conn() as conn:
        conn.execute("UPDATE alarms SET duplicate_of = NULL, state = 'closed', outcome = 'benign' WHERE id = %s", (c,))
    await _refused(client, "case_alarm_closed", [a, c])
    async with browser() as lead:  # sees both organizations
        await sign_in(lead, "lead@acme.test")
        await _refused(lead, "case_alarms_organizations", [a, theirs])
    d = str(make_alarm(w["tid"], w["bo"], w["k"], "Fourth"))
    assert (await client.post(URL, json={"alarm_ids": [a, b], "lead_alarm_id": a})).status_code == 201
    r = await client.post(URL, json={"alarm_ids": [d, b], "lead_alarm_id": d})
    assert r.status_code == 409 and r.json()["error"]["code"] == "case_alarm_taken" and _count("cases") == 1
    assert _row(d, "case_id") is None


async def test_who_has_it(client):
    w = world()
    ana, bob = _member(w, "ana@acme.test"), _member(w, "bob@acme.test")
    _member(w, "eve@acme.test", "viewer")
    a, b, c = _alarms(w, 3)
    _set(b, owner_id=bob, state="acknowledged")
    await sign_in(client, "ana@acme.test")
    await _refused(client, "forbidden", [a, c], owner_id=str(bob))  # an analyst assigns to nobody else
    await _refused(client, "ownership_conflict", [b, a], owner_id=str(ana))  # nor takes a colleague's lead
    assert _row(a, "owner_id") is None
    r = await client.post(URL, json={"alarm_ids": [a, b], "lead_alarm_id": a, "owner_id": str(ana)})
    assert r.status_code == 201 and _row(a, "owner_id") == ana and _row(b, "owner_id") == bob  # keeps its owner
    d = str(make_alarm(w["tid"], w["bo"], w["k"], "Fourth"))
    async with browser() as lead:
        await sign_in(lead, "lead@acme.test")
        r = await lead.post(URL, json={"alarm_ids": [c, d], "lead_alarm_id": c, "owner_id": str(bob)})
        assert r.status_code == 201 and _row(c, "owner_id") == bob == _row(d, "owner_id")
    async with browser() as viewer:
        await sign_in(viewer, "eve@acme.test")
        assert (await viewer.post(URL, json={"alarm_ids": [c, d], "lead_alarm_id": c})).status_code == 403


async def test_sent_twice_and_by_two_analysts_at_once(client):
    w = world()
    _member(w, "ana@acme.test")
    _member(w, "bob@acme.test")
    await sign_in(client, "ana@acme.test")
    a, b, c = _alarms(w, 3)
    body, key = {"alarm_ids": [a, b], "lead_alarm_id": a}, {"Idempotency-Key": uuid.uuid4().hex}
    first, again = await asyncio.gather(*(client.post(URL, json=body, headers=key) for _ in range(2)))
    assert first.status_code == again.status_code == 201 and first.json() == again.json() and _count("cases") == 1
    d, e = (str(make_alarm(w["tid"], w["bo"], w["k"], f"N{i}")) for i in range(2))
    async with browser() as bob:
        await sign_in(bob, "bob@acme.test")
        answers = await asyncio.gather(client.post(URL, json={"alarm_ids": [c, d], "lead_alarm_id": c}),
                                       bob.post(URL, json={"alarm_ids": [e, d], "lead_alarm_id": e}))
    assert sorted(r.status_code for r in answers) == [201, 409] and _count("cases") == 2


async def test_its_investigation(client, monkeypatch):
    """Asked for with the case, on its lead; when it cannot start the case is there all the same, with the reason."""
    w, queued = world(), []

    async def enqueue(run_id):
        queued.append(run_id)

    monkeypatch.setattr(inv_runs, "enqueue", enqueue)
    a, b, c, d = _alarms(w, 4)
    _member(w, "ana@acme.test")
    await sign_in(client, "ana@acme.test")
    r = await client.post(URL, json={"alarm_ids": [a, b], "lead_alarm_id": b, "investigate": True})
    assert r.status_code == 201 and r.json()["investigation_refused"] is None, r.text
    with owner_conn() as conn:
        assert [(i, str(alarm)) for i, alarm in conn.execute("SELECT id, alarm_id FROM ai_runs")] == [(queued[0], b)]
    assert (await client.post(f"/api/v1/alarms/{c}/investigations", json={})).status_code < 300  # already under way
    before = len(queued)
    r = await client.post(URL, json={"alarm_ids": [c, d], "lead_alarm_id": c, "investigate": True})
    assert r.status_code == 201 and r.json()["investigation_refused"], r.text
    assert len(queued) == before and _count("cases") == 2


async def test_the_approval_updates_the_alarms_put_in_by_hand(client):
    """They are confirmed from the start; one that had its own update gets no other."""
    w = world()
    _member(w, "ana@acme.test")
    await sign_in(client, "ana@acme.test")
    lead, plain, had, later = _alarms(w, 4)
    async with session_scope("tenant", w["tid"]) as db:
        await outbox.add(db, await db.get(Alarm, uuid.UUID(had)), comment="Its own", created_label="x")
        await db.commit()
    case = (await client.post(URL, json={"alarm_ids": [lead, plain, had], "lead_alarm_id": lead})).json()
    version = (await client.get(f"{URL}/{case['id']}")).json()["version"]
    r = await client.post(f"{URL}/{case['id']}/alarms", json={"version": version, "alarm_id": later})
    assert {a["id"] for a in r.json()["alarms"] if a["source_updated"]} == {had}
    rid = uuid.uuid4()
    async with session_scope("tenant", w["tid"]) as db:
        db.add(AiRun(id=rid, tenant_id=w["tid"], organization_id=w["bo"], alarm_id=uuid.UUID(lead), mode="llm",
                     trigger="manual", kind="investigation", investigation_id=rid, status="succeeded", requested_label="x",
                     review_state="awaiting", finished_at=datetime.now(UTC), result={"verdict": {
                         "outcome": "benign", "confidence": 0.9, "source_update": {"comment": "Expected"}}}))
        await db.commit()
    r = await client.post(f"/api/v1/alarms/{lead}/investigations/{rid}/approve", json={"version": 1})
    assert r.status_code < 300, r.text
    with owner_conn() as c:
        assert c.execute("SELECT DISTINCT state, outcome FROM alarms WHERE id = ANY(%s)", (
            [uuid.UUID(x) for x in (lead, plain, had, later)],)).fetchall() == [("closed", "benign")]
        # The one that had its comment is closed in the source too, without another comment.
        closures = c.execute("SELECT payload->>'outcome', payload->>'comment' FROM outbox WHERE alarm_id = %s "
                             "AND payload ? 'close'", (uuid.UUID(had),)).fetchall()
        assert closures == [("benign", None)]
        sent = c.execute("SELECT alarm_id, payload->>'comment' FROM outbox WHERE payload->>'comment' IS NOT NULL").fetchall()
    texts = {str(a): text for a, text in sent}
    assert len(sent) == 4 and texts.pop(had) == "Its own" and set(texts) == {lead, plain, later}
    [comment] = set(texts.values())  # the same for all, with the incidents it is sent to
    head, _, rest = comment.partition("\n\n")
    assert rest == "Expected" and head.startswith(f"**Nexum {case['ref']}** · #") and head.count("#") == 3
