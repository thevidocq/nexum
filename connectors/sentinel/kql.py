"""The KQL accepted for the investigation's queries: a read of this workspace's own tables, nothing else.

Checks run on the query as KQL reads it: string literals (any form) are blanked and comments removed first, so
text inside a string can neither hide a forbidden call nor cut the query short. The query sent is the original.
"""

import re

from app.connectors.base import ForbiddenQuery, InvalidQuery
from app.connectors.scope import ANY

# Not a plain read of this workspace: control commands, calls out, other workspaces or clusters, plugins.
_FORBIDDEN = re.compile(r"(?im)^\s*\.|\b(externaldata|evaluate|http_request|http_request_post|workspace|"
                        r"app|resource|cluster|database|adx|arg|external_table|materialized_view|table)\s*\(|"
                        r"\bexternaldata\b|\bevaluate\b|\bfacet\b|\bmacro-expand\b")
_IDENT = r"[A-Za-z_]\w*"
_NAME = re.compile(_IDENT)
_CALL = re.compile(rf"({_IDENT})\s*\(")
_OPTIONS = re.compile(r"(?:\s*\b(?:kind|withsource|isfuzzy|hint\.\w+)\s*=\s*\w+)*\s*")
_OPERAND = re.compile(r"\b(join|lookup|union)\b")
_INVOKED = re.compile(rf"\binvoke\s+({_IDENT})\s*\(")
# Before a parenthesis: its content is a table (toscalar, materialize), or may be one (in).
_BEFORE = re.compile(r"(toscalar|materialize|\bin|\bhas_any|\bhas_all)\s*~?\s*$")
# Graphs name their tables outside any parenthesis, and braces hold the older form of partition's subquery.
_HIDDEN = re.compile(r"\bmake-graph\b|\bgraph\s*\(|\{")
# What a subquery may start with that reads no table of its own: an operator on the rows it is given (fork, partition,
# mv-apply), or a source without a table.
_OPERATORS = {"as", "consume", "count", "distinct", "extend", "getschema", "limit", "mv-apply", "mv-expand", "order",
              "parse", "parse-kv", "parse-where", "partition", "project", "project-away", "project-keep", "project-rename",
              "project-reorder", "render", "reduce", "sample", "sample-distinct", "scan", "serialize", "sort", "summarize",
              "take", "top", "top-hitters", "top-nested", "where", "print", "range", "datatable", "fork", "make-series"}
_BRACKETS = "Write the table's name without brackets and quotes."


def code(text: str) -> str:
    """The query with every string literal replaced by "" and comments removed (KQL's own lexing rules)."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("//", i):
            nl = text.find("\n", i)
            i = n if nl < 0 else nl
            continue
        if text.startswith(("```", "~~~"), i):
            end = text.find(text[i:i + 3], i + 3)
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


def _closing(body: str, start: int) -> int:
    """Where the parenthesis opened at `start` closes."""
    depth = 0
    for k in range(start, len(body)):
        depth += (body[k] == "(") - (body[k] == ")")
        if depth == 0:
            return k
    raise InvalidQuery("The query has an unclosed parenthesis.")


def _split(text: str, separator: str) -> list[str]:
    """The parts of a text between separators outside its parentheses and brackets."""
    parts, depth, start = [], 0, 0
    for k, ch in enumerate(text):
        depth += (ch in "([") - (ch in ")]")
        if ch == separator and depth == 0:
            parts.append(text[start:k])
            start = k + 1
    return [*parts, text[start:]]


def _source(text: str) -> set[str]:
    """What a tabular expression starts from: a table; a function, as `name()` (what it reads is not in the query, so it
    is never one of the allowed tables); ANY when that is not known."""
    head = _split(text, "|")[0].strip()
    if head.startswith("(") and _closing(head, 0) == len(head) - 1:
        return _source(head[1:-1])
    if head.startswith("["):
        raise InvalidQuery(_BRACKETS)
    first = re.match(r"[A-Za-z_][\w-]*", head)
    if first and first.group(0) in ("search", "find"):
        raise InvalidQuery("Name each table: search and find read every table.")
    if first and first.group(0) in ("union", *_OPERATORS):
        return set()  # union: read by _operands
    if _NAME.fullmatch(head):
        return {head}
    call = _CALL.match(head)
    if call and _closing(head, call.end() - 1) == len(head) - 1:
        return _source(head[call.end():-1]) if call.group(1) == "materialize" else {f"{call.group(1)}()"}
    return {ANY}


def _operands(body: str) -> set[str]:
    """The tables join, lookup and union name."""
    found: set[str] = set()
    for m in _OPERAND.finditer(body):
        rest = body[_OPTIONS.match(body, m.end()).end():]  # type: ignore[union-attr]
        if m.group(1) != "union":
            if rest.startswith("("):
                found |= _source(rest[:_closing(rest, 0) + 1])
            elif rest.startswith("["):
                raise InvalidQuery(_BRACKETS)
            else:
                name = _NAME.match(rest)
                found |= {name.group(0)} if name and not rest[name.end():].lstrip().startswith("(") else {ANY}
            continue
        depth, end = 0, len(rest)
        for k, ch in enumerate(rest):
            depth += (ch == "(") - (ch == ")")
            if depth < 0 or (depth == 0 and ch == "|"):
                end = k
                break
        for part in _split(rest[:end], ","):
            part = part[_OPTIONS.match(part).end():].strip()  # type: ignore[union-attr]
            if "*" in _split(part, "(")[0]:
                raise InvalidQuery("Name each table: wildcards in union are not allowed.")
            if part:
                found |= _source(part)
    return found


def _subqueries(body: str) -> set[str]:
    """The tables read inside parentheses: a subquery has a pipe; toscalar and materialize take a table; `in (T)` reads
    the table T or compares with the column T, which only the source could tell."""
    found: set[str] = set()
    for m in re.finditer(r"\(", body):
        inner = body[m.end():_closing(body, m.start())]
        before = _BEFORE.search(body[max(0, m.start() - 40):m.start()])
        if len(_split(inner, "|")) > 1 or (before and before.group(1) in ("toscalar", "materialize")):
            found |= _source(inner)
        elif re.match(r"\s*(?:search|find)\b", inner):
            raise InvalidQuery("Name each table: search and find read every table.")
        elif before and re.fullmatch(rf"[\s(]*(?:{_IDENT}|\[\"\"\])[\s)]*", inner):
            raise InvalidQuery("To compare with the values of a table write in (Table | project Column); with a column, use ==.")
    return found


def tables(text: str) -> list[str]:
    """Tables read by a KQL query; refuses anything but a read of the workspace's own tables, and the forms that hide
    which table is read."""
    body = re.sub(r"\[\s*\"\"\s*\]", '[""]', code(text)).strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _FORBIDDEN.search(body):
        raise ForbiddenQuery("Only queries on the workspace's own tables are allowed (no commands, plugins or "
                           "other workspaces).")
    if ";" in body.rstrip("; \t\r\n"):
        raise InvalidQuery("One statement only: remove what follows ';' and send it as another query.")
    if _HIDDEN.search(re.sub(r"\bdynamic\s*\(\s*\{[^()]*\}\s*\)", "dynamic()", body)):
        raise InvalidQuery("Graphs and braces are not allowed: write a subquery in parentheses, starting with its table.")
    head = re.match(rf"({_IDENT})", body)
    if not head or head.group(1) in ("let", "set", "declare", "print", "range", "datatable", "search", "find"):
        raise InvalidQuery("The query must start with a table.")
    rest = body[head.end():].lstrip()
    if head.group(1) != "union" and rest and not rest.startswith("|"):
        # A KQL query is a table and its operators after "|": anything else after the first word (SQL's
        # "SELECT a, b FROM T", a sentence) is not KQL, and saying "table 'select' not in this source" would mislead.
        raise InvalidQuery(f"Not a KQL query: '{head.group(1)} {rest[:30]}…' is not KQL. A KQL query starts with "
                           "a table name and continues with operators after '|'. Write the query in KQL, not SQL.")
    found = {head.group(1)} if head.group(1) != "union" else set()
    found |= _operands(body) | _subqueries(body) | {f"{m.group(1)}()" for m in _INVOKED.finditer(body)}
    out = sorted(found)
    if not out:
        raise InvalidQuery("The query must name the tables it reads.")
    return out


def relative_time(text: str) -> str | None:
    """The first `ago()` or `now()` of the query, outside strings and comments."""
    found = re.search(r"\b(ago|now)\s*\(", code(text))
    return f"{found.group(1)}()" if found else None
