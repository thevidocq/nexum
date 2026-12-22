"""Organization pools: a user's personal named sets of organizations, and the multi-organization queue filter."""
import uuid

from tests.conftest import (
    make_alarm,
    make_connector,
    make_organization,
    make_tenant,
    make_user,
    owner_conn,
    sign_in,
)


def _world():
    tid = make_tenant("Pool SOC")
    a = make_organization(tid, "Banca Orizzonte")
    b = make_organization(tid, "Energia Nord")
    d = make_organization(tid, "Ospedale San Luca")
    ka, kb = make_connector(tid, a, "A-PROD"), make_connector(tid, b, "B-PROD")
    make_alarm(tid, a, ka, "Alarm A", "high", minutes_ago=5)
    make_alarm(tid, b, kb, "Alarm B", "high", minutes_ago=4)
    # analyst scoped to A and B only (not D)
    ana = make_user("ana@pool.test", "analyst", tid)
    with owner_conn() as c:
        for oid in (a, b):
            c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)", (ana, oid, tid))
    make_user("admin@pool.test", "tenant_admin", tid)
    return dict(tid=tid, a=a, b=b, d=d, ana=ana)


async def test_pool_crud_and_personal_scope(client):
    w = _world()
    await sign_in(client, "ana@pool.test")
    # create
    r = await client.post("/api/v1/account/pools", json={"name": "Banche", "organization_ids": [str(w["a"])]})
    assert r.status_code == 201
    pool = r.json()
    assert pool["name"] == "Banche" and pool["organization_ids"] == [str(w["a"])]
    assert len((await client.get("/api/v1/account/pools")).json()) == 1
    # an organization out of the analyst's scope is rejected
    bad = await client.post("/api/v1/account/pools", json={"name": "X", "organization_ids": [str(w["d"])]})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "organization_out_of_scope"
    # empty name / no orgs
    assert (await client.post("/api/v1/account/pools", json={"name": " ", "organization_ids": [str(w["a"])]})).status_code == 422
    assert (await client.post("/api/v1/account/pools", json={"name": "Y", "organization_ids": []})).status_code == 422
    # update
    body = {"version": pool["version"], "name": "Banche e utility", "organization_ids": [str(w["a"]), str(w["b"])]}
    up = await client.patch(f"/api/v1/account/pools/{pool['id']}", json=body)
    assert up.status_code == 200 and set(up.json()["organization_ids"]) == {str(w["a"]), str(w["b"])}
    # a second pool, then delete it: the first stays
    p2 = (await client.post("/api/v1/account/pools", json={"name": "Temp", "organization_ids": [str(w["b"])]})).json()
    assert (await client.delete(f"/api/v1/account/pools/{p2['id']}")).status_code == 204
    assert [p["id"] for p in (await client.get("/api/v1/account/pools")).json()] == [pool["id"]]
    # another user sees none of ana's pools and cannot delete one
    await sign_in(client, "admin@pool.test")
    assert (await client.get("/api/v1/account/pools")).json() == []
    assert (await client.delete(f"/api/v1/account/pools/{pool['id']}")).status_code == 404


async def test_queue_filters_by_multiple_organizations(client):
    w = _world()
    await sign_in(client, "ana@pool.test")
    both = (await client.get(f"/api/v1/alarms?organization_id={w['a']}&organization_id={w['b']}")).json()
    assert {i["title"] for i in both["items"]} == {"Alarm A", "Alarm B"}
    one = (await client.get(f"/api/v1/alarms?organization_id={w['a']}")).json()
    assert {i["title"] for i in one["items"]} == {"Alarm A"}


async def test_update_needs_the_current_version(client):
    w = _world()
    await sign_in(client, "ana@pool.test")
    pool = (await client.post("/api/v1/account/pools", json={"name": "Banche", "organization_ids": [str(w["a"])]})).json()
    url = f"/api/v1/account/pools/{pool['id']}"
    assert (await client.patch(url, json={"name": "X"})).status_code == 422
    assert (await client.patch(url, json={"version": pool["version"], "name": "X"})).json()["version"] == pool["version"] + 1
    stale = await client.patch(url, json={"version": pool["version"], "name": "Y"})
    assert stale.status_code == 409 and stale.json()["error"]["code"] == "pool_conflict"


async def test_saved_queue_state_keeps_only_an_own_pool(client):
    w = _world()
    await sign_in(client, "ana@pool.test")
    pool = (await client.post("/api/v1/account/pools", json={"name": "Banche", "organization_ids": [str(w["a"])]})).json()

    async def saved(**state):
        assert (await client.put("/api/v1/account/alarm-queue", json=state)).status_code == 204
        return (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"]

    # every view of the queue can be saved, the stalled one included
    state = await saved(view="stalled", pool=pool["id"])
    assert state["pool"] == pool["id"] and state["view"] == "stalled"
    await client.delete(f"/api/v1/account/pools/{pool['id']}")
    assert (await saved(pool=pool["id"]))["pool"] is None


async def test_counters_follow_the_organization_filter(client):
    w = _world()
    await sign_in(client, "ana@pool.test")
    qs = f"?organization_id={w['a']}"
    assert (await client.get("/api/v1/alarms/counts")).json()["open"] == 2
    assert (await client.get(f"/api/v1/alarms/counts{qs}")).json()["open"] == 1
    trend = (await client.get(f"/api/v1/alarms/trend{qs}")).json()
    assert trend["received_24h"] == 1 and trend["open_by_severity"]["high"] == 1
    # an organization out of the user's scope counts nothing, never everything
    assert (await client.get(f"/api/v1/alarms/counts?organization_id={w['d']}")).json()["open"] == 0
    for path in ("counts", "trend"):
        assert (await client.get(f"/api/v1/cases/{path}{qs}")).status_code == 200


async def test_case_counters_follow_the_organization_filter(client):
    w = _world()
    with owner_conn() as c:
        for n, oid in enumerate((w["a"], w["b"]), 1):
            aid = c.execute("SELECT id FROM alarms WHERE organization_id = %s", (oid,)).fetchone()[0]
            cid = uuid.uuid4()
            c.execute("INSERT INTO cases (id, tenant_id, organization_id, number, title, severity, status, subjects, "
                      "lead_alarm_id, reason, alarm_count, version) "
                      "VALUES (%s,%s,%s,%s,'Case','high','to_verify','[]',%s,'grouping',1,1)",
                      (cid, w["tid"], oid, n, aid))
            c.execute("UPDATE alarms SET case_id = %s WHERE id = %s", (cid, aid))
    await sign_in(client, "ana@pool.test")
    assert (await client.get("/api/v1/cases/trend")).json()["to_verify"] == 2
    qs = f"?organization_id={w['a']}"
    assert (await client.get(f"/api/v1/cases/trend{qs}")).json()["to_verify"] == 1
    assert (await client.get(f"/api/v1/cases/counts{qs}")).json()["open"] == 1


async def test_bulk_assign_lists_the_organization_handlers(client):
    w = _world()
    await sign_in(client, "admin@pool.test")
    r = await client.get(f"/api/v1/alarms/assignable?organization_id={w['a']}")
    assert r.status_code == 200 and {u["id"] for u in r.json()} >= {str(w["ana"])}
    other = await client.get(f"/api/v1/alarms/assignable?organization_id={w['d']}")
    assert str(w["ana"]) not in {u["id"] for u in other.json()}  # not in her scope
