"""The views of the case list: what a view lists, what its counts say, and more cases than one answer holds."""

import uuid

from app.cases import service
from app.core.db import session_scope
from app.models import AiRun
from tests.conftest import case_as_lead, make_alarm, make_user, owner_conn, sign_in
from tests.test_ai import world


async def _case(w, title: str, *, state: str = "new", severity: str = "medium", status: str = "confirmed", owner=None,
          run: tuple[str, str | None] | None = None, member_to_verify: bool = False) -> uuid.UUID:
    lead = make_alarm(w["tid"], w["bo"], w["k"], title)
    case_id = uuid.uuid4()
    with owner_conn() as c:
        c.execute("INSERT INTO cases (id, tenant_id, organization_id, title, reason, severity, status, alarm_count, version, "
                  "main_alarm_id) VALUES (%s,%s,%s,%s,'grouping',%s,%s,1,1,%s)",
                  (case_id, w["tid"], w["bo"], title, severity, status, lead))
        c.execute("UPDATE alarms SET case_id = %s, state = %s, outcome = %s, owner_id = %s WHERE id = %s",
                  (case_id, state, "false_positive" if state == "closed" else None, owner, lead))
        if member_to_verify:
            c.execute("UPDATE alarms SET case_id = %s, case_status = 'to_verify' WHERE id = %s",
                      (case_id, make_alarm(w["tid"], w["bo"], w["k"], title + " 2")))
    if run:
        async with session_scope("tenant", w["tid"]) as db:
            run_id = uuid.uuid4()
            db.add(AiRun(id=run_id, tenant_id=w["tid"], alarm_id=lead, organization_id=w["bo"], kind="investigation",
                         status=run[0], trigger="manual", mode="llm", requested_label="t",
                         investigation_id=run_id, review_state=run[1]))
            await db.commit()
    case_as_lead(case_id)
    return case_id


async def _views(client) -> dict[str, set[str]]:
    out = {}
    counts = (await client.get("/api/v1/cases/counts")).json()
    for view in service.VIEWS:
        items = (await client.get("/api/v1/cases", params={"view": view})).json()
        out[view] = {i["title"] for i in items}
        by_severity = (await client.get("/api/v1/cases/severity-counts", params={"view": view})).json()
        assert counts[view] == len(items) == sum(by_severity.values()), view
    return out


async def test_each_view_lists_its_cases_and_counts_them(client):
    w = world()
    me = make_user("lead2@acme.test", "soc_lead", w["tid"])
    await _case(w, "plain")
    await _case(w, "waits", run=("succeeded", "awaiting"))
    await _case(w, "analyst", run=("succeeded", "needs_analyst"))
    await _case(w, "failed", run=("failed", "needs_analyst"))
    await _case(w, "running", run=("running", None))
    await _case(w, "mine", owner=me)
    await _case(w, "verify", status="to_verify")
    await _case(w, "joined", member_to_verify=True)
    await _case(w, "closed", state="closed", status="to_verify", run=("succeeded", "awaiting"))
    await sign_in(client, "lead2@acme.test")
    views = await _views(client)
    assert views["awaiting"] == {"waits"} and views["needs_analyst"] == {"analyst"} and views["failed"] == {"failed"}
    assert views["running"] == {"running"} and views["mine"] == {"mine"} and views["to_verify"] == {"verify", "joined"}
    assert "closed" in views["all"] and len(views["all"]) == 9 and views["open"] == views["all"] - {"closed"}
    assert (await client.get("/api/v1/cases", params={"view": "nope"})).status_code == 422


async def test_a_case_past_the_first_ones_is_in_its_view_and_in_the_counts(client, monkeypatch):
    """The list stopped at its limit before the view was applied: a verdict to approve on a low case was in no view."""
    monkeypatch.setattr(service, "PAGE_LISTED", 3)
    w = world()
    for n in range(4):
        await _case(w, f"high {n}", severity="high")
    await _case(w, "low waits", severity="low", run=("succeeded", "awaiting"))
    await sign_in(client, "admin@acme.test")
    first = (await client.get("/api/v1/cases", params={"view": "awaiting", "limit": 3})).json()
    assert [i["title"] for i in first] == ["low waits"]
    assert (await client.get("/api/v1/cases/counts")).json() | {"open": 5, "awaiting": 1, "all": 5} == \
        (await client.get("/api/v1/cases/counts")).json()
    assert (await client.get("/api/v1/cases/severity-counts")).json() == {"critical": 0, "high": 4, "medium": 0, "low": 1}
    assert len((await client.get("/api/v1/cases", params={"limit": 3})).json()) == 3
