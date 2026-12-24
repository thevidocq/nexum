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
_OPTIONS = re.compile(r"(?:\s*\b(?:kind|withsource|isfuzzy|hint\.\w+)\s*=\s*(?:\w+|\[\"\"\]))*\s*")
_OPERAND = re.compile(r"(?:^|[|(])\s*(join|lookup|union)\b")  # where an operator is, never a column of that name
_INVOKED = re.compile(rf"\binvoke\s+({_IDENT})\s*\(")
# Before a parenthesis: its content is a table (toscalar, totable, materialize), or may be one (in).
_BEFORE = re.compile(r"(toscalar|totable|materialize|\bin|\bhas_any|\bhas_all)\s*~?\s*$")
# Graphs name their tables outside any parenthesis, and braces hold the older form of partition's subquery.
_HIDDEN = re.compile(r"\bmake-graph\b|\bgraph\s*\(|\{")
# What a subquery may start with that reads no table of its own: an operator on the rows it is given (fork, partition,
# mv-apply), or a source without a table.
_OPERATORS = {"as", "consume", "count", "distinct", "extend", "filter", "getschema", "limit", "mv-apply", "mv-expand",
              "mvapply", "mvexpand", "order",
              "parse", "parse-kv", "parse-where", "partition", "project", "project-away", "project-keep", "project-rename",
              "project-reorder", "render", "reduce", "sample", "sample-distinct", "scan", "serialize", "sort", "summarize",
              "take", "top", "top-hitters", "top-nested", "where", "print", "range", "datatable", "fork", "make-series"}
# Functions that give a value or a list, not a table, as the only content of `in (…)`.
_SCALAR = {"dynamic", "todynamic", "parse_json", "split", "tolower", "toupper", "tostring", "toscalar", "pack_array",
           "array_concat", "array_slice", "set_union", "set_difference", "set_intersect", "extract_all", "strcat", "trim",
           "coalesce", "iff", "iif", "case", "toint", "tolong", "datetime", "bag_keys", "column_ifexists", "materialize",
           "todatetime", "totimespan", "todouble", "toreal", "tobool", "toguid", "guid", "timespan", "bin", "range", "repeat",
           "extract", "substring", "replace_string", "replace_regex", "strcat_array", "strcat_delim", "trim_start",
           "trim_end", "reverse", "base64_decode_tostring", "url_decode", "hash_sha256", "hash_md5", "format_datetime",
           "array_sort_asc", "array_sort_desc", "extractjson", "extract_json", "parse_path", "parse_url", "zip"}
_NO_OPTIMIZATION = re.compile(r"(?:(?<=toscalar)|(?<=totable))\s*\bkind\s*=\s*\w+\s*(?=\()")
_SEARCH_IN = re.compile(r"\bsearch\b\s*(?:kind\s*=\s*\w+\s*)?in\s*\(")  # the tables a search reads
_DEPTH = 50
_BRACKETS = "Write the table's name without brackets and quotes."
# A function's name in brackets and quotes, ['toscalar'](…): the same call, unseen by every check on names. A column
# written so comes before a parenthesis only as the key of partition and of a hint.
_QUOTED_CALL = re.compile(r"\[\"\"\]\s*\(")
_QUOTED_KEY = re.compile(r"(?:\bpartition\b[^|()]*\bby|\bhint\.\w+\s*=)[\w.\s]*$")
# KQL's lexer (microsoft/Kusto-Query-Language, grammar/KqlTokens.g4) where it is not what one expects: the characters
# that end a comment; those that are white space there and not for Python; and the literals whose content is taken as it
# is up to the first ")", quotes and "//" included.
_LINE_END = re.compile("[\r\n\u2028\u2029]")
_ZERO_WIDTH = "\u180e\u200b\ufeff"
_LITERAL = re.compile(r"(?<![\w$])(?:bool|datetime|decimal|double|guid|int|int32|int64|long|real|time|timespan|typeof|"
                      r"uniqueid|uuid)\s*\(([^)]*)")
_QUOTED = re.compile(r"""\s*(?:"[^"'\\]*"|'[^"'\\]*')\s*""")


def code(text: str) -> str:
    """The query with every string literal replaced by "" and comments removed (KQL's own lexing rules)."""
    return _lex(text)[0]


def _lex(text: str) -> tuple[str, list[int]]:
    """`code(text)`, and where each of its characters is in the text."""
    out: list[str] = []
    places: list[int] = []
    i, n = 0, len(text)
    while i < n:
        if text.startswith("//", i):
            end_of_line = _LINE_END.search(text, i)
            i = end_of_line.start() if end_of_line else n
            continue
        if text.startswith(("```", "~~~"), i):
            end = text.find(text[i:i + 3], i + 3)
            if end < 0:
                raise InvalidQuery("The query has an unterminated string.")
            out.append('""')
            places += [i, i]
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
            places += [i, i]
            i = j + 1
            continue
        literal = _LITERAL.match(text, i)
        if literal and re.search(r"[\"']|//", literal.group(1)) and not _QUOTED.fullmatch(literal.group(1)):
            raise InvalidQuery("datetime(…), long(…), int(…) and the like hold a plain value; to convert a column or an "
                               "expression use todatetime(), tolong(), toint().")
        out.append(" " if text[i] in _ZERO_WIDTH else text[i])
        places.append(i)
        i += 1
    return "".join(out), places


def runnable(text: str) -> str:
    """The query as it can be continued with another operator: without the final `;`, and without a final `render`,
    which only draws and must be the last operator."""
    body, places = _lex(text)
    end = len(body)
    while True:
        end = len(body[:end].rstrip())
        last = body.rfind("|", 0, end)
        if body.endswith(";", 0, end):
            end -= 1
        elif last > 0 and re.match(r"\|\s*render\b", body[last:end]):
            end = last
        else:
            return text if end == len(body.rstrip()) else text[:places[end]].rstrip()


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


def _without_literals(body: str) -> str:
    """The query without the content of `dynamic(…)`: a literal, whose braces are JSON."""
    out, pos = [], 0
    for m in re.finditer(r"\bdynamic\s*\(", body):
        if m.start() >= pos:
            out.append(body[pos:m.end()])
            pos = _closing(body, m.end() - 1)
    return "".join([*out, body[pos:]])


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


def _whole_call(text: str) -> str | None:
    """The function, when the text is one call and nothing else."""
    text = text.strip()
    while text.startswith("(") and _closing(text, 0) == len(text) - 1:
        text = text[1:-1].strip()
    call = _CALL.match(text)
    return call.group(1) if call and _closing(text, call.end() - 1) == len(text) - 1 else None


def _subqueries(body: str) -> set[str]:
    """The tables read inside parentheses: a subquery has a pipe; toscalar and materialize take a table; `in (T)` reads
    the table T or compares with the column T, which only the source could tell."""
    found: set[str] = set()
    for m in re.finditer(r"\(", body):
        inner = body[m.end():_closing(body, m.start())]
        before = _BEFORE.search(body[:m.start()].rstrip()[-40:])
        if len(_split(inner, "|")) > 1 or (before and before.group(1) in ("toscalar", "totable", "materialize")):
            found |= _source(inner)
        elif re.match(r"\s*(?:search|find)\b", inner):
            raise InvalidQuery("Name each table: search and find read every table.")
        elif before and re.fullmatch(rf"[\s(]*(?:{_IDENT}|\[\"\"\])[\s)]*", inner):
            raise InvalidQuery("To compare with the values of a table write in (Table | project Column); with a column, use ==; "
                               "with a column that holds a list, in (todynamic(Column)).")
        elif before and (name := _whole_call(inner)) and name not in _SCALAR:
            found.add(f"{name}()")
    return found


def _reads(body: str) -> set[str]:
    """What the operators and the parentheses of the query read."""
    return _operands(body) | _subqueries(body) | {f"{m.group(1)}()" for m in _INVOKED.finditer(body)}


def tables(text: str) -> list[str]:
    """Tables read by a KQL query; refuses anything but a read of the workspace's own tables, and the forms that hide
    which table is read."""
    body = re.sub(r"\[\s*\"\"\s*\]", '[""]', code(text)).strip()
    if not body:
        raise InvalidQuery("The query is empty.")
    if _FORBIDDEN.search(body):
        raise ForbiddenQuery("Only queries on the workspace's own tables are allowed (no commands, plugins or "
                           "other workspaces).")
    if re.match(r"let\b", body):  # before the check on ';', which every let has
        raise InvalidQuery("Write the query without let: put the values and the subqueries where they are used.")
    if ";" in body.rstrip("; \t\r\n"):
        raise InvalidQuery("One statement only: remove what follows ';' and send it as another query.")
    depth = 0
    for ch in body:
        depth += (ch == "(") - (ch == ")")
        if depth > _DEPTH:
            raise InvalidQuery("Too many parentheses one inside the other.")
    body = _NO_OPTIMIZATION.sub("", body)
    if _SEARCH_IN.search(body):
        raise InvalidQuery("Name each table: search and find read every table.")
    for quoted in _QUOTED_CALL.finditer(body):
        if not _QUOTED_KEY.search(body[:quoted.start()]):
            raise InvalidQuery("Write the function's name without brackets and quotes.")
    if _HIDDEN.search(_without_literals(body)):
        raise InvalidQuery("Graphs and braces are not allowed: write a subquery in parentheses, starting with its table.")
    if body.startswith("("):  # (T | …) | …: the first source in parentheses
        end = _closing(body, 0)
        if body[end + 1:].strip() and not body[end + 1:].lstrip().startswith("|"):
            raise InvalidQuery("Not a KQL query: after the first subquery only operators, each after '|'.")
        found = _source(body[:end + 1]) | _reads(body)
        if found:
            return sorted(found)
        raise InvalidQuery("The query must name the tables it reads.")
    head = re.match(rf"({_IDENT})", body)
    if not head or head.group(1) in ("set", "set", "declare", "print", "range", "datatable", "search", "find"):
        raise InvalidQuery("The query must start with a table.")
    rest = body[head.end():].lstrip()
    first = {head.group(1)} if head.group(1) != "union" else set()
    if first and rest.startswith("("):  # a function that gives a table: _GetWatchlist('vip') | …
        end = _closing(rest, 0)
        first, rest = _source(head.group(1) + rest[:end + 1]), rest[end + 1:].lstrip()
    if head.group(1) != "union" and rest and not rest.startswith("|"):
        # A KQL query is a table and its operators after "|": anything else after the first word (SQL's
        # "SELECT a, b FROM T", a sentence) is not KQL, and saying "table 'select' not in this source" would mislead.
        raise InvalidQuery(f"Not a KQL query: '{head.group(1)} {rest[:30]}…' is not KQL. A KQL query starts with "
                           "a table name and continues with operators after '|'. Write the query in KQL, not SQL.")
    out = sorted(first | _reads(body))
    if not out:
        raise InvalidQuery("The query must name the tables it reads.")
    return out


def relative_time(text: str) -> str | None:
    """The first `ago()` or `now()` of the query, outside strings and comments."""
    found = re.search(r"\b(ago|now)\s*\(", code(text))
    return f"{found.group(1)}()" if found else None
