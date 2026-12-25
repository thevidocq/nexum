"""The questions of an investigation (the classification's and the analysts' requests) and the model's answers to them."""

from difflib import SequenceMatcher
from typing import Any

ANSWERED = ("confirmed", "ruled_out", "inconclusive")
CLOSE = 0.85  # a question written again with a word changed is still that question


def _plain(text: Any) -> str:
    return " ".join(str(text or "").casefold().split())


def matched(asked: list[str], given: Any) -> list[dict[str, Any] | None]:
    """The answer to each question, in the questions' order: by the same text, then by a close one, then, when as many
    answers as questions are left, by position. An answer serves one question."""
    answers = [a for a in given if isinstance(a, dict)][:40] if isinstance(given, list) else []
    texts, left = [_plain(a.get("question")) for a in answers], dict(enumerate(answers))
    out: list[dict[str, Any] | None] = [None] * len(asked)
    for i, question in enumerate(asked):
        n = next((n for n in left if texts[n] == _plain(question)), None)
        if n is not None:
            out[i] = left.pop(n)
    for i, question in enumerate(asked):
        if out[i] is None and left:
            ratio, n = max((SequenceMatcher(None, texts[n], _plain(question), autojunk=False).ratio(), -n) for n in left)
            if ratio >= CLOSE:
                out[i] = left.pop(-n)
    open_ = [i for i, a in enumerate(out) if a is None]
    if len(open_) == len(left):
        for i, n in zip(open_, sorted(left), strict=True):
            out[i] = left[n]
    return out


def is_answered(answer: dict[str, Any] | None) -> bool:
    return answer is not None and answer.get("status") in ANSWERED


def kept(asked: list[str], before: Any, given: Any) -> list[dict[str, Any]]:
    """The answers of a verdict given again: the new ones, and those of the earlier verdict to the questions that the
    model did not answer this time (it often gives back only what it changed)."""
    was, now = matched(asked, before), matched(asked, given)
    pairs = [(q, new if is_answered(new) else old) for q, old, new in zip(asked, was, now, strict=True)]
    return [{**a, "question": q} for q, a in pairs if is_answered(a)]


def unanswered(asked: list[str], given: Any) -> list[str]:
    return [q for q, a in zip(asked, matched(asked, given), strict=True) if not is_answered(a)]
