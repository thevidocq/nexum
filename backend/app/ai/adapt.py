"""What each model accepts, learned from the model itself.

Models differ in the request settings they take: some refuse a temperature, a forced tool, an effort, or name the
reply's limit otherwise, and refuse the whole request (HTTP 400) saying which. Instead of a list of models to keep, the
setting a model names is left out, the request is sent again and the model is remembered while the process runs. A
setting already left out is never tried again, so a request is repeated a bounded number of times."""

import re

from app.ai.providers import ProviderAccess
from app.core.logging import emit

TEMPERATURE = "temperature"  # no sampling setting
FORCED_TOOL = "forced_tool"  # the tool is asked for in words
EFFORT = "effort"  # no reasoning setting
MAX_TOKENS = "max_tokens"  # OpenAI: `max_completion_tokens`
# Not a trait of the model: this conversation changed before the reasoning it carries, which must then be left out.
STALE_THINKING = "stale_thinking"

REFUSED = (
    (STALE_THINKING, re.compile(r"bound to a different conversation|thinking.{0,40}blocks?.{0,80}cannot be modified",
                                re.I | re.S)),
    (MAX_TOKENS, re.compile(r"max_completion_tokens", re.I)),
    (FORCED_TOOL, re.compile(r"tool_choice", re.I)),
    (EFFORT, re.compile(r"output_config|reasoning_effort|\beffort\b", re.I)),
    (TEMPERATURE, re.compile(r"temperature|top_p|sampling", re.I)),
)
# A model that refuses these reasons before answering, and its reasoning counts in the reply's limit (billed as used).
REASONS = frozenset({TEMPERATURE, FORCED_TOOL, MAX_TOKENS})
REASONING_TOKENS = 16_000

_left_out: dict[tuple[str, str, str], set[str]] = {}


def _key(p: ProviderAccess) -> tuple[str, str, str]:
    return p.kind, p.endpoint or "", p.model


def left_out(p: ProviderAccess) -> set[str]:
    return _left_out.get(_key(p), set())


def reply_limit(p: ProviderAccess, max_tokens: int) -> int:
    """The reply's limit, with room for the reasoning of a model that reasons (within a quarter of its window)."""
    if not left_out(p) & REASONS:
        return max_tokens
    return max(max_tokens, min(max_tokens + REASONING_TOKENS, p.context_window // 4))


def refused(p: ProviderAccess, message: str, sent: set[str]) -> str | None:
    """The setting, among those sent, that the model's refusal names: left out from now on."""
    for what, pattern in REFUSED:
        if what in sent and pattern.search(message):
            if what != STALE_THINKING:
                _left_out.setdefault(_key(p), set()).add(what)
                emit("ai.model.adapted", provider=p.name, model=p.model, setting=what)
            return what
    return None


def forget() -> None:
    """Every model is asked again with every setting (tests)."""
    _left_out.clear()
