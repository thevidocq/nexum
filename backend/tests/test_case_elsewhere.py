"""The same attack in another case: the verdict of a case names an alarm that is in another one."""

import uuid

from tests.conftest import owner_conn, sign_in
from tests.test_case_grouping import _alarm, _case, _group, _row, _set, _world
from tests.test_case_own_life import _add_run

C = "/api/v1/cases"


async def test_the_case_says_where_its_attack_goes_on(client):
    w = _world()
    _alarm(w, "Inbox rule", hours_ago=1, account="a.ferri")
    x = _alarm(w, "Ransomware", hours_ago=1, account="m.rossi")
    y = _alarm(w, "Y", hours_ago=0.5, account="m.rossi")
    await _group()
    one, two = _row(w["alarm"], "case_id"), _row(x, "case_id")
    assert one and two and one != two
    loose = _alarm(w, "Alone", hours_ago=1, account="p.neri")
    named = [{"alarm_id": str(i), "ref": "#", "title": "t"} for i in (x, loose, w["alarm"], uuid.uuid4())] + [{"alarm_id": "bad"}]
    run = await _add_run(w, w["alarm"], case_id=one, result={"verdict": {
        "outcome": "true_positive_malicious", "confidence": 0.9, "severity": {"value": "high", "incidents": named}}})
    await sign_in(client, "admin@acme.test")

    async def found():
        return (await client.get(f"{C}/{one}")).json()["same_attack"]

    assert await found() == [{"case_id": str(two), "ref": f"CASE-{_case(two, 'number')}", "name": None,
                              "subjects": ["m.rossi"], "version": _case(two, "version"),
                              "alarms": [{"id": str(x), "ref": _row(x, "external_ref"), "title": "Ransomware"}]}]
    assert (await client.get(f"{C}/{two}")).json()["same_attack"] == []  # it has no verdict
    _set(x, state="closed", outcome="benign")
    assert await found() == [] and _row(y, "state") == "new"  # nothing open there any more
    _set(x, state="new", outcome=None)
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET review_state = 'approved' WHERE id = %s", (run,))
    assert await found() == []  # decided
