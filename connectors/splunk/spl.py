"""SPL accepted for the investigation's queries: a read of named indexes, nothing that writes or calls out."""

import re

from app.connectors.base import ForbiddenQuery, InvalidQuery
from app.connectors.scope import ANY, bound, word

# Commands that write (indexes, lookups, KV store), send data out, run code or read other systems' configuration.
FORBIDDEN = ("delete", "collect", "mcollect", "meventcollect", "tscollect", "outputlookup", "outputcsv", "outputtext",
             "sendemail", "sendalert", "script", "run", "runshellscript", "rest", "map", "dbxquery", "dbxoutput",
             "sendresults", "summaryindex", "sistats", "sichart", "sitimechart", "sitop", "sirare", "savedsearch",
             "loadjob", "inputlookup", "inputcsv", "lookup", "makeresults", "gentimes", "crawl", "localop", "multisearch")
# The commands that work on the events already found. Any other can read data the search does not name (tstats, union,
# datamodel) or is unknown: refused.
ALLOWED = frozenset("""abstract accum addcoltotals addinfo addtotals anomalies anomalousvalue anomalydetection
    appendpipe arules associate autoregress bin bucket chart cluster cofilter concurrency contingency convert
    correlate dedup delta erex eval eventstats extract fieldformat fields fieldsummary filldown fillnull foreach
    format fromjson gauge geostats head highlight iplocation kmeans kv makecontinuous makemv multikv mvcombine
    mvexpand nomv outlier predict rangemap rare regex reltime rename replace reverse rex search selfjoin sort
    spath stats strcat streamstats table tags tail timechart timewrap tojson top transaction transpose trendline
    typer uniq untable where x11 xmlkv xpath xyseries""".split())
_COMMAND = re.compile(r"[|\[]\s*([A-Za-z_][\w-]*)")
_INDEX = re.compile(r"""\bindex\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s|()]+))""", re.I)
_INDEX_IN = re.compile(r"\bindex\s+IN\s*\(([^)]*)\)", re.I)
_STRING = re.compile(r'"(?:[^"\\]|\\.)*"')
_SPLIT = re.compile(r'(?:[^\s()"]|"(?:[^"\\]|\\.)*")+|[()]')
_PERIOD = re.compile(r"\b(?:_index_)?(?:earliest|latest)(?:_time)?\s*=", re.I)
# The older time modifiers of a search, still read by Splunk; after the first command they are ordinary field names.
_OLD_PERIOD = re.compile(r"\b(?:(?:start|end)?(?:days|hours|minutes|months)ago|(?:start|end)timeu?|"
                         r"searchtimespan(?:days|hours|minutes|months))\s*=", re.I)
_OWN_STEPS = ("appendpipe", "foreach")  # commands whose brackets hold steps on the results, not another search
_NOT_SPL = re.compile(r"^\s*(select|with|insert|update|delete)\b", re.I)


def search_text(text: str) -> str:
    """The query as the search API expects it: a plain search starts with the `search` command."""
    body = text.strip()
    return body if body.startswith("|") or re.match(r"search\b", body, re.I) else f"search {body}"


def _index_term(term: str) -> set[str]:
    found = _INDEX.fullmatch(term)
    return {next(g for g in found.groups() if g)} if found else set()


def _is_bound(body: str) -> bool:
    """Every event of the search is in an index it names: not so for `index=a OR host=b`, nor for `NOT index=a`."""
    end = _STRING.sub(lambda m: "x" * len(m.group(0)), body).find("|")
    first = re.sub(r"^\s*search\b", "", body if end < 0 else body[:end], flags=re.I)
    first = _INDEX_IN.sub('index="in"', first)
    first = re.sub(r"\b(index)\s*=\s*", r"\1=", first, flags=re.I)
    return bound([word(t) for t in _SPLIT.findall(first)], _index_term, or_first=True) is not None


def indexes(text: str) -> list[str]:
    """Indexes read by an SPL query, and ANY when it can read others; refuses anything but a read of named indexes."""
    body = text.strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _NOT_SPL.match(body):
        raise InvalidQuery(f"Not an SPL query: '{body[:40]}…' is not SPL. An SPL query reads named indexes "
                           "(index=…) and continues with commands after '|'. Write the query in SPL, not SQL.")
    if body.startswith("|"):
        raise InvalidQuery("The query must start with a search of named indexes (index=…), not with a command.")
    plain = _STRING.sub('""', body)
    if '"' in plain.replace('""', "") or "\\\"" in plain:
        raise InvalidQuery("The query has an unterminated string, or a quote outside a string.")
    for name in _COMMAND.findall(plain):
        if name.lower() in FORBIDDEN:
            raise ForbiddenQuery(f"The command '{name}' is not allowed: only reads of the organization's indexes.")
    if "`" in body:
        raise InvalidQuery("Macros are not allowed: a macro can expand to any search. Write the search out.")
    if re.search(r"\[\s*search\b|\[\s*\|", body, re.I):
        raise InvalidQuery("Subsearches are not allowed: one search of named indexes.")
    for part in plain.split("|"):
        if "[" in part and (part.split("[")[0].lower().split() or [""])[0] not in _OWN_STEPS:
            raise InvalidQuery("Subsearches are not allowed: one search of named indexes.")
    steps = [plain[m.end():] for m in re.finditer(r"[|\[]", plain)]
    for step in steps:
        command = re.match(r"\s*([A-Za-z_][\w-]*)", step)
        if command is None or command.group(1).lower() not in ALLOWED:
            raise InvalidQuery(f"The command '{(command.group(1) if command else step.strip()[:20])}' is not available: use the "
                               "ones that work on the events found (stats, eval, where, table, rex, timechart, …).")
    # In the search only: after the first command, `earliest` and the like are names a field may have.
    searches = " ".join(p for i, p in enumerate(plain.split("|")) if i == 0 or re.match(r"\s*search\b", p, re.I))
    if (_PERIOD.search(searches) or _OLD_PERIOD.search(searches)) and not relative_time(body):
        raise InvalidQuery("The period goes in `start` and `end`, not in the search: remove earliest and latest.")
    names = [next(g for g in m.groups() if g) for m in _INDEX.finditer(body)]
    for m in _INDEX_IN.finditer(body):
        names += [x.strip().strip("\"'") for x in m.group(1).split(",") if x.strip()]
    if not names:
        raise InvalidQuery("The query must name its indexes (index=…).")
    if any("*" in n for n in names):
        raise InvalidQuery("Name each index: wildcards in index names are not allowed.")
    return sorted(set(names)) if _is_bound(body) else [*sorted(set(names)), ANY]


def relative_time(text: str) -> str | None:
    """The first time of the search that counts from now: a relative modifier (`earliest=-4h`, `latest=now`) or a
    function (`now()`, `relative_time()`). Absolute times (epoch, "12/16/2026:15:00:00") are not."""
    found = re.search(r"""\b((?:_index_)?(?:earliest|latest)\s*=\s*["']?(?:[-+@][^\s"'|)]*|now\b(?:\(\))?))""", text, re.I)
    if found:
        return found.group(1).replace('"', "").replace("'", "")
    found = re.search(r"\b(now|time|relative_time)\s*\(", re.sub(r'"(?:[^"\\]|\\.)*"', '""', text), re.I)
    return f"{found.group(1)}()" if found else None
