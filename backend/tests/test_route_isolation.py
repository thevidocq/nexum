"""Every route of the API, read from its OpenAPI schema, against the ids of another tenant and of an organization out of
the user's scope, and against each role.

The tables below classify the routes. A new route, a new id in a path, a query or a body, or a permission that is not
in them fails the test that says what is missing: add it here with what it must answer.
"""

import itertools
import re
import uuid
from datetime import UTC, datetime

import pytest

from app.core.db import session_scope
from app.core.permissions import ROLE_PERMISSIONS, Perm, Role
from app.main import app
from app.models import (
    AiRun,
    CaseMergeProposal,
    GuardrailRule,
    Integration,
    InvestigationStep,
    LlmProvider,
    OrganizationPool,
    OutboxItem,
    TuningProposal,
)
from app.models import Case as CaseRow
from tests.conftest import make_alarm, make_connector, make_organization, make_tenant, make_user, owner_conn, sign_in

ALARM = "/api/v1/alarms/{alarm_id}"
RUN = ALARM + "/investigations/{run_id}"
ORG = "/api/v1/organizations/{organization_id}"
CASE = "/api/v1/cases/{case_id}"
CONNECTOR = "/api/v1/connectors/{connector_id}"
V = {"version": 1}

# Reachable without a session, or by any signed-in user on their own account only.
OPEN = {"GET /health/live", "GET /health/ready", "GET /metrics", "POST /api/v1/auth/login", "POST /api/v1/auth/mfa",
        "POST /api/v1/auth/invitations/info", "POST /api/v1/auth/invitations/accept", "POST /api/v1/auth/password-reset"}
SIGNED_IN = {"POST /api/v1/client-errors", "POST /api/v1/auth/logout", "GET /api/v1/auth/me", "PATCH /api/v1/account",
             "PUT /api/v1/account/alarm-queue", "POST /api/v1/account/password", "GET /api/v1/account/sessions",
             "DELETE /api/v1/account/sessions/{session_id}", "GET /api/v1/account/pools", "POST /api/v1/account/pools",
             "PATCH /api/v1/account/pools/{pool_id}", "DELETE /api/v1/account/pools/{pool_id}"}

# The permission each other route asks for (any of them, where there are two).
PERMISSIONS: dict[Perm | tuple[Perm, ...], str] = {
    Perm.SETTINGS_MANAGE: f"""
        GET /api/v1/settings | PATCH /api/v1/settings | GET /api/v1/ai/settings | PATCH /api/v1/ai/settings
        GET /api/v1/ai/providers | POST /api/v1/ai/providers | GET /api/v1/ai/provider-kinds
        POST /api/v1/ai/providers/models | POST /api/v1/ai/providers/model-limits
        PATCH /api/v1/ai/providers/{{provider_id}} | DELETE /api/v1/ai/providers/{{provider_id}}
        POST /api/v1/ai/providers/{{provider_id}}/test | POST /api/v1/ai/mentis/test | GET /api/v1/ai/mentis/customers
        GET {ORG}/ai | PATCH {ORG}/ai | GET /api/v1/ai/prompts | GET /api/v1/ai/prompts/{{key}}
        POST /api/v1/ai/prompts/{{key}}/versions | POST /api/v1/ai/prompts/{{key}}/activate
        POST /api/v1/ai/prompts/{{key}}/preview | GET /api/v1/guardrails | GET /api/v1/guardrails/{{key}}
        PATCH /api/v1/guardrails/{{key}} | GET {ORG}/guardrails | GET {ORG}/guardrails/{{key}}
        GET /api/v1/settings/data | POST /api/v1/settings/data/purge
        PATCH {ORG}/guardrails/{{key}} | POST {ORG}/guardrail-rules | POST {ORG}/guardrail-rules/preview
        GET {ORG}/guardrail-rules/{{rule_id}} | PATCH {ORG}/guardrail-rules/{{rule_id}}
        DELETE {ORG}/guardrail-rules/{{rule_id}}""",
    Perm.ORGANIZATION_READ: f"GET /api/v1/organizations | GET {ORG}",
    Perm.ORGANIZATION_MANAGE: f"POST /api/v1/organizations | PATCH {ORG} | DELETE {ORG}",
    Perm.USER_READ: "GET /api/v1/users",
    Perm.USER_MANAGE: """
        POST /api/v1/users | PATCH /api/v1/users/{user_id} | DELETE /api/v1/users/{user_id}
        POST /api/v1/users/{user_id}/reset-mfa | POST /api/v1/users/{user_id}/reset-link
        POST /api/v1/users/{user_id}/invitation""",
    (Perm.AUDIT_READ, Perm.PLATFORM_AUDIT_READ): "GET /api/v1/audit | GET /api/v1/audit/export.csv",
    Perm.CONNECTOR_READ: f"""
        GET /api/v1/connector-types | GET /api/v1/connectors | GET {CONNECTOR} | GET {CONNECTOR}/runs
        GET {CONNECTOR}/errors | GET {CONNECTOR}/quarantine | GET {CONNECTOR}/schema | GET {ORG}/integrations
        GET /api/v1/status""",
    Perm.CONNECTOR_MANAGE: f"""
        POST /api/v1/connectors | PATCH {CONNECTOR} | DELETE {CONNECTOR} | POST {CONNECTOR}/test
        POST {CONNECTOR}/schema/refresh | POST {ORG}/integrations | PATCH {ORG}/integrations/{{integration_id}}
        DELETE {ORG}/integrations/{{integration_id}} | POST {ORG}/integrations/{{integration_id}}/test
        POST {ORG}/integrations/{{integration_id}}/lookup""",
    Perm.ALARM_READ: f"""
        GET /api/v1/alarms | GET /api/v1/alarms/counts | GET /api/v1/alarms/trend | GET /api/v1/alarms/severity-counts
        GET {ALARM} | GET {ALARM}/related | GET {ALARM}/raw | GET {ALARM}/journal | GET {ALARM}/investigations
        GET {RUN}/trace | GET {ALARM}/playbook-runs | GET {ALARM}/relations | GET {ALARM}/relations/alarms
        GET /api/v1/cases | GET /api/v1/cases/severity-counts | GET /api/v1/cases/counts | GET /api/v1/cases/trend
        GET {CASE} | GET {CASE}/journal | GET {CASE}/investigations | GET /api/v1/tuning""",
    Perm.ALARM_HANDLE: f"""
        POST /api/v1/alarms/bulk | POST {ALARM}/take | POST {ALARM}/separate | POST {ALARM}/release | POST {ALARM}/state
        GET {ALARM}/case-candidates
        POST {ALARM}/journal | POST {RUN}/approve | POST {RUN}/reject | POST {RUN}/steps/{{seq}}/run
        POST {RUN}/steps/{{seq}}/dismiss | POST {ALARM}/source-updates/{{item_id}}/resend | POST /api/v1/cases/bulk
        POST /api/v1/alarms/not-analysed | POST /api/v1/cases/not-analysed
        POST /api/v1/cases | POST {CASE}/alarms/{{alarm_id}}/detach | POST {CASE}/alarms | POST {CASE}/merge
        POST {CASE}/actions | POST {CASE}/merge-proposals/{{proposal_id}}/dismiss
        POST /api/v1/tuning/{{proposal_id}}/decision""",
    Perm.ALARM_ASSIGN_ANY: f"GET /api/v1/alarms/assignable | POST {ALARM}/assign | GET {ALARM}/assignees",
    Perm.ALARM_CLOSE: f"POST {ALARM}/close",
    Perm.ALARM_REOPEN: f"POST {ALARM}/reopen",
    Perm.AI_USE: f"""
        POST {ALARM}/investigations | POST {CASE}/investigations | POST {RUN}/stop | GET {CASE}/reputation
        POST {CASE}/reputation | GET {ALARM}/reputation | POST {ALARM}/reputation""",
    Perm.PLAYBOOK_RUN: f"""
        GET {ALARM}/playbooks | POST {ALARM}/playbook-runs | POST {ALARM}/playbook-runs/{{item_id}}/resend""",
}
# Every route under /api/v1/platform/ asks for this one.
PLATFORM = Perm.PLATFORM_MANAGE

RULE = {"name": "R", "conditions": [{"field": "severity", "op": "is", "values": ["high"]}],
        "actions": [{"type": "analyst"}]}
# What each write is sent, so that the id is what it is refused for (never the form of the request).
BODIES: dict[str, dict] = {
    f"PATCH {ORG}/ai": {"version": 0, "sections": {}},
    f"PATCH {ORG}/guardrails/{{key}}": {"version": 0, "active": False},
    f"POST {ORG}/guardrail-rules": RULE,
    f"POST {ORG}/guardrail-rules/preview": {"conditions": RULE["conditions"]},
    f"PATCH {ORG}/guardrail-rules/{{rule_id}}": {**RULE, "version": 1, "enabled": False},
    f"POST {ORG}/integrations": {"plugin": "virustotal", "name": "X", "config": {}},
    f"POST {ORG}/integrations/{{integration_id}}/lookup": {"operation": "x"},
    "PATCH /api/v1/ai/providers/{provider_id}": {"version": 1, "name": "Taken", "model": "m"},
    f"POST {ALARM}/close": {"version": 1, "outcome": "benign", "note": "n"},
    f"POST {ALARM}/reopen": {"version": 1, "note": "n"},
    f"POST {ALARM}/state": {"version": 1, "state": "escalated"},
    f"POST {CASE}/actions": {"version": 1, "action": "take"},
    f"POST {CASE}/reputation": {"value": "example.com"},
    f"POST {ALARM}/reputation": {"value": "example.com"},
    f"POST {ALARM}/journal": {"type": "note", "body": "n"},
    f"POST {RUN}/reject": {"version": 1, "reason": "n"},
    "POST /api/v1/tuning/{proposal_id}/decision": {"version": 1, "decision": "accepted"},
}
# What a read needs in its query, for the same reason.
QUERIES: dict[str, dict] = {f"GET {x}": {"value": "example.com"} for x in
                            (f"{CASE}/reputation", f"{ALARM}/reputation", f"{ALARM}/relations/alarms")}

# Ids in a body or a query: what is sent with the other's id in it, and the codes that refuse it. "none": nothing
# found, nothing done (an empty list, zero counts, every item skipped).
IN_BODY: dict[str, tuple[dict, set[str]]] = {
    "POST /api/v1/account/pools organization_ids": ({"name": "P", "organization_ids": ["{organization_id}"]},
                                                    {"organization_out_of_scope"}),
    "PATCH /api/v1/account/pools/{pool_id} organization_ids": (
        {"version": 1, "organization_ids": ["{organization_id}"]}, {"organization_out_of_scope"}),
    "POST /api/v1/settings/data/purge organization_ids": (
        {"organization_ids": ["{organization_id}"], "alarms": True}, {"organization_not_found"}),
    "POST /api/v1/users organization_ids": (
        {"email": "n@a.test", "display_name": "N", "role": "analyst", "organization_ids": ["{organization_id}"]},
        {"unknown_organization"}),
    "PATCH /api/v1/users/{user_id} organization_ids": (
        {"version": 1, "organization_ids": ["{organization_id}"]}, {"unknown_organization"}),
    "POST /api/v1/connectors organization_id": (
        {"type": "sentinel", "organization_id": "{organization_id}", "name": "X"}, {"unknown_organization"}),
    f"PATCH {CONNECTOR} organization_id": ({"version": 1, "organization_id": "{organization_id}"},
                                           {"unknown_organization", "connector_organization_fixed"}),
    "POST /api/v1/ai/providers/models provider_id": ({"kind": "openai", "provider_id": "{provider_id}"},
                                                     {"provider_not_found"}),
    "POST /api/v1/ai/providers/model-limits provider_id": (
        {"kind": "openai", "model": "m", "provider_id": "{provider_id}"}, {"none"}),  # not read by this route
    "POST /api/v1/alarms/bulk alarm_ids": ({"action": "close", "outcome": "benign", "note": "n",
                                            "alarm_ids": ["{alarm_id}"]}, {"none"}),
    "POST /api/v1/alarms/not-analysed alarm_ids": ({"alarm_ids": ["{own:alarm_id}", "{alarm_id}"]}, {"alarm_not_found"}),
    "POST /api/v1/cases/not-analysed case_ids": ({"case_ids": ["{own:case_id}", "{case_id}"]}, {"case_not_found"}),
    "POST /api/v1/alarms/bulk user_id": ({"action": "assign", "user_id": "{user_id}", "alarm_ids": ["{own:alarm_id}"]},
                                         {"none"}),
    f"POST {ALARM}/assign user_id": ({"version": 1, "user_id": "{user_id}"},
                                     {"invalid_assignee", "assignee_out_of_scope"}),
    f"POST {ALARM}/close duplicate_of": ({"version": 1, "outcome": "duplicate", "note": "n",
                                          "duplicate_of": "{alarm_id}"}, {"alarm_not_found"}),
    # before the approval, which closes that case
    f"POST {CASE}/actions user_id": ({"version": 1, "action": "assign", "user_id": "{user_id}"},
                                     {"invalid_assignee", "assignee_out_of_scope", "forbidden"}),
    f"POST {RUN}/approve case_alarms": ({"version": 1, "comment": "c", "case_alarms": ["{alarm_id}"]}, {"ignored"}),
    f"POST {RUN}/approve case_alarms_out": ({"version": 1, "comment": "c", "case_alarms_out": ["{alarm_id}"]},
                                            {"ignored"}),
    f"POST {ALARM}/playbook-runs integration_id": ({"integration_id": "{integration_id}", "playbook_id": "p"},
                                                   {"integration_not_found"}),
    "POST /api/v1/cases/bulk case_ids": ({"action": "close", "outcome": "benign", "note": "n",
                                          "case_ids": ["{case_id}"]}, {"none"}),
    "POST /api/v1/cases/bulk user_id": ({"action": "assign", "user_id": "{user_id}", "case_ids": ["{own:case_id}"]},
                                        {"none"}),
    "POST /api/v1/cases alarm_ids": ({"alarm_ids": ["{alarm_id}", "{own:alarm_id}"], "main_alarm_id": "{own:alarm_id}"},
                                     {"alarm_not_found"}),
    "POST /api/v1/cases main_alarm_id": ({"alarm_ids": ["{alarm_id}", "{own:alarm_id}"], "main_alarm_id": "{alarm_id}"},
                                         {"alarm_not_found"}),
    "POST /api/v1/cases owner_id": ({"alarm_ids": ["{own:single}", "{own:free}"], "main_alarm_id": "{own:single}",
                                     "owner_id": "{user_id}"}, {"invalid_assignee", "forbidden"}),
    f"POST {CASE}/alarms alarm_id": ({"version": 1, "alarm_id": "{alarm_id}"}, {"alarm_not_found"}),
    f"POST {CASE}/merge other_id": ({"version": 1, "other_id": "{case_id}", "other_version": 1}, {"case_not_found"}),
    # Display preferences: an id the user cannot see is saved as none.
    "PUT /api/v1/account/alarm-queue organization_id": ({"organization_id": "{organization_id}"}, {"ignored"}),
    "PUT /api/v1/account/alarm-queue connector_id": ({"connector_id": "{connector_id}"}, {"ignored"}),
    "PUT /api/v1/account/alarm-queue pool": ({"pool": "{pool_id}"}, {"ignored"}),
}
LISTS = ("", "/counts", "/severity-counts")
IN_QUERY: dict[str, set[str]] = {
    **{f"GET /api/v1/alarms{x} {q}": {"none"} for x in LISTS for q in ("organization_id", "connector_id", "owner_id")},
    **{f"GET /api/v1/alarms{x} related_to": {"alarm_not_found"} for x in LISTS},
    **{f"GET /api/v1/cases{x} {q}": {"none"} for x in LISTS for q in ("organization_id", "connector_id")},
    "GET /api/v1/alarms/trend organization_id": {"none"}, "GET /api/v1/cases/trend organization_id": {"none"},
    "GET /api/v1/alarms/assignable organization_id": {"invalid_organization"},
    f"GET {CONNECTOR}/errors run_id": {"none"},
}
QUERY_ID = {"owner_id": "user_id", "related_to": "alarm_id"}  # what the query's name stands for


def routes() -> dict[str, dict]:
    return {f"{m.upper()} {p}": op for p, ops in app.openapi()["paths"].items() for m, op in ops.items()}


def permission_of(route: str) -> tuple[Perm, ...] | None:
    if route.split(" ", 1)[1].startswith("/api/v1/platform/"):
        return (PLATFORM,)
    for perm, listed in PERMISSIONS.items():
        if route in {" ".join(x.split()) for x in re.split(r"\||\n", listed)}:
            return perm if isinstance(perm, tuple) else (perm,)
    return None


def _uuid(schema: dict) -> bool:
    """An id, one that may be missing, or a list of them."""
    inner = [*schema.get("anyOf", []), *([schema["items"]] if "items" in schema else [])]
    return schema.get("format") == "uuid" or any(_uuid(x) for x in inner)


def body_ids(op: dict) -> list[str]:
    schema = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
    refs = [x["$ref"] for x in (schema, *schema.get("anyOf", [])) if "$ref" in x]
    out = []
    for ref in refs:
        model = app.openapi()["components"]["schemas"][ref.rsplit("/", 1)[1]]
        out += [name for name, field in model.get("properties", {}).items() if _uuid(field)]
    return out


async def objects(tid: uuid.UUID, org: uuid.UUID, tag: str) -> dict[str, str]:
    """One of everything that has an id, of one organization."""
    connector = make_connector(tid, org, f"K-{tag}")
    a1, a2, single, free = (make_alarm(tid, org, connector, f"{tag} {n}") for n in ("one", "two", "single", "free"))
    user = make_user(f"member-{tag}@x.test".lower(), "analyst", tid)
    with owner_conn() as c:
        c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)", (user, org, tid))
    session, link = uuid.uuid4(), {"tenant_id": tid, "organization_id": org}
    with owner_conn() as c:
        c.execute("INSERT INTO sessions (id, user_id, token_hash, expires_at, last_seen_at) "
                  "VALUES (%s,%s,%s, now() + interval '1 hour', now())", (session, user, tag.ljust(64, "0")))
    async with session_scope("tenant", tid) as db:
        case = CaseRow(**link, main_alarm_id=a1, title=f"Case {tag}", reason="manual", severity="high", alarm_count=2)
        other = CaseRow(**link, title=f"Other {tag}", reason="manual", severity="high")
        rid = uuid.uuid4()
        run = AiRun(id=rid, **link, alarm_id=a1, mode="llm", trigger="manual", kind="investigation", investigation_id=rid,
                    status="succeeded", requested_label="x", review_state="awaiting", finished_at=datetime.now(UTC),
                    result={"verdict": {"outcome": "benign", "confidence": 0.9, "source_update": {"comment": tag}}})
        inst = Integration(**link, plugin="virustotal", name=f"I-{tag}")
        rule = GuardrailRule(**link, name=f"R-{tag}", conditions=RULE["conditions"], actions=RULE["actions"])
        provider = LlmProvider(tenant_id=tid, name=f"P-{tag}", kind="openai", model="m")
        pool = OrganizationPool(tenant_id=tid, user_id=user, name="Pool", organization_ids=[org], version=1)
        tuning = TuningProposal(**link, connector_id=connector, rule_name=tag, false_positives=3, window_days=30,
                                exclusion=tag, rationale=tag)
        db.add_all([case, other, run, inst, rule, provider, pool, tuning])
        await db.flush()
        merge = CaseMergeProposal(tenant_id=tid, case_id=case.id, other_case_id=other.id)
        item = OutboxItem(tenant_id=tid, alarm_id=a1, connector_id=connector, run_id=rid, payload={"comment": tag},
                          status="dead", next_attempt_at=datetime.now(UTC), created_label="x")
        playbook = OutboxItem(tenant_id=tid, alarm_id=a1, integration_id=inst.id, kind="playbook_run", payload={},
                              status="dead", next_attempt_at=datetime.now(UTC), created_label="x")
        db.add_all([merge, item, playbook,
                    InvestigationStep(tenant_id=tid, run_id=rid, alarm_id=a1, seq=1, kind="query", status="held",
                                      data={"query": "SigninLogs", "start": "2026-01-01T00:00:00+00:00",
                                            "end": "2026-01-01T01:00:00+00:00"})])
        await db.flush()
        ids = {"organization_id": org, "connector_id": connector, "alarm_id": a1, "single": single, "free": free, "user_id": user,
               "case_id": case.id, "run_id": rid, "integration_id": inst.id, "rule_id": rule.id, "session_id": session,
               "provider_id": provider.id, "pool_id": pool.id, "proposal_id": tuning.id, "merge": merge.id,
               "item_id": item.id, "playbook": playbook.id}
        await db.commit()
    with owner_conn() as c:
        c.execute("UPDATE alarms SET case_id = %s, case_status = 'confirmed' WHERE id IN (%s, %s)", (case.id, a1, a2))
    return {k: str(v) for k, v in ids.items()} | {"seq": "1", "key": "min_confidence", "tag": tag}


def of(route: str, name: str, ids: dict[str, str]) -> str:
    """The object a path's id stands for: `proposal_id` and `item_id` name two kinds of things."""
    if name == "proposal_id" and "merge-proposals" in route:
        return ids["merge"]
    if name == "item_id" and "playbook-runs" in route:
        return ids["playbook"]
    return ids[name]


def filled(value, ids: dict[str, str], own: dict[str, str]):
    """A body of the tables with its ids: `{alarm_id}` from `ids`, `{own:alarm_id}` from the user's own."""
    if isinstance(value, dict):
        return {k: filled(v, ids, own) for k, v in value.items()}
    if isinstance(value, list):
        return [filled(v, ids, own) for v in value]
    if isinstance(value, str) and value.startswith("{own:"):
        return own[value[5:-1]]
    return ids[value[1:-1]] if isinstance(value, str) and value.startswith("{") else value


def body_of(route: str, mine: dict[str, str]) -> dict:
    """What a write is sent with ids of the user's own in it."""
    asked = next((body for k, (body, _) in IN_BODY.items() if k.rsplit(" ", 1)[0] == route), V)
    return filled(BODIES.get(route, asked), mine, mine)


def snapshot(where: str, value: str) -> dict[str, list]:
    """Every row of the tenant (or organization), to see that nothing of it changed."""
    with owner_conn() as c:
        tables = [r[0] for r in c.execute(
            "SELECT table_name FROM information_schema.columns WHERE table_schema = 'public' AND column_name = %s", (where,))]
        rows = {t: c.execute(f"SELECT to_jsonb(x) FROM {t} x WHERE {where} = %s", (value,)).fetchall()  # noqa: S608
                for t in tables if t != "audit_log"}
        return {t: sorted(str(r[0]) for r in found) for t, found in rows.items()}


@pytest.fixture
async def world(client):
    ta, tb = make_tenant("Tenant A"), make_tenant("Tenant B")
    a1, a2 = make_organization(ta, "Org One"), make_organization(ta, "Org Two")
    mine, sibling = await objects(ta, a1, "MINE"), await objects(ta, a2, "SIBLING")
    foreign = await objects(tb, make_organization(tb, "Foreign Org"), "FOREIGN")
    for role in Role:
        uid = make_user(f"{role.value}@a.test", role.value, None if role == Role.SUPER_ADMIN else ta, mfa_required=False)
        if role in (Role.ANALYST, Role.VIEWER):
            with owner_conn() as c:
                c.execute("INSERT INTO user_organizations (user_id, organization_id, tenant_id) VALUES (%s,%s,%s)",
                          (uid, a1, ta))
    return {"tb": str(tb), "org_two": str(a2), "mine": mine, "sibling": sibling, "foreign": foreign}


def nothing(body) -> bool:
    """An answer without a single thing in it."""
    if isinstance(body, dict):
        body = {k: v for k, v in body.items() if k != "skipped"}
        return all(nothing(v) for v in body.values())
    if isinstance(body, list):
        return all(nothing(v) for v in body)
    return body in (None, 0, "")


def test_every_route_and_every_id_is_classified():
    found = routes()
    assert [r for r in found if r not in OPEN | SIGNED_IN and permission_of(r) is None] == []
    tenant_side = {r: op for r, op in found.items() if permission_of(r) != (PLATFORM,)}
    assert [r for r, op in tenant_side.items() for x in body_ids(op) if f"{r} {x}" not in IN_BODY] == []
    assert [r for r, op in tenant_side.items() for p in op.get("parameters", [])
            if p["in"] == "query" and _uuid(p["schema"]) and f"{r} {p['name']}" not in IN_QUERY] == []


async def test_each_role_gets_only_the_routes_of_its_permissions(client, world):
    wrong = []
    for role in Role:
        client.cookies.clear()
        await sign_in(client, f"{role.value}@a.test")
        for route in routes():
            perms = permission_of(route)
            if perms is None or any(p in ROLE_PERMISSIONS[role] for p in perms):
                continue
            method, path = route.split(" ", 1)
            url = re.sub(r"\{(\w+)\}", lambda m: world["mine"].get(m[1], str(uuid.uuid4())), path)  # noqa: B023
            r = await client.request(method, url, json=body_of(route, world["mine"]) if method != "GET" else None)
            if r.status_code != 403 or r.json()["error"]["code"] != "forbidden":
                wrong.append((role.value, route, r.status_code))
    assert wrong == []
    client.cookies.clear()
    assert [r for r in routes() if r not in OPEN and (await client.request(
        *re.sub(r"\{\w+\}", "x", r).split(" ", 1))).status_code != 401] == []


@pytest.mark.parametrize(("role", "whose"), [("tenant_admin", "foreign"), ("soc_lead", "foreign"), ("analyst", "foreign"),
                                             ("viewer", "foreign"), ("analyst", "sibling"), ("viewer", "sibling")])
async def test_ids_of_others_in_a_path_are_not_found(client, world, role, whose):
    """Of another tenant, or of an organization out of the user's scope; alone, or under an object of one's own."""
    mine, theirs = world["mine"], world[whose]
    before = snapshot(*(("tenant_id", world["tb"]) if whose == "foreign" else ("organization_id", world["org_two"])))
    await sign_in(client, f"{role}@a.test")
    wrong = []
    for route in routes():
        method, path = route.split(" ", 1)
        names = [n for n in re.findall(r"\{(\w+)\}", path) if n not in ("seq", "key")]
        if not names or permission_of(route) == (PLATFORM,):
            continue
        for picked in itertools.product((True, False), repeat=len(names)):
            if not any(picked):
                continue
            taken = {n for n, other in zip(names, picked, strict=True) if other}
            url = re.sub(r"\{(\w+)\}", lambda m: of(route, m[1], theirs if m[1] in taken else mine), path)  # noqa: B023
            r = await client.request(method, url, params={"version": 1} if method == "DELETE" else QUERIES.get(route),
                                     json=body_of(route, mine) if method not in ("GET", "DELETE") else None)
            empty = method == "GET" and r.text == "[]"  # who may not use the AI analysis reads no investigation at all
            if (r.status_code not in (403, 404) and not empty) or theirs["tag"] in r.text:
                wrong.append((route, sorted(taken), r.status_code, r.text[:200]))
    assert wrong == []
    assert before == snapshot(*(("tenant_id", world["tb"]) if whose == "foreign" else ("organization_id", world["org_two"])))


@pytest.mark.parametrize(("role", "whose"), [("tenant_admin", "foreign"), ("analyst", "foreign"), ("analyst", "sibling")])
async def test_ids_of_others_in_a_body_or_a_query_are_refused(client, world, role, whose, monkeypatch):
    from app.soar import playbooks

    async def on(*_):
        return True

    monkeypatch.setattr(playbooks, "enabled", on)
    mine, theirs = world["mine"], world[whose]
    where = ("tenant_id", world["tb"]) if whose == "foreign" else ("organization_id", world["org_two"])
    before = snapshot(*where)
    await sign_in(client, f"{role}@a.test")
    with owner_conn() as c:  # a pool of the user's own, to change
        c.execute("UPDATE organization_pools SET user_id = (SELECT id FROM users WHERE email = %s) WHERE id = %s",
                  (f"{role}@a.test", mine["pool_id"]))

    wrong = []
    calls = [(k.rsplit(" ", 1)[0], filled(body, theirs, mine), None, expected) for k, (body, expected) in IN_BODY.items()]
    calls += [(k.rsplit(" ", 1)[0], None, {(n := k.rsplit(" ", 1)[1]): theirs[QUERY_ID.get(n, n)], "view": "all"}, expected)
              for k, expected in IN_QUERY.items() if not k.endswith("run_id")]
    calls.append((f"GET {CONNECTOR}/errors", None, {"run_id": theirs["run_id"]}, {"none"}))
    for route, body, query, expected in calls:
        method, path = route.split(" ", 1)
        url = re.sub(r"\{(\w+)\}", lambda m: of(route, m[1], mine), path)  # noqa: B023
        r = await client.request(method, url, json=body, params=query)
        perms = permission_of(route)
        if perms and not any(p in ROLE_PERMISSIONS[Role(role)] for p in perms):
            ok = r.status_code == 403
        elif expected == {"ignored"}:  # taken as if it were not there (or the object was decided by the call before)
            ok = r.status_code in (204, 409)
        elif expected == {"none"}:
            ok = r.status_code == 200 and nothing(r.json())
        else:
            ok = r.status_code in (403, 404, 422) and r.json()["error"]["code"] in expected
        if not ok or theirs["tag"] in r.text:
            wrong.append((route, body or query, r.status_code, r.text[:300]))
    assert wrong == []
    assert before == snapshot(*where)
    me = (await client.get("/api/v1/auth/me")).json()["alarm_queue_state"]
    assert not {theirs["organization_id"], theirs["connector_id"], theirs["pool_id"]} & {str(v) for v in me.values()}


@pytest.mark.parametrize(("role", "hidden"), [("tenant_admin", ["FOREIGN"]), ("soc_lead", ["FOREIGN"]),
                                              ("analyst", ["FOREIGN", "SIBLING"]), ("viewer", ["FOREIGN", "SIBLING"])])
async def test_lists_and_searches_show_nothing_of_others(client, world, role, hidden):
    await sign_in(client, f"{role}@a.test")
    shown = []
    for route in routes():
        method, path = route.split(" ", 1)
        if method != "GET" or "{" in path or route in OPEN or path == "/api/v1/users":
            continue  # who reads the users of the tenant (user.read) reads all of them
        r = await client.get(path, params={"view": "all"} if path.startswith(("/api/v1/alarms", "/api/v1/cases")) else None)
        shown += [(route, x) for x in hidden if x in r.text or world[x.lower()]["organization_id"] in r.text]
    for q in hidden:
        for path in ("/api/v1/alarms", "/api/v1/cases"):
            r = await client.get(path, params={"q": q, "view": "all"})
            shown += [(path, q)] if q in r.text else []
    assert shown == []
    counts = (await client.get("/api/v1/alarms/counts")).json()
    assert counts["all"] == (4 if "SIBLING" in hidden else 8)
