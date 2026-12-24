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
    (kql.tables, "SigninLogs | extend lookup = 1 | where x in (split('a,b', ',')) | join hint.shufflekey=['x'] SigninLogs on x"),
    (spl.indexes, 'index=main | stats earliest(_time) as earliest by user | eval earliest=strftime(earliest, "%F") | tojson'),
    (kql.tables, "SigninLogs | fork (where a == 1 | take 5) (count | extend b = 1) | take 1"),
    (kql.tables, "SigninLogs | where d == dynamic({'a': 1}) | extend ['a b'] = c, e = d['x']"),
    (kql.tables, "SigninLogs | join kind=inner hint.strategy=broadcast (SigninLogs | where (a) == 1) on b"),
    (kql.tables, "union kind=outer SigninLogs, (SigninLogs | take 5), materialize(SigninLogs | take 1)"),
    (kql.tables, "SigninLogs | partition by a (top 3 by TimeGenerated desc | project b)"),
    (spl.indexes, 'index=main | eval starttime=1, a="x|y" | where match(b, "c\\"d") | table starttime'),
    (kql.tables, "(SigninLogs | where a == 1) | union (SigninLogs | take 5) | take 9"),
    (kql.tables, "(union SigninLogs, (SigninLogs | take 5)) | count"),
    (kql.tables, "SigninLogs | extend o = dynamic({'since': datetime(2026-01-01)})"),
    (kql.tables, "SigninLogs | mv-apply d = Details on (filter d.x == 1 | take 1)"),
    (kql.tables, "SigninLogs | where a in (extract('x(.*)', 1, b)) or c in (todatetime('2026-01-01'))"),
    (kql.tables, "SigninLogs | where d has_any (todynamic(e))"),
    (kql.tables, "SigninLogs | where t between (datetime(2026-12-16 10:00) .. 2h) // it's (a note"),
    (kql.tables, "SigninLogs | where u > datetime('2026-12-16')"),
    (kql.tables, "SigninLogs | partition hint.strategy=native by ['a b'] (top 1 by c desc | project c)"),
    (spl.indexes, "index=main\n| foreach\n    a b\n    [ eval t = t + '<<FIELD>>' ]\n| table t"),
    (spl.indexes, "index=main | selfjoin user | table user"),
    (udm.event_types, 'metadata.event_type = "user_login" nocase AND principal.ip = "10.0.0.1"'),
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
    (kql.tables, "SigninLogs | join ((SecurityEvent)) on x"),
    (kql.tables, "_GetWatchlist('vip') | project a"),
    (kql.tables, "SigninLogs | where a in ((F('v')))"),
    (kql.tables, "SigninLogs | extend a = toscalar" + " " * 60 + "(SecurityEvent)"),
    (kql.tables, "SigninLogs | join ((SecurityEvent) | project x) on x"),
    (kql.tables, "SigninLogs | join (materialize(SecurityEvent | take 5)) on x"),
    (kql.tables, "SigninLogs | where x in ((SecurityEvent) | project x)"),
    (kql.tables, "SigninLogs | extend a = toscalar((SecurityEvent))"),
    (kql.tables, "SigninLogs | where x in (union SigninLogs, ((SecurityEvent)))"),
    (kql.tables, "SigninLogs | lookup kind=leftouter SecurityEvent on x"),
    (kql.tables, "SigninLogs | partition by x (SecurityEvent | take 1)"),
    (kql.tables, "SigninLogs // a note\r| union SecurityEvent"),
    (kql.tables, "SigninLogs // a note\u2028| union SecurityEvent"),
    (kql.tables, "SigninLogs |\u200bunion SecurityEvent"),
    (kql.tables, "SigninLogs | extend a = toscalar\u200b(SecurityEvent)"),
    (kql.tables, "SigninLogs | extend a = toscalar kind=nooptimization (SecurityEvent)"),
    (kql.tables, "SigninLogs | extend a = totable(SecurityEvent)"),
    (kql.tables, "(SecurityEvent) | take 1"),
    (kql.tables, "(SigninLogs | take 1) | union SecurityEvent"),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" nocase OR principal.ip = "10.0.0.1"'),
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
    (kql.tables, "SigninLogs | partition hint.strategy=legacy by x { SecurityEvent | where a == 1 }"),
    (kql.tables, "SigninLogs | make-graph a --> b with SecurityEvent on id"),
    (kql.tables, "SigninLogs | union [ 'SecurityEvent' ]"),
    (kql.tables, "SigninLogs | join ([ 'SecurityEvent' ] | project x) on x"),
    (kql.tables, "SigninLogs | extend a = toscalar(['SecurityEvent'])"),
    (kql.tables, "SigninLogs | where x in (arg('').Resources | project id)"),
    (kql.tables, "SigninLogs | where x in ((SecurityEvent))"),
    (kql.tables, "SigninLogs | where x in" + " " * 60 + "(SecurityEvent)"),
    (kql.tables, "SigninLogs | where x == " + "(" * 3000 + "1" + ")" * 3000),
    (kql.tables, "let t = SecurityEvent; t"),
    (kql.tables, "SigninLogs | extend a = ['toscalar'](SecurityEvent)"),
    (kql.tables, "SigninLogs | where a in (['_GetWatchlist']('vip'))"),
    (kql.tables, "SigninLogs | where a == long(\") | union SecurityEvent | where b == long(\")"),
    (kql.tables, "SigninLogs | where t > datetime(2026-01-01//) | union SecurityEvent\n)"),
    (kql.tables, "SigninLogs | search in (SecurityEvent, AuditLogs) 'x'"),
    (kql.tables, "(SigninLogs) SecurityEvent"),
    (spl.indexes, "index=main | foreach\nx [ search index=b ]"),
    (spl.indexes, 'index=main | "tstats" count'),
    (spl.indexes, "index=main |3tstats"),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" AND a.b = \'"\' OR c.d != \'"\''),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" AND // " \n x.y = 1 OR // "\n z.w != 1'),
    (kql.tables, "SigninLogs | where x == ~~~ ' ~~~ | union (externaldata(a:string)['u']) | where b == ~~~ ' ~~~"),
    (udm.event_types, 'metadata.event_type = "USER_LOGIN" AND a.b = `"` OR principal.ip != `"`'),
    (spl.indexes, "index=main | tstats prestats=t append=t count by sourcetype"),
    (spl.indexes, "index=main | union datamodel:X"),
    (spl.indexes, "index=main | dump basename=x"),
    (spl.indexes, "index=main startdaysago=90"),
    (spl.indexes, "index=main starttimeu=0"),
    (spl.indexes, 'index=main \\" OR host=b "x"'),
    (spl.indexes, "index=main | appendpipe [ inputlookup users ]"),
    (spl.indexes, "index=main | append [ tstats count by host ]"),
    (spl.indexes, "index=main [ inputlookup users ]"),
    (spl.indexes, 'index=main earliest="01/01/2020:00:00:00"')])
def test_the_forms_that_hide_what_is_read_are_refused(read, text):
    with pytest.raises(InvalidQuery):
        read(text)


def test_a_let_is_answered_with_what_to_do():
    with pytest.raises(InvalidQuery, match="without let"):
        kql.tables("let u = 'a@b.it'; SigninLogs | where UserPrincipalName == u")
