"""What a query reads is known before it runs: the forms that hide a table are refused, or never count as allowed."""

from datetime import UTC, datetime, timedelta

import pytest
from connectors.secops import udm
from connectors.sentinel import kql
from connectors.splunk import spl

from app.connectors.base import InvalidQuery
from app.investigation.source_query import check_limits

END = datetime(2026, 12, 24, tzinfo=UTC)
LIMITS = {"allowed_tables": ["SigninLogs", "USER_LOGIN", "main"], "max_window_hours": 24, "max_queries": 10}


def _held(tables: list[str], **limits) -> str | None:
    return check_limits(tables, END - timedelta(hours=1), END, 0, {**LIMITS, **limits})


@pytest.mark.parametrize("read,text", [
    (kql.tables, "SigninLogs | where a has 'x;y' and b in ('z') and c in~ (d, e) | take 5;"),
    (kql.tables, "SigninLogs | where a in (dynamic(['x'])) | summarize n=count() by bin(TimeGenerated, 1h)"),
    (kql.tables, "SigninLogs | extend d=parse_json(Details)[0]['x'] | where (tolower(a) == 'x')"),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" AND (principal.ip = "10.0.0.1" OR principal.hostname = /b(c|d) or/)'),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" and net.ip_in_range_cidr(principal.ip, "10.0.0.0/8")'),
    (spl.indexes, 'search index = "main" (user=a OR user="b c") NOT host=x | stats count, earliest(_time) by user'),
    (spl.indexes, "index=main a=1 OR a=2"),  # in SPL, OR binds tighter than AND
    (spl.indexes, 'index=main | rex field=_raw "(?<x>[a-z|]+)" | foreach a* [ eval x=1 ]')])
def test_a_plain_read_of_an_allowed_table_runs(read, text):
    assert _held(read(text)) is None


@pytest.mark.parametrize("read,text", [
    (kql.tables, "SigninLogs | extend a=toscalar(SecurityEvent)"),
    (kql.tables, "SigninLogs | where a in (_GetWatchlist('vip') | project b)"),
    (kql.tables, "SigninLogs | invoke Enrich()"),
    (udm.event_types, 'principal.ip = "10.0.0.1"'),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" OR principal.ip = "10.0.0.1"'),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" AND principal.ip = "a" OR principal.ip = "b"'),
    (udm.event_types, 'NOT metadata.event_type = "USER_LOGIN" AND principal.ip = "10.0.0.1"'),
    (spl.indexes, "index=main OR sourcetype=x"),
    (spl.indexes, "NOT index=main user=x")])
def test_a_read_beyond_the_allowed_tables_waits_for_an_analyst(read, text):
    tables = read(text)
    assert _held(tables) == "table_not_allowed"
    assert _held(tables, allowed_tables=[]) is None  # no list: any table


@pytest.mark.parametrize("read,text", [
    (kql.tables, "SigninLogs | take 1; SecurityEvent | take 5"),
    (kql.tables, "SigninLogs | where a in (IdentityInfo)"),
    (kql.tables, "SigninLogs | join (['SecurityEvent'] | take 5) on a"),
    (kql.tables, "union SigninLogs, ['SecurityEvent']"),
    (kql.tables, "SigninLogs | union (table('SecurityEvent'))"),
    (kql.tables, "SigninLogs | where a in ((search 'x' | project b))"),
    (spl.indexes, "index=main | append [ tstats count by host ]"),
    (spl.indexes, "index=main [ inputlookup users ]"),
    (spl.indexes, 'index=main earliest="01/01/2020:00:00:00"')])
def test_the_forms_that_hide_what_is_read_are_refused(read, text):
    with pytest.raises(InvalidQuery):
        read(text)
