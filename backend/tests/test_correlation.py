"""The correlation engine: which alarms share an entity (all forms of an account or a host, hub values excluded,
never another organization), which candidates the investigation gets, and how its chain becomes a case."""

import datetime as dt

from app.cases import chains, duplicates
from app.cases.keys import MAX_FANOUT, keys, public_addresses, same_entities
from app.core.db import session_scope
from app.models import Alarm, Connector
from tests.conftest import make_alarm, make_connector, make_organization, owner_conn, sign_in
from tests.test_ai import world


def _entity(tid, alarm, typ, value):
    with owner_conn() as c:
        c.execute("INSERT INTO alarm_entities (tenant_id, alarm_id, type, value) VALUES (%s,%s,%s,%s)", (tid, alarm, typ, value))


def _set(alarm, **values):
    cols = ", ".join(f"{k} = %s" for k in values)
    with owner_conn() as c:
        c.execute(f"UPDATE alarms SET {cols} WHERE id = %s", (*values.values(), alarm))  # noqa: S608 - fixed keys


def _row(alarm, column):
    with owner_conn() as c:
        return c.execute(f"SELECT {column} FROM alarms WHERE id = %s", (alarm,)).fetchone()[0]  # noqa: S608


async def _candidates(w):
    async with session_scope("tenant", w["tid"]) as db:
        return await chains.candidates(db, await db.get(Alarm, w["alarm"]))


def test_keys_of_account_and_host_forms():
    upn, sam, bare = keys("account", "A.Ferri@bank.it"), keys("account", "BANK\\a.ferri"), keys("account", "a.ferri")
    assert upn & sam and upn & bare and sam & bare
    assert keys("host", "BO-WS-0114.corp.local") & keys("host", "bo-ws-0114")
    assert not keys("host", "BO-WS-0114") & keys("account", "bo-ws-0114")  # a host never meets an account
    assert not keys("mailbox", "a.ferri@evil.com") & keys("account", "BANK\\a.ferri")  # a mailbox by its full address
    assert keys("ip", "10.0.0.1") == set() and keys("account", "ab") == set()


async def test_candidates_meet_every_form_and_stay_in_the_organization(client):
    w = world()  # account a.ferri@bancaorizzonte.it, host BO-WS-0114, IPs 10.10.4.7 and 185.220.101.4
    sam = make_alarm(w["tid"], w["bo"], w["k"], "Kerberos ticket for BANCAORIZZONTE\\a.ferri")
    _entity(w["tid"], sam, "account", "BANCAORIZZONTE\\a.ferri")
    fqdn = make_alarm(w["tid"], w["bo"], w["k"], "Suspicious process on bo-ws-0114.corp.local")
    _entity(w["tid"], fqdn, "host", "bo-ws-0114.corp.local")
    private = make_alarm(w["tid"], w["bo"], w["k"], "Scan from 10.10.4.7")
    _entity(w["tid"], private, "ip", "10.10.4.7")
    closed = make_alarm(w["tid"], w["bo"], w["k"], "Old sign-in of a.ferri")
    _entity(w["tid"], closed, "account", "a.ferri@bancaorizzonte.it")
    _set(closed, state="closed", outcome="false_positive", closed_at=dt.datetime.now(dt.UTC))
    other_org = make_organization(w["tid"], "Altra Banca")
    k2 = make_connector(w["tid"], other_org, "AB-PROD")
    foreign = make_alarm(w["tid"], other_org, k2, "Sign-in of a.ferri elsewhere")
    _entity(w["tid"], foreign, "account", "a.ferri@bancaorizzonte.it")

    found = await _candidates(w)
    assert {c["alarm_id"] for c in found} == {str(sam), str(fqdn)}
    shared = {c["alarm_id"]: c["shared"] for c in found}
    assert shared[str(sam)] == ["account: BANCAORIZZONTE\\a.ferri"] and shared[str(fqdn)] == ["host: bo-ws-0114.corp.local"]


async def test_candidates_keep_those_sharing_more_then_the_closest(client):
    w = world()
    far = []
    for i in range(10):  # hours before, sharing only the host
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Old host alarm {i}", minutes_ago=600 + i)
        _entity(w["tid"], a, "host", "BO-WS-0114")
        far.append(a)
    near = []
    for i in range(10):  # minutes apart, sharing only the public IP
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Recent IP alarm {i}", minutes_ago=3 + i)
        _entity(w["tid"], a, "ip", "185.220.101.4")
        near.append(a)
    both = make_alarm(w["tid"], w["bo"], w["k"], "Host and account", minutes_ago=900)
    _entity(w["tid"], both, "host", "BO-WS-0114.corp.local")
    _entity(w["tid"], both, "account", "a.ferri")
    found = await _candidates(w)
    ids = [c["alarm_id"] for c in found]
    assert len(ids) == chains.MAX_CANDIDATES
    assert str(both) in ids  # two values in common: first, however far in time
    assert {str(a) for a in near} <= set(ids)  # then the closest in time
    times = [c["first_event_at"] for c in found]
    assert times == sorted(times)  # shown in time order


async def test_hub_values_never_join_counted_on_all_alarms(client):
    w = world()
    for i in range(MAX_FANOUT + 1):  # the public IP in more alarms than the fan-out: a gateway
        a = make_alarm(w["tid"], w["bo"], w["k"], f"Gateway {i}", minutes_ago=i)
        _entity(w["tid"], a, "ip", "185.220.101.4")
    assert await _candidates(w) == []


async def test_proposal_never_takes_an_alarm_closed_meanwhile(client):
    w = world()
    step = make_alarm(w["tid"], w["bo"], w["k"], "Inbox rule by a.ferri")
    _entity(w["tid"], step, "account", "a.ferri@bancaorizzonte.it")
    gone = make_alarm(w["tid"], w["bo"], w["k"], "Token theft by a.ferri")
    _entity(w["tid"], gone, "account", "a.ferri@bancaorizzonte.it")
    found = {c["alarm_id"]: c for c in await _candidates(w)}
    assert set(found) == {str(step), str(gone)}
    # Closed by an analyst while the investigation ran.
    _set(gone, state="closed", outcome="false_positive", closed_at=dt.datetime.now(dt.UTC))
    verdict = {"chain": {"role": "Initial access.", "alarms": [{"alarm_id": str(step), "role": "Persistence."},
                                                               {"alarm_id": str(gone), "role": "Collection."}]}}
    async with session_scope("tenant", w["tid"]) as db:
        case = await chains.propose(db, w["alarm"], verdict)
        await db.commit()
    assert case is not None and _row(step, "case_id") == case.id and _row(w["alarm"], "case_id") == case.id
    assert _row(gone, "case_id") is None
    assert _row(step, "case_status") == "to_verify" and case.status == "to_verify"  # a proposal until approved


ALL = (("account", "a.ferri@bancaorizzonte.it"), ("host", "BO-WS-0114"), ("ip", "10.10.4.7"), ("ip", "185.220.101.4"))


def _again(w, *entities, title=None):
    """The detection of the world's alarm again, on these entities (none: the same ones)."""
    a = make_alarm(w["tid"], w["bo"], w["k"], title or _row(w["alarm"], "title"))
    for typ, value in entities or ALL:
        _entity(w["tid"], a, typ, value)
    return a


async def _detect(w, *ids, what=duplicates.detect):
    async with session_scope("tenant", w["tid"]) as db:
        connector = await db.get(Connector, w["k"])
        n = await what(db, connector, list(ids))
        await db.commit()
    return n


async def test_duplicates_meet_the_account_in_another_form(client):
    w = world()
    _set(w["alarm"], rule_name="Impossible travel")
    dup = _again(w, ("account", "BANCAORIZZONTE\\A.Ferri"), ("host", "bo-ws-0114.corp.local"), *ALL[2:], title="Travel again")
    _set(dup, rule_name="Impossible travel", created_at=dt.datetime.now(dt.UTC))
    assert await _detect(w, dup) == 1 and _row(dup, "duplicate_of") == w["alarm"]


async def test_only_an_identical_alarm_is_a_duplicate(client):
    """Also where the source gives no rule (Sentinel): the same title, and all the entities the same."""
    w = world()
    other_host = _again(w, ALL[0], ("host", "BO-WS-0200"), *ALL[2:])
    other_account = _again(w, ("account", "m.riva@bancaorizzonte.it"), *ALL[1:])
    more = _again(w, *ALL, ("file_hash", "ab" * 32))
    less = _again(w, *ALL[:2])
    other_domain = _again(w, ("account", "a.ferri@evil.example"), *ALL[1:])
    same = _again(w)
    assert await _detect(w, other_host, other_account, more, less, other_domain, same) == 1
    assert _row(same, "duplicate_of") == w["alarm"]
    for a in (other_host, other_account, more, less, other_domain):
        assert _row(a, "duplicate_of") is None and _row(a, "state") == "new"


async def test_the_same_account_from_another_address_is_no_duplicate(client):
    """The user's VPN, then an attack with the stolen password: closing the first must not close the second."""
    w = world()
    away = (*ALL[:3], ("ip", "193.40.29.117"))
    elsewhere, again, once_more = _again(w, *away), _again(w, *away), _again(w)
    assert await _detect(w, elsewhere, again, once_more) == 2
    assert _row(elsewhere, "duplicate_of") is None and _row(again, "duplicate_of") == elsewhere
    assert _row(once_more, "duplicate_of") == w["alarm"]


async def test_an_organization_can_keep_them_as_duplicates(client):
    w = world()
    await sign_in(client, "admin@acme.test")
    url = f"/api/v1/organizations/{w['bo']}/guardrails"
    version = (await client.get(url)).json()["version"]
    r = await client.patch(f"{url}/duplicate_address", json={"version": version, "active": False})
    assert r.status_code == 200, r.text
    elsewhere = _again(w, *ALL[:3], ("ip", "193.40.29.117"))
    other_host = _again(w, ALL[0], ("host", "BO-WS-0200"), *ALL[2:])
    assert await _detect(w, elsewhere, other_host) == 1 and _row(elsewhere, "duplicate_of") == w["alarm"]


async def test_a_series_goes_on_from_its_last_occurrence(client):
    w = world()
    _set(w["alarm"], first_event_at=dt.datetime.now(dt.UTC) - dt.timedelta(hours=40))
    second, third = _again(w), _again(w)
    _set(second, first_event_at=dt.datetime.now(dt.UTC) - dt.timedelta(hours=20))
    assert await _detect(w, second, third) == 2
    assert _row(second, "duplicate_of") == _row(third, "duplicate_of") == w["alarm"]


async def test_an_occurrence_that_gets_another_entity_leaves_its_series(client):
    """Sentinel adds alerts to an open incident: a host that the first of the series does not have would be seen by nobody."""
    w = world()
    grown, still = _again(w), _again(w)
    assert await _detect(w, grown, still) == 2
    _set(grown, grouping_checked_at=dt.datetime.now(dt.UTC))
    _entity(w["tid"], grown, "host", "BO-SRV-DC01")
    assert await _detect(w, grown, still, w["alarm"], what=duplicates.recheck) == 1
    assert _row(grown, "duplicate_of") is None and _row(grown, "state") == "new"
    assert _row(grown, "grouping_checked_at") is None  # grouped and investigated as a new one
    assert _row(still, "duplicate_of") == w["alarm"] and _row(still, "state") == "in_series"


def test_an_account_or_a_host_without_its_domain_is_the_one_with_it():
    one = [("account", "a.ferri@bank.it"), ("host", "WS-1.corp.local")]
    assert same_entities(one, [("host", "ws-1"), ("account", "BANK\\a.ferri")])
    assert same_entities(one, [*one, ("account", "a.ferri")])  # the same account written twice
    assert not same_entities(one, [("account", "a.ferri@other.it"), one[1]])
    assert not same_entities(one, [one[0], ("host", "ws-1.other.local")])
    assert not same_entities(one, one[:1]) and not same_entities([], [])
    private = [("ip", "10.0.0.1")]
    assert same_entities(private, private) and not same_entities(private, [("ip", "10.0.0.2")])


async def test_one_account_used_on_many_hosts_is_no_hub(client):
    """The same detection on each of them: one story, grouped as when they were one series."""
    w = world()
    for i in range(MAX_FANOUT + 5):
        a = make_alarm(w["tid"], w["bo"], w["k"], "Lateral movement", minutes_ago=5)
        _entity(w["tid"], a, "account", "a.ferri@bancaorizzonte.it")
        _entity(w["tid"], a, "host", f"BO-WS-{i + 200}")
    assert await _candidates(w)


async def test_a_server_attacked_from_many_addresses_is_no_hub(client):
    w = world()
    for i in range(MAX_FANOUT + 5):
        a = make_alarm(w["tid"], w["bo"], w["k"], "Brute force", minutes_ago=5)
        _entity(w["tid"], a, "host", "BO-WS-0114")
        _entity(w["tid"], a, "ip", f"203.0.114.{i + 1}" if i % 2 else f"91.79.246.{i + 1}")
    assert await _candidates(w)


def test_an_ipv6_address_is_its_network():
    one, other = (public_addresses([("ip", f"2a01:4f8:c17:b0f::{x}")]) for x in ("1", "ab12"))
    assert one == other and public_addresses([("ip", "10.0.0.1"), ("ip", "x")]) == set()
