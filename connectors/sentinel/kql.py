"""The KQL accepted for the investigation's queries: a read of this workspace's own tables, nothing else.

Checks run on the query as KQL reads it: string literals (any form) are blanked and comments removed first, so
text inside a string can neither hide a forbidden call nor cut the query short. The query sent is the original.
"""

import re

from app.connectors.base import ForbiddenQuery, InvalidQuery

# Not a plain read of this workspace: control commands, calls out, other workspaces or clusters, plugins.
_FORBIDDEN = re.compile(r"(?im)^\s*\.|\b(externaldata|evaluate|http_request|http_request_post|workspace|"
                        r"app|resource|cluster|database|adx|external_table|materialized_view|table)\s*\(|"
                        r"\bexternaldata\b|\bevaluate\b|\bfacet\b|\bmacro-expand\b")
_IDENT = r"[A-Za-z_]\w*"
_OPTION = r"(?:kind|withsource|isfuzzy|hint\.\w+)\s*=\s*\w+"
_JOINED = re.compile(rf"\b(?:join|lookup)\b(?:\s+{_OPTION})*\s*\(?\s*({_IDENT})")
_SUBQUERY = re.compile(rf"\(\s*({_IDENT})\s*\|")
_WHOLE = re.compile(rf"\b(?:toscalar|materialize)\s*\(\s*({_IDENT})\s*\)")
_INVOKED = re.compile(rf"\binvoke\s+({_IDENT})\s*\(")
_CALLED = re.compile(rf"\(\s*({_IDENT})\s*\(")
# `in (T)` reads the table T, or compares with the column T: only the source could tell.
_IN_NAME = re.compile(rf"\b(?:in|has_any|has_all)\s*~?\s*\(\s*(?:{_IDENT}|\[\"\"\])\s*\)")
# A table by its quoted name, ['T'], where a table is read (code() leaves [""]).
_QUOTED = re.compile(rf"\(\s*\[\"\"\]\s*\||\b(?:union|join|lookup)\b(?:\s+{_OPTION})*\s*\(?\s*\[\"\"\]")
_SEARCH_ALL = re.compile(r"\(\s*(?:search|find)\b")
_NOT_TABLES = {"union", "join", "lookup", "kind", "withsource", "isfuzzy"}


def code(text: str) -> str:
    """The query with every string literal replaced by "" and comments removed (KQL's own lexing rules)."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("//", i):
            nl = text.find("\n", i)
            i = n if nl < 0 else nl
            continue
        if text.startswith("```", i):
            end = text.find("```", i + 3)
            if end < 0:
                raise InvalidQuery("The query has an unterminated string.")
            out.append('""')
            i = end + 3
            continue
        prefix = re.match(r"[hH]?@?(?=[\"'])", text[i:])
        if prefix and (text[i] in "\"'" or prefix.group(0)):
            j = i + len(prefix.group(0))
            quote, verbatim = text[j], "@" in prefix.group(0)
            j += 1
            while True:
                if j >= n:
                    raise InvalidQuery("The query has an unterminated string.")
                ch = text[j]
                if not verbatim and ch == "\\":
                    j += 2
                    continue
                if ch == quote:
                    if verbatim and j + 1 < n and text[j + 1] == quote:
                        j += 2
                        continue
                    break
                j += 1
            out.append('""')
            i = j + 1
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _union_tables(body: str) -> list[str]:
    tables: list[str] = []
    for m in re.finditer(r"\bunion\b", body):
        segment, depth, end = body[m.end():], 0, None
        for k, ch in enumerate(segment):
            depth += ch == "("
            depth -= ch == ")"
            if depth < 0 or (depth == 0 and ch == "|"):
                end = k
                break
        segment = segment[:end]
        top = re.sub(r"\([^()]*\)", "", segment)  # parenthesized operands are read by the subquery rule
        top = re.sub(_OPTION, "", top)
        if '[""]' in top or re.search(r"(?<!\w)\(\s*\[\"\"\]\s*\)", segment):
            raise InvalidQuery("Write the table's name without brackets and quotes.")
        if "*" in top:
            raise InvalidQuery("Name each table: wildcards in union are not allowed.")
        tables += re.findall(rf"\b({_IDENT})\b", top)
        tables += re.findall(rf"\(\s*({_IDENT})\s*\)", segment)
    return tables


def _functions(body: str) -> list[str]:
    """The functions a subquery starts from ("(_GetWatchlist('vip') | ...)") or `invoke` runs, as `name()`: what they
    read is not in the query, so they are never one of the allowed tables."""
    found = [f"{m.group(1)}()" for m in _INVOKED.finditer(body)]
    for m in _CALLED.finditer(body):
        depth, k = 1, m.end()
        while k < len(body) and depth:
            depth += (body[k] == "(") - (body[k] == ")")
            k += 1
        if re.match(r"\s*\|", body[k:]):
            found.append(f"{m.group(1)}()")
    return found


def tables(text: str) -> list[str]:
    """Tables read by a KQL query; refuses anything but a read of the workspace's own tables, and the forms that hide
    which table is read."""
    body = code(text).strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _FORBIDDEN.search(body):
        raise ForbiddenQuery("Only queries on the workspace's own tables are allowed (no commands, plugins or "
                           "other workspaces).")
    if ";" in body.rstrip("; \t\r\n"):
        raise InvalidQuery("One statement only: remove what follows ';' and send it as another query.")
    if _SEARCH_ALL.search(body):
        raise InvalidQuery("Name each table: search and find read every table.")
    if _QUOTED.search(body):
        raise InvalidQuery("Write the table's name without brackets and quotes.")
    if _IN_NAME.search(body):
        raise InvalidQuery("To compare with the values of a table write in (Table | project Column); with a column, use ==.")
    head = re.match(rf"({_IDENT})", body)
    if not head or head.group(1) in ("let", "set", "declare", "print", "range", "datatable", "search", "find"):
        raise InvalidQuery("The query must start with a table.")
    rest = body[head.end():].lstrip()
    if head.group(1) != "union" and rest and not rest.startswith("|"):
        # A KQL query is a table and its operators after "|": anything else after the first word (SQL's
        # "SELECT a, b FROM T", a sentence) is not KQL, and saying "table 'select' not in this source" would mislead.
        raise InvalidQuery(f"Not a KQL query: '{head.group(1)} {rest[:30]}…' is not KQL. A KQL query starts with "
                           "a table name and continues with operators after '|'. Write the query in KQL, not SQL.")
    found = [head.group(1)] if head.group(1) != "union" else []
    found += [m.group(1) for m in _JOINED.finditer(body)]
    found += [m.group(1) for m in _SUBQUERY.finditer(body)]
    found += [m.group(1) for m in _WHOLE.finditer(body)]
    found += _union_tables(body)
    found += _functions(body)
    out = sorted({t for t in found if t not in _NOT_TABLES})
    if not out:
        raise InvalidQuery("The query must name the tables it reads.")
    return out


def relative_time(text: str) -> str | None:
    """The first `ago()` or `now()` of the query, outside strings and comments."""
    found = re.search(r"\b(ago|now)\s*\(", code(text))
    return f"{found.group(1)}()" if found else None
