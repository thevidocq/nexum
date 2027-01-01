"""The simulator's KQL emulation (simulator/kql): pure, no database."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from simulator import app as sim_app
from simulator import kql, logs, sentinel, spl, state
from simulator.querytext import split_pipes, strip_line_comments

NOW = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
T0 = datetime(2026, 12, 17, 1, 0, tzinfo=UTC)
UPN = "a.ferri@bancaorizzonte.it"


def _rows() -> list[dict]:
    return [
        {"TimeGenerated": T0, "UserPrincipalName": UPN, "ResultType": "0", "Location": "IT", "IPAddress": "10.0.0.1",
         "AppDisplayName": "Microsoft Teams", "LocationDetails": {"city": "Pescara", "geo": {"lat": 42.4}}},
        {"TimeGenerated": T0 + timedelta(hours=2), "UserPrincipalName": UPN, "ResultType": "50126", "Location": "RU",
         "IPAddress": "1.2.3.4", "AppDisplayName": "Office 365 Exchange Online", "LocationDetails": {}},
        {"TimeGenerated": T0 + timedelta(hours=2, minutes=5), "UserPrincipalName": UPN, "ResultType": "50126",
         "Location": "RU", "IPAddress": "1.2.3.4", "AppDisplayName": "Azure Portal", "LocationDetails": None},
        {"TimeGenerated": T0 - timedelta(days=3), "UserPrincipalName": "B.Rossi@bancaorizzonte.it", "ResultType": "0",
         "Location": "IT", "IPAddress": "10.0.0.2", "AppDisplayName": "Microsoft Teams",
         "LocationDetails": {"city": "Roma"}},
    ]


SCHEMAS = {"SigninLogs": ["TimeGenerated", "UserPrincipalName", "ResultType", "Location", "IPAddress",
                          "AppDisplayName", "LocationDetails"],
           "CommonSecurityLog": ["TimeGenerated", "DeviceVendor", "SourceIP"]}


def run(query: str) -> tuple[list[str], list[dict]]:
    return kql.run(query, {"SigninLogs": _rows(), "CommonSecurityLog": []}, NOW, SCHEMAS)


def rows(query: str) -> list[dict]:
    return run(query)[1]


def fails(query: str, message: str) -> None:
    with pytest.raises(kql.KqlError, match=message):
        run(query)


# --- The demo query --------------------------------------------------------------------------------------

EXPECTED = [{"ResultType": "0", "Location": "IT", "IPAddress": "10.0.0.1", "count_": 1},
            {"ResultType": "50126", "Location": "RU", "IPAddress": "1.2.3.4", "count_": 2}]


def test_the_demo_query_with_datetime_literals():
    q = (f'SigninLogs | where UserPrincipalName == "{UPN}" and TimeGenerated between '
         "(datetime(2026-12-16T23:15:00Z) .. datetime(2026-12-17T23:15:00Z)) "
         "| summarize count() by ResultType, Location, IPAddress")
    assert run(q) == (["ResultType", "Location", "IPAddress", "count_"], EXPECTED)


def test_the_demo_query_with_bare_iso_datetimes():
    q = (f'SigninLogs | where UserPrincipalName == "{UPN}" and TimeGenerated between '
         "(2026-12-16T23:15:00 .. 2026-12-17T23:15:00) | summarize count() by ResultType, Location, IPAddress")
    assert rows(q) == EXPECTED


def test_between_needs_both_ends():
    fails("SigninLogs | where TimeGenerated between (2026-12-16T23:15:00 .. )", "both ends")


# --- Tokenizer -----------------------------------------------------------------------------------------

@pytest.mark.parametrize("literal", ['datetime(2026-12-17T03:00:00Z)', "datetime(2026-12-17 03:00)",
                                     'datetime("2026-12-17T03:00:00Z")', "2026-12-17T03:00:00",
                                     "datetime(2026-12-17T04:00:00+01:00)"])
def test_datetime_literals_naive_is_utc(literal):
    assert len(rows(f"SigninLogs | where TimeGenerated == {literal}")) == 1


def test_date_only_literals():
    assert len(rows("SigninLogs | where TimeGenerated >= datetime(2026-12-17)")) == 3
    assert len(rows("SigninLogs | where TimeGenerated < 2026-12-17")) == 1


@pytest.mark.parametrize(("span", "n"), [("30m", 3), ("30min", 3), ("1h", 3), ("7d", 4), ("10s", 3),
                                         ("100ms", 3), ("3days", 4)])
def test_timespans(span, n):
    assert len(rows(f"SigninLogs | where TimeGenerated > datetime(2026-12-16T23:00:00Z) - {span}")) == n


def test_ago_and_now():
    assert len(rows("SigninLogs | where TimeGenerated > ago(2d)")) == 3
    assert len(rows("SigninLogs | where TimeGenerated <= now() and TimeGenerated > now(-2d)")) == 3


def test_dotted_names_read_dynamic_columns_and_are_null_when_missing():
    out = rows("SigninLogs | project city = LocationDetails.city, lat = LocationDetails.geo.lat, LocationDetails.city")
    assert [r["city"] for r in out] == ["Pescara", None, None, "Roma"]
    assert out[0]["lat"] == 42.4 and out[0]["LocationDetails_city"] == "Pescara"
    assert len(rows('SigninLogs | where LocationDetails.city == "Roma"')) == 1
    assert len(rows('SigninLogs | where LocationDetails["city"] =~ "pescara"')) == 1


def test_comments_and_pipes_inside_strings():
    q = 'SigninLogs // all sign-ins | not an operator\n| where AppDisplayName != "a|b" // keep "quoted"\n| count'
    assert rows(q) == [{"Count": 4}]
    assert strip_line_comments('T | where x == "http://a" // c') == 'T | where x == "http://a" '
    assert strip_line_comments("T // don't\n| take 1") == "T \n| take 1"
    assert split_pipes('a | b "x|y" | \'c|d\'') == ["a", 'b "x|y"', "'c|d'"]
    assert split_pipes("| inputlookup x") == ["", "inputlookup x"]


# --- where operators -----------------------------------------------------------------------------------

@pytest.mark.parametrize(("cond", "n"), [
    ('Location in~ ("it", "ru")', 4), ('Location !in~ ("it")', 2),
    ('Location in ("it")', 0), ('Location in ("IT")', 2), ('Location !in ("IT")', 2),
    ('UserPrincipalName =~ "b.rossi@BANCAORIZZONTE.IT"', 1), ('UserPrincipalName !~ "b.rossi@bancaorizzonte.it"', 3),
    ('AppDisplayName has_any ("teams", "portal")', 3), ('AppDisplayName has_all ("office", "online")', 1),
    ('AppDisplayName has "Exchange"', 1), ('AppDisplayName has "Exch"', 0), ('AppDisplayName contains "Exch"', 1),
    ('AppDisplayName has_cs "teams"', 0), ('AppDisplayName has_cs "Teams"', 2),
    ('AppDisplayName contains_cs "teams"', 0), ('AppDisplayName contains_cs "Teams"', 2),
    ('UserPrincipalName has "ferri"', 3), ('UserPrincipalName !has "ferri"', 1),
    ('AppDisplayName endswith "online"', 1), ('AppDisplayName !endswith "online"', 3),
    ('AppDisplayName startswith "microsoft"', 2), ('AppDisplayName !startswith "microsoft"', 2),
    ('IPAddress matches regex @"^10\\.0\\.0\\.\\d$"', 2),
    ("isnotempty(LocationDetails)", 3), ("isempty(LocationDetails)", 1),
    ("isnull(LocationDetails)", 1), ("isnotnull(LocationDetails)", 3),
    ('not(Location == "IT")', 2), ('not(Location in~ ("ru"))', 2),
    ('tostring(ResultType) == "50126"', 2), ("toint(ResultType) > 100", 2),
    ('Location == "IT" or Location == "RU" and IPAddress == "nope"', 2),
    ('(Location == "IT" or Location == "RU") and IPAddress == "1.2.3.4"', 2),
    ("TimeGenerated !between (datetime(2026-12-17) .. 1d)", 1),
    ("TimeGenerated between (datetime(2026-12-17T01:00:00Z) .. 2h)", 2),
])
def test_where_operators(cond, n):
    assert len(rows(f"SigninLogs | where {cond}")) == n


def test_numbers_against_numeric_strings():
    assert {r["ResultType"] for r in rows("SigninLogs | where ResultType != 0")} == {"50126"}
    assert len(rows("SigninLogs | where ResultType == 0")) == 2
    assert len(rows('SigninLogs | where ResultType == "0"')) == 2
    assert len(rows("SigninLogs | where ResultType in (50126, 50053)")) == 2


# --- Unknown columns -----------------------------------------------------------------------------------

@pytest.mark.parametrize("query", [
    "SigninLogs | where Bogus == 1", "SigninLogs | project Bogus", "SigninLogs | extend x = Bogus",
    "SigninLogs | summarize count() by Bogus", "SigninLogs | summarize dcount(Bogus)", "SigninLogs | sort by Bogus",
    "SigninLogs | project IPAddress | sort by Location desc", "SigninLogs | project-away Bogus",
    "SigninLogs | where Bogus.city == 'x'", "SigninLogs | top 3 by Bogus",
])
def test_unknown_columns_fail(query):
    name = "Location" if "project IPAddress" in query else "Bogus"
    fails(query, f"Failed to resolve scalar expression named '{name}'")


def test_empty_table_still_has_its_columns():
    assert run("CommonSecurityLog | where SourceIP == '1.1.1.1' | project SourceIP") == (["SourceIP"], [])
    fails("CommonSecurityLog | where Foo == 1", "Failed to resolve")


# --- Tabular operators ---------------------------------------------------------------------------------

def test_project_renames_expressions_and_project_away():
    cols, out = run("SigninLogs | take 1 | project IP = IPAddress, tolower(UserPrincipalName), day = bin(TimeGenerated, 1d)")
    assert cols == ["IP", "Column1", "day"]
    assert out == [{"IP": "10.0.0.1", "Column1": UPN, "day": datetime(2026, 12, 17, tzinfo=UTC)}]
    cols, _ = run("SigninLogs | project-away LocationDetails, AppDisplayName")
    assert cols == ["TimeGenerated", "UserPrincipalName", "ResultType", "Location", "IPAddress"]
    cols, out = run("SigninLogs | take 1 | project-rename IP = IPAddress | project IP")
    assert out == [{"IP": "10.0.0.1"}]


def test_extend():
    cols, out = run("SigninLogs | take 1 | extend Failed = ResultType != 0, Age = now() - TimeGenerated")
    assert cols[-2:] == ["Failed", "Age"] and out[0]["Failed"] is False and out[0]["Age"] == NOW - T0


def test_summarize_aggregates_and_names():
    cols, out = run("SigninLogs | summarize n = count(), dcount(IPAddress), make_set(Location), make_list(ResultType), "
                    "first = min(TimeGenerated), max(TimeGenerated), sum(toint(ResultType)), avg(toint(ResultType)), "
                    "countif(Location == 'RU') by UserPrincipalName")
    assert cols == ["UserPrincipalName", "n", "dcount_IPAddress", "set_Location", "list_ResultType", "first",
                    "max_TimeGenerated", "sum_", "avg_", "countif_"]
    ferri = out[0]
    assert ferri["n"] == 3 and ferri["dcount_IPAddress"] == 2 and ferri["set_Location"] == ["IT", "RU"]
    assert ferri["list_ResultType"] == ["0", "50126", "50126"] and ferri["first"] == T0
    assert ferri["max_TimeGenerated"] == T0 + timedelta(hours=2, minutes=5) and ferri["sum_"] == 100252
    assert ferri["avg_"] == pytest.approx(100252 / 3) and ferri["countif_"] == 2


def test_summarize_by_bin_and_without_by():
    cols, out = run("SigninLogs | summarize count() by bin(TimeGenerated, 1h)")
    assert cols == ["TimeGenerated", "count_"]
    assert [(r["TimeGenerated"].day, r["TimeGenerated"].hour, r["count_"]) for r in out] == [(17, 1, 1), (17, 3, 2), (14, 1, 1)]
    assert rows("SigninLogs | where Location == 'XX' | summarize count()") == [{"count_": 0}]


def test_arg_max():
    cols, out = run("SigninLogs | summarize arg_max(TimeGenerated, *) by UserPrincipalName")
    assert cols[:2] == ["UserPrincipalName", "TimeGenerated"] and "IPAddress" in cols
    assert out[0]["AppDisplayName"] == "Azure Portal"
    cols, out = run("SigninLogs | summarize arg_min(TimeGenerated, IPAddress) by Location")
    assert cols == ["Location", "TimeGenerated", "IPAddress"] and out[0]["IPAddress"] == "10.0.0.2"


def test_top_count_distinct_sort_take():
    assert [r["AppDisplayName"] for r in rows("SigninLogs | top 2 by TimeGenerated")] == [
        "Azure Portal", "Office 365 Exchange Online"]
    assert rows("SigninLogs | top 1 by TimeGenerated asc")[0]["UserPrincipalName"].startswith("B.")
    assert rows("SigninLogs | count") == [{"Count": 4}]
    assert run("SigninLogs | distinct Location, IPAddress")[0] == ["Location", "IPAddress"]
    assert len(rows("SigninLogs | distinct Location, IPAddress")) == 3
    out = rows("SigninLogs | sort by Location desc, TimeGenerated asc | project Location, TimeGenerated")
    assert [r["Location"] for r in out] == ["RU", "RU", "IT", "IT"] and out[2]["TimeGenerated"] < out[3]["TimeGenerated"]
    out = rows("SigninLogs | summarize n = count() by Location | order by n asc")
    assert out == [{"Location": "IT", "n": 2}, {"Location": "RU", "n": 2}]
    out = rows("SigninLogs | summarize n = count() by IPAddress | order by n asc, IPAddress desc")
    assert [r["IPAddress"] for r in out] == ["10.0.0.2", "10.0.0.1", "1.2.3.4"]
    assert len(rows("SigninLogs | take 2")) == 2 and len(rows("SigninLogs | limit 3")) == 3


# --- Errors --------------------------------------------------------------------------------------------

@pytest.mark.parametrize(("query", "op"), [
    ("let x = 1; SigninLogs", "let"), ("union SigninLogs, OfficeActivity", "union"),
    ('search "ferri"', "search"), ("SigninLogs | join (OfficeActivity) on $left.a == $right.b", "join"),
    ("SigninLogs | union OfficeActivity", "union"), ("SigninLogs | mv-expand x", "mv-expand"),
])
def test_unsupported_operators(query, op):
    with pytest.raises(kql.KqlError, match=f"operator not supported by the simulator: {op}$"):
        kql.run(query, {"SigninLogs": _rows()}, NOW)


@pytest.mark.parametrize("query", [
    "SigninLogs | where IPAddress matches regex '['", "SigninLogs | where ago(1)", "SigninLogs | take x",
    "SigninLogs | summarize foo()", "SigninLogs | where tostring(", "SigninLogs | extend x = IPAddress + 1",
    "SigninLogs | where toint(IPAddress) / 0 > 1 and nofunc(IPAddress)", "Nope | take 1", ".show tables",
    "SigninLogs | where datetime(not-a-date) > TimeGenerated",
])
def test_every_failure_is_a_kql_error(query):
    with pytest.raises(kql.KqlError):
        run(query)


def test_spl_where_still_uses_the_kql_condition():
    data = {"azure_signin": [{**r, "_raw": "x"} for r in _rows()]}
    _, out = spl.run('search index=azure_signin | where Location="RU" AND ResultType!=0', data, {}, NOW)
    assert len(out) == 2
    _, out = spl.run("search index=azure_signin | where Missing=1", data, {}, NOW)  # a missing field: no rows
    assert out == []
    with pytest.raises(spl.SplError):
        spl.run("search index=azure_signin | where (", data, {}, NOW)


def test_logs_create_every_schema_table():
    assert set(logs.SCHEMAS) == {"SigninLogs", "DeviceProcessEvents", "DeviceFileEvents", "DeviceLogonEvents",
                                 "OfficeActivity", "SecurityAlert", "Usage", "Syslog", "CommonSecurityLog",
                                 "DnsEvents", "AuditLogs"}

    class Empty:
        def incidents(self, *_):
            return []

        def background(self, *_):
            return None
    assert set(logs.tables(Empty(), "x", NOW)) == set(logs.SCHEMAS)  # type: ignore[arg-type]


@pytest.fixture
def sim(tmp_path, monkeypatch):
    monkeypatch.setattr(state, "STATE_FILE", tmp_path / "state.json")
    state.stop()
    state.start("mssp-demo")
    with TestClient(sim_app.app) as client:
        yield client
    state.stop()


PATH = "/sentinel/loganalytics/v1/workspaces/bo-sentinel/query"
AUTH = {"Authorization": "Bearer sim-token"}


def test_query_api_answers_400_for_every_engine_failure(sim, monkeypatch):
    ok = sim.post(PATH, json={"query": "CommonSecurityLog | take 5", "timespan": "P1D"}, headers=AUTH)
    assert ok.status_code == 200 and [c["name"] for c in ok.json()["tables"][0]["columns"]][:2] == [
        "TimeGenerated", "DeviceVendor"]
    ok = sim.post(PATH, json={"query": "SigninLogs | summarize ips = make_set(IPAddress), last = max(TimeGenerated)",
                              "timespan": "P7D"}, headers=AUTH)
    types = {c["name"]: c["type"] for c in ok.json()["tables"][0]["columns"]}
    assert ok.status_code == 200 and types == {"ips": "dynamic", "last": "datetime"}
    bad = sim.post(PATH, json={"query": "SigninLogs | where Bogus == 1"}, headers=AUTH)
    assert bad.status_code == 400 and "Failed to resolve scalar expression named 'Bogus'" in bad.json()["error"]["message"]

    def boom(*_a, **_k):
        raise RuntimeError("unexpected")
    monkeypatch.setattr(sentinel.kql, "run", boom)
    bad = sim.post(PATH, json={"query": "SigninLogs | take 1"}, headers=AUTH)
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "BadArgumentError"
