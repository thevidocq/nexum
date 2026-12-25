"""A rejected verdict starts the investigation again, led by the analyst's reason: classification, Mentis, queries and
verdict. A run whose queries read nothing gives no new verdict."""

import json
import uuid

import httpx

from app.ai import engine, run_control
from app.core.db import session_scope
from tests.conftest import owner_conn
from tests.test_investigation import simulated  # noqa: F401  (fixture)
from tests.test_investigation_stages import Model, _setup

REASON = "Le query usano ago(): ripetile dal 16/12 12:00 al 17/12 09:00 e verifica chi ha cambiato la policy di audit."


async def _investigated(client, mentis: bool = False) -> tuple[str, dict]:
    w = await _setup(client, mentis=mentis)
    url = f"/api/v1/alarms/{w['alarm']}/investigations"
    first = (await client.post(url)).json()["id"]
    assert await engine.run_analysis(uuid.UUID(first), transport=Model()) == "succeeded"
    return url, (await client.get(url)).json()[0]


async def _reject(client, url: str, run: dict) -> uuid.UUID:
    r = await client.post(f"{url}/{run['id']}/reject",
                          json={"version": run["version"], "reason": REASON, "investigate_again": True})
    assert r.status_code == 204, r.text
    return uuid.UUID((await client.get(url)).json()[0]["id"])


def _last_user(body: dict) -> str:
    return [m for m in body["messages"] if m["role"] == "user"][-1]["content"]


async def test_a_rejection_starts_again_from_the_classification_with_its_reason(client, simulated):  # noqa: F811
    url, first = await _investigated(client, mentis=True)
    model = Model()
    assert await engine.run_analysis(await _reject(client, url, first), transport=model) == "succeeded"
    run = (await client.get(url)).json()[0]
    assert run["investigation_id"] == run["id"] != first["investigation_id"]  # a new investigation, its steps from 1
    assert [s["seq"] for s in run["steps"]] == list(range(1, len(run["steps"]) + 1))
    kinds = [s["kind"] for s in run["steps"]]
    assert kinds[:2] == ["request", "triage"] and "query" in kinds and kinds[-1] == "verdict"

    classified = [b for b in model.sent if [t["function"]["name"] for t in b["tools"]] == ["classify_alarm"]]
    assert len(classified) == 2  # the first reading, then with Mentis: both read the reason and what was rejected
    for body in classified:
        asked = _last_user(body)
        assert REASON in asked and '"rejected_verdict": {"outcome": "true_positive_malicious"' in asked
    # Mentis is asked about the reason first, and again before the verdict.
    questions = model.mentis.mentis_questions
    assert "ha rifiutato il verdetto" in questions[0] or "rejected the previous verdict" in questions[0]
    assert REASON in questions[0] and REASON in questions[-1]
    assert sum(REASON in q for q in questions) == 2  # not asked a third time as a plain request
    # The screening: the new classification, then the earlier steps and the reason, last and point by point.
    screening = next(b for b in model.sent if "query_source" in [t["function"]["name"] for t in b["tools"]])
    users = [m["content"] for m in screening["messages"] if m["role"] == "user"]
    assert users[1].startswith("First-stage classification") and "point by point" in users[2] and REASON in users[2]
    assert "never cite them" in users[2] and "SigninLogs" in users[2] and '"step"' not in users[2]


async def test_a_rejection_that_failed_starts_again_with_its_reason(client, simulated):  # noqa: F811
    url, first = await _investigated(client)
    assert await engine.run_analysis(await _reject(client, url, first), transport=RelativeTime()) == "failed"
    lost = (await client.get(url)).json()[0]
    assert lost["error_code"] == "no_new_data" and lost["review_state"] == "needs_analyst"  # no verdict stands
    run = (await client.post(url, json={"request": REASON})).json()
    assert run["investigation_id"] == run["id"]
    assert await engine.run_analysis(uuid.UUID(run["id"]), transport=Model()) == "succeeded"
    assert (await client.get(url)).json()[0]["steps"][0]["data"]["rejection"] is True


async def test_a_request_goes_on_without_a_new_classification(client, simulated):  # noqa: F811
    url, _ = await _investigated(client)
    run_id = (await client.post(url, json={"request": "Other hosts?"})).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Model()) == "succeeded"
    assert "triage" not in [s["kind"] for s in (await client.get(url)).json()[0]["steps"]]


class RelativeTime(Model):
    """A model whose queries are all refused, and that proposes a verdict anyway."""

    def __init__(self):
        super().__init__()
        self.answered = 0

    async def handle_async_request(self, request):
        if request.url.host != "llm.local":
            return await super().handle_async_request(request)
        body = json.loads(request.content)
        if "query_source" not in [t["function"]["name"] for t in body["tools"]]:
            return await super().handle_async_request(request)
        self.answered += 1
        name, args = ("query_source", {"query": "SigninLogs | where TimeGenerated > ago(4h)", "purpose": "p"}) \
            if self.answered == 1 else ("propose_verdict", {"outcome": "benign", "confidence": 0.9, "summary": "s"})
        self.sent.append(body)
        msg = {"role": "assistant", "content": None, "tool_calls": [{"id": f"r{self.answered}", "type": "function",
               "function": {"name": name, "arguments": json.dumps(args)}}]}
        return httpx.Response(200, json={"choices": [{"message": msg}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}})


async def test_a_request_whose_queries_read_nothing_leaves_the_verdict_before_it(client, simulated):  # noqa: F811
    url, first = await _investigated(client)
    run_id = (await client.post(url, json={"request": "Other hosts?"})).json()["id"]
    model = RelativeTime()
    assert await engine.run_analysis(uuid.UUID(run_id), transport=model) == "failed"
    assert model.answered == 3  # told once to correct its queries before giving up
    runs = (await client.get(url)).json()
    assert runs[0]["error_code"] == "no_new_data" and runs[0]["review_state"] is None
    assert runs[1]["id"] == first["id"] and runs[1]["review_state"] == first["review_state"]
    ok = await client.post(f"{url}/{first['id']}/approve", json={"version": runs[1]["version"], "comment": "x"})
    assert ok.status_code == 204, ok.text


async def test_a_verdict_whose_queries_all_wait_says_so(client, simulated):  # noqa: F811
    url, _ = await _investigated(client)
    t = (await client.get("/api/v1/ai/settings")).json()
    r = await client.patch("/api/v1/ai/settings", json={"version": t["version"], "sections": {
        "approval": {**t["effective"]["approval"], "queries": "approval"}}})
    assert r.status_code == 200, r.text
    run_id = (await client.post(url, json={"request": "Other hosts?"})).json()["id"]
    assert await engine.run_analysis(uuid.UUID(run_id), transport=Model()) == "succeeded"
    issues = (await client.get(url)).json()[0]["result"]["verdict"]["check"]["issues"]
    assert issues[0] == {"level": 1, "code": "queries_waiting"}


async def test_a_rejection_whose_worker_stopped_waits_for_an_analyst(client, simulated):  # noqa: F811
    """No verdict stands and nobody asked to stop it: it is listed as any other failure, not hidden."""
    url, first = await _investigated(client)
    run_id = await _reject(client, url, first)
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now() - interval '10 minutes' WHERE id = %s", (run_id,))
    async with session_scope("platform") as db:
        assert await run_control.recover_lost(db) == {"interrupted": 1}
    lost = (await client.get(url)).json()[0]
    assert (lost["error_code"], lost["review_state"]) == ("interrupted", "needs_analyst")


async def test_a_request_whose_worker_stopped_leaves_the_verdict_before_it(client, simulated):  # noqa: F811
    url, first = await _investigated(client)
    run_id = (await client.post(url, json={"request": "Check the VPN."})).json()["id"]
    with owner_conn() as c:
        c.execute("UPDATE ai_runs SET status = 'running', started_at = now() - interval '10 minutes' WHERE id = %s", (run_id,))
    async with session_scope("platform") as db:
        assert await run_control.recover_lost(db) == {"interrupted": 1}
    lost, before = (await client.get(url)).json()
    assert lost["review_state"] is None and before["review_state"] == first["review_state"]
