"""The views of the alarm queue and of the case list: what each one holds, and counts that match the lists."""

import uuid

from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in

ALARM_VIEWS = ("awaiting", "needs_analyst", "failed", "running", "open", "unassigned", "mine", "stalled",
               "waiting_organization", "escalated", "closed_recent", "all")
CASE_VIEWS = ("to_verify", "awaiting", "needs_analyst", "failed", "running", "open", "mine", "all")


def _world() -> dict:
    tid = make_tenant("Acme")
    org = make_organization(tid, "Banca Orizzonte")
    w = {"tid": tid, "org": org, "k": make_connector(tid, org, "BO"), "k2": make_connector(tid, org, "BO-2"),
         "user": make_user("lead@acme.test", "soc_lead", tid), "names": {}}
    with owner_conn() as c:
        c.execute("UPDATE tenants SET stalled_warn_hours = 4 WHERE id = %s", (tid,))
    return w


def _alarm(w: dict, name: str, severity: str = "high", connector: str = "k", run: tuple | None = None,
           closed: bool = False) -> uuid.UUID:
    """`run`: the status, review state and error code of its investigation."""
    aid = make_alarm(w["tid"], w["org"], w[connector], name, severity)
    w["names"][str(aid)] = name
    with owner_conn() as c:
        if run:
            rid = uuid.uuid4()
            c.execute("INSERT INTO ai_runs (id, tenant_id, organization_id, alarm_id, kind, mode, trigger, status, review_state, "
                      "error_code, requested_label, investigation_id, version, input_tokens, output_tokens) "
                      "VALUES (%s,%s,%s,%s,'investigation','llm','manual',%s,%s,%s,'x',%s,1,0,0)",
                      (rid, w["tid"], w["org"], aid, *run, rid))
        if closed:
            c.execute("UPDATE alarms SET state = 'closed', outcome = 'benign', closed_at = now() WHERE id = %s", (aid,))
    return aid


async def _views(client, w: dict, path: str, views: tuple, **filters) -> dict:
    """What each view lists, after checking that the menus' counts say the same."""
    counts = (await client.get(f"/api/v1/{path}/counts", params=filters)).json()
    out = {}
    for view in views:
        params = {"view": view, **filters}
        body = (await client.get(f"/api/v1/{path}", params=params)).json()
        rows = body["items"] if path == "alarms" else body
        assert counts[view] == len(rows), (path, view)
        by_severity = (await client.get(f"/api/v1/{path}/severity-counts", params=params)).json()
        if "severity" not in filters:
            assert sum(by_severity.values()) == len(rows), (path, view)
        out[view] = {w["names"][r["id"] if path == "alarms" else r["main_alarm_id"]] for r in rows}
    return out


async def test_an_investigation_that_failed_has_its_own_view_and_the_counts_follow_every_filter(client):
    w = _world()
    ids = [_alarm(w, "awaiting", run=("succeeded", "awaiting", None)),
           _alarm(w, "analyst", run=("succeeded", "needs_analyst", None), connector="k2"),
           _alarm(w, "failed", run=("failed", "needs_analyst", "llm_unavailable")),
           _alarm(w, "stopped", run=("failed", None, "stopped"), severity="low"),
           _alarm(w, "running", run=("running", None, None))]
    _alarm(w, "running, closed", run=("running", None, None), closed=True)
    stalled = _alarm(w, "stalled", severity="critical")
    with owner_conn() as c:
        c.execute("UPDATE alarms SET state = 'acknowledged', owner_id = %s, acknowledged_at = now() - interval '2 days', "
                  "owner_active_at = now() - interval '2 days' WHERE id = %s", (w["user"], stalled))
    await sign_in(client, "lead@acme.test")

    out = await _views(client, w, "alarms", ALARM_VIEWS)
    assert out["awaiting"] == {"awaiting"} and out["needs_analyst"] == {"analyst"}
    assert out["failed"] == {"failed", "stopped"} and out["running"] == {"running"}
    assert out["stalled"] == out["mine"] == {"stalled"} and len(out["all"]) == 7 and len(out["open"]) == 6
    assert (await _views(client, w, "alarms", ALARM_VIEWS, severity="low"))["open"] == {"stopped"}
    assert (await _views(client, w, "alarms", ALARM_VIEWS, connector_id=str(w["k2"])))["open"] == {"analyst"}
    assert (await _views(client, w, "alarms", ALARM_VIEWS, q="stopp"))["failed"] == {"stopped"}

    with owner_conn() as c:  # a case led by each of them, with a second alarm
        for lead in ids:
            other = make_alarm(w["tid"], w["org"], w["k"], "other", "low")
            cid = c.execute("INSERT INTO cases (id, tenant_id, organization_id, title, subjects, reason, severity, status, "
                            "main_alarm_id, alarm_count, version) SELECT gen_random_uuid(), tenant_id, organization_id, title, "
                            "'[\"h\"]', 'grouping', severity, 'confirmed', id, 2, 1 FROM alarms WHERE id = %s RETURNING id",
                            (lead,)).fetchone()[0]
            c.execute("UPDATE alarms SET case_id = %s, case_status = 'confirmed' WHERE id = ANY(%s)", (cid, [lead, other]))
            c.execute("UPDATE ai_runs SET case_id = %s WHERE alarm_id = %s", (cid, lead))
    out = await _views(client, w, "cases", CASE_VIEWS)
    assert out["awaiting"] == {"awaiting"} and out["needs_analyst"] == {"analyst"}
    assert out["failed"] == {"failed", "stopped"} and out["running"] == {"running"} and len(out["all"]) == 5
    assert (await _views(client, w, "cases", CASE_VIEWS, severity="low"))["open"] == {"stopped"}
    assert (await _views(client, w, "cases", CASE_VIEWS, q="stopp"))["all"] == {"stopped"}
