"""The evaluation of the cases: alarms that Nexum puts together, what each is, and how the verdicts are compared."""

import json
import uuid

import httpx
import pytest
from simulator import engine, logs
from simulator import evaluation as source

from app import cli
from app.ai import engine as ai_engine
from app.ai import runs as inv_runs
from app.sim import evaluation_cases
from app.sim import service as sim
from tests.conftest import owner_conn, sign_in
from tests.test_ai import _provider
from tests.test_investigation import Fakes, _triage
from tests.test_simulator import simulator  # noqa: F401  (fixture)

SIZES = {"one-attack": 4, "attack-and-routine": 4, "maintenance": 3, "one-hand-three-accounts": 4, "routine-then-attack": 2,
         "failed-then-stolen": 3}


def test_the_alarms_and_their_logs():
    now = engine.now()
    key = source.key_for(now, groups=True)
    tl = source.timeline(key)
    answers = source.answers(key)
    assert {k: sum(a["case"] == k for a in answers) for k in SIZES} == SIZES and len(tl.incidents(key, now)) == 20
    assert "eval" not in key and source.timeline(source.key_for(now)).groups is False
    schemas = {name: {c for c, _ in cols} | {"Timestamp"} for name, cols in logs.SCHEMAS.items()}
    for table, rows in logs.tables(tl, key, now).items():
        assert all(set(r) <= schemas[table] and r["TimeGenerated"] <= now for r in rows if table != "Usage"), table


class Model(Fakes):
    """A model that knows the truth (`right`), or finds an attack everywhere and links nothing."""

    def __init__(self, right: bool):
        super().__init__()
        self.right = right
        self.truth = {f"#{2201 + n}": a for n, a in enumerate(source.answers(source.key_for(engine.now(), groups=True)))}

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if triage := _triage(body):
            return triage
        context = json.loads(body["messages"][1]["content"].split("\n", 1)[1])
        looked = [json.loads(m["content"]) for m in body["messages"] if m["role"] == "tool"]
        if not looked:  # what ties them: a link without its step is not accepted
            calls = [{"id": f"r{n}", "type": "function", "function": {"name": "related_alarms", "arguments": json.dumps(
                {"value": e["value"]})}} for n, e in enumerate(context["entities"])]
            said = {"role": "assistant", "content": None, "tool_calls": calls}
            return httpx.Response(200, json={"choices": [{"message": said}],
                                             "usage": {"prompt_tokens": 1, "completion_tokens": 1}})
        ties = [r["step"] for r in looked if r.get("alarms")]
        mine = self.truth[context["incident"]]
        attack = not self.right or mine["expected"] == "malicious"
        candidates = (context.get("chain_candidates") or {}).get("alarms", [])
        linked = [c for c in candidates if self.right and self.truth[c["ref"]]["case"] == mine["case"]
                  and all(self.truth[c["ref"]][k] == mine[k] for k in ("expected", "apart"))]
        args = {"outcome": "true_positive_malicious" if attack else "benign", "confidence": 0.9, "summary": "S.",
                "analysis": "A.",
                "category": "other", "severity": {"value": "medium" if self.right and mine["apart"] else "high", "reason": "r"},
                "evidence": [], "questions": [],
                "events": [{"title": "E", "status": "suspected", "steps": [2]}],
                "source_update": {"comment": "C.", "tags": []},
                "chain": {"role": "R",
                          "alarms": [{"key": c["key"], "role": "R", "reason": "Same.", "steps": ties} for c in linked],
                          "left_out": [{"key": c["key"], "reason": "Other."} for c in candidates if c not in linked]}}
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": "v", "type": "function", "function": {
            "name": "propose_verdict", "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


@pytest.mark.parametrize("right", [True, False])
async def test_the_cases_are_started_and_compared(client, simulator, monkeypatch, capsys, right):  # noqa: F811
    queued: list[uuid.UUID] = []

    async def enqueue(run_id):
        queued.append(run_id)

    monkeypatch.setattr(inv_runs, "enqueue", enqueue)
    loaded = await sim.load("mssp-demo", "it")
    await sign_in(client, loaded.users[0].email, loaded.users[0].password)
    pid = await _provider(client)
    v = (await client.get("/api/v1/ai/settings")).json()["version"]
    assert (await client.patch("/api/v1/ai/settings", json={"version": v, "sections": {
        "provider": {"provider_id": pid}}})).status_code == 200

    assert await cli.eval_command("report", cases=True) == 1
    assert await cli.eval_command("start", cases=True) == 0 and "6 cases under investigation" in capsys.readouterr().out
    with owner_conn() as c:  # each group is one case, led by its first alarm; no alarm repeats another
        rows = c.execute("SELECT a.external_ref, a.case_id, a.duplicate_of, k.main_alarm_id = a.id FROM alarms a "
                         "JOIN cases k ON k.id = a.case_id ORDER BY 1").fetchall()
    assert len(rows) == 20 and not any(r[2] for r in rows)
    assert [r[0] for r in rows if r[3]] == ["#2201", "#2205", "#2209", "#2212", "#2216", "#2218"]
    assert [x.result for x in (await evaluation_cases.report())[2]] == ["waiting"] * 6

    model = Model(right)
    while queued:
        await ai_engine.run_analysis(queued.pop(0), transport=model)
    lines = {x.key: x for x in (await evaluation_cases.report())[2]}
    assert {k: len(x.alarms) for k, x in lines.items()} == SIZES
    assert await cli.eval_command("report", cases=True) == 0
    out = capsys.readouterr().out
    if right:
        assert {x.result for x in lines.values()} == {"right"}, out
        assert "Right 6 of 6." in out and "closed as legitimate: none" in out
    else:
        assert {k for k, x in lines.items() if x.result == "wrong"} == set(SIZES)
        assert lines["one-attack"].apart and "of the same attack, left out" in out  # an attack everywhere, but nothing linked
        assert lines["failed-then-stolen"].apart == ["#2219"]  # about the most severe, though not the first
        assert not lines["routine-then-attack"].apart  # the attack is one alarm: it is on its own
    assert await cli.eval_command("remove") == 0
    with owner_conn() as c:
        assert c.execute("SELECT count(*) FROM alarms").fetchone()[0] == 0
