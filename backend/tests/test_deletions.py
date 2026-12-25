"""What a deletion leaves behind."""

from tests.conftest import make_alarm, make_user, owner_conn, sign_in
from tests.test_ai import world


async def test_the_alarms_of_a_deleted_user_go_back_to_the_queue(client):
    """They stayed *In charge* with no owner."""
    w = world()
    gone = make_user("gone@acme.test", "analyst", w["tid"])
    mine, waiting, closed = (make_alarm(w["tid"], w["bo"], w["k"], t) for t in ("mine", "waiting", "closed"))
    with owner_conn() as c:
        for alarm, state, outcome in ((mine, "acknowledged", None), (waiting, "waiting_organization", None),
                                      (closed, "closed", "benign")):
            c.execute("UPDATE alarms SET owner_id = %s, state = %s, outcome = %s WHERE id = %s", (gone, state, outcome, alarm))
    await sign_in(client, "admin@acme.test")
    assert (await client.delete(f"/api/v1/users/{gone}")).status_code == 204
    states = {}
    for alarm in (mine, waiting, closed):
        a = (await client.get(f"/api/v1/alarms/{alarm}")).json()
        assert a["owner"] is None
        states[a["title"]] = a["state"]
    assert states == {"mine": "new", "waiting": "waiting_organization", "closed": "closed"}
    [entry] = (await client.get(f"/api/v1/alarms/{mine}/journal")).json()
    assert entry["details"]["event"] == "released" and "gone" in entry["body"]
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM audit_log WHERE action = 'alarm.ownership.released'").fetchone()[0] == 2
