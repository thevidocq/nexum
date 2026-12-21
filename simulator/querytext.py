"""Query text helpers shared by the KQL and SPL emulations: quote-aware pipe splitting and comment stripping.

A quote is `"` or `'`; inside one a backslash escapes the next character, except in a KQL verbatim string
(`@"..."`), where it is literal. A KQL comment runs from `//` outside a string to the end of the line.
"""

from collections.abc import Iterator

CODE, STRING, COMMENT = "code", "string", "comment"


def _scan(text: str, line_comments: bool) -> Iterator[tuple[int, str]]:
    """Yield (index, CODE | STRING | COMMENT) for every character of the text."""
    quote, verbatim, escaped, comment = "", False, False, False
    for i, ch in enumerate(text):
        if comment:
            comment = ch != "\n"
            yield i, COMMENT if comment else CODE
        elif quote:
            yield i, STRING
            if escaped:
                escaped = False
            elif ch == "\\" and not verbatim:
                escaped = True
            elif ch == quote:
                quote = ""
        elif ch in "\"'":
            quote, verbatim = ch, i > 0 and text[i - 1] == "@"
            yield i, STRING
        elif line_comments and text.startswith("//", i):
            comment = True
            yield i, COMMENT
        else:
            yield i, CODE


def split_pipes(text: str) -> list[str]:
    """Split at the pipes outside strings; every part is stripped, empty parts are kept (a leading `|` gives one)."""
    out, start = [], 0
    for i, state in _scan(text, line_comments=False):
        if state == CODE and text[i] == "|":
            out.append(text[start:i].strip())
            start = i + 1
    out.append(text[start:].strip())
    return out


def strip_line_comments(text: str) -> str:
    """Remove the `// ...` comments (KQL); the line breaks stay."""
    return "".join(text[i] for i, state in _scan(text, line_comments=True) if state != COMMENT)
