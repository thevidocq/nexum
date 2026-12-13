"""SPL accepted for the investigation's queries: a read of named indexes, nothing that writes or calls out."""

import re

from app.connectors.base import InvalidQuery

# Commands that write (indexes, lookups, KV store), send data out, run code or read other systems' configuration.
FORBIDDEN = ("delete", "collect", "mcollect", "meventcollect", "tscollect", "outputlookup", "outputcsv", "outputtext",
             "sendemail", "sendalert", "script", "run", "runshellscript", "rest", "map", "dbxquery", "dbxoutput",
             "sendresults", "summaryindex", "sistats", "sichart", "sitimechart", "sitop", "sirare", "savedsearch",
             "loadjob", "inputlookup", "inputcsv", "lookup", "makeresults", "gentimes", "crawl", "localop", "multisearch")
_COMMAND = re.compile(r"\|\s*([A-Za-z_][\w-]*)")
_INDEX = re.compile(r"""\bindex\s*=\s*(?:"([^"]+)"|'([^']+)'|([^\s|()]+))""", re.I)
_INDEX_IN = re.compile(r"\bindex\s+IN\s*\(([^)]*)\)", re.I)
_NOT_SPL = re.compile(r"^\s*(select|with|insert|update|delete)\b", re.I)


def search_text(text: str) -> str:
    """The query as the search API expects it: a plain search starts with the `search` command."""
    body = text.strip()
    return body if body.startswith("|") or re.match(r"search\b", body, re.I) else f"search {body}"


def indexes(text: str) -> list[str]:
    """Indexes read by an SPL query; refuses anything but a read of named indexes."""
    body = text.strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _NOT_SPL.match(body):
        raise InvalidQuery(f"Not an SPL query: '{body[:40]}…' is not SPL. An SPL query reads named indexes "
                           "(index=…) and continues with commands after '|'. Write the query in SPL, not SQL.")
    if body.startswith("|"):
        raise InvalidQuery("The query must start with a search of named indexes (index=…), not with a command.")
    for name in _COMMAND.findall(body):
        if name.lower() in FORBIDDEN:
            raise InvalidQuery(f"The command '{name}' is not allowed: only reads of the organization's indexes.")
    if "`" in body:
        raise InvalidQuery("Macros are not allowed: a macro can expand to any search. Write the search out.")
    if re.search(r"\[\s*search\b|\[\s*\|", body, re.I):
        raise InvalidQuery("Subsearches are not allowed: one search of named indexes.")
    names = [next(g for g in m.groups() if g) for m in _INDEX.finditer(body)]
    for m in _INDEX_IN.finditer(body):
        names += [x.strip().strip("\"'") for x in m.group(1).split(",") if x.strip()]
    if not names:
        raise InvalidQuery("The query must name its indexes (index=…).")
    if any("*" in n for n in names):
        raise InvalidQuery("Name each index: wildcards in index names are not allowed.")
    return sorted(set(names))
