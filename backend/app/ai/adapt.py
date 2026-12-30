"""What each model accepts, learned from the model itself.

Models differ in the request settings they take: some refuse a temperature, a forced tool, an effort, or name the
reply's limit otherwise, and refuse the whole request (HTTP 400) saying which. Instead of a list of models to keep, the
setting a model names is left out, the request is sent again and the model is remembered while the process runs. A
setting already left out is never tried again, so a request is repeated a bounded number of times.

The reply's limit is the model's setting (`providers.reply_limit`); a model that writes less than it says its maximum
in the same way, and that is used from then on."""

import re

from app.ai.providers import ProviderAccess, automatic_reply_limit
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
# A refusal of the reply's limit that says the most the model writes: "at most 16384 completion tokens",
# "max_tokens: 100000 > 64000, which is the maximum allowed number of output tokens".
ABOUT_THE_LIMIT = re.compile(r"max_(?:completion_|output_)?tokens|(?:completion|output) tokens", re.I)
ITS_MAXIMUM = re.compile(r"(?:at most|> ?|<= ?|less than or equal to|(?:maximum|limit)[^\d]{0,40}?)\s*(\d{3,7})\b", re.I)

_left_out: dict[tuple[str, str, str], set[str]] = {}
_most: dict[tuple[str, str, str], int] = {}  # the longest reply of a model that refused a longer one


def _key(p: ProviderAccess) -> tuple[str, str, str]:
    return p.kind, p.endpoint or "", p.model


def left_out(p: ProviderAccess) -> set[str]:
    return _left_out.get(_key(p), set())


def reply_limit(p: ProviderAccess) -> int:
    """The most tokens a reply of this model takes, its reasoning included: the model's setting (automatic when empty),
    within what the model itself says it can write."""
    limit = p.max_reply_tokens or automatic_reply_limit(p.context_window)
    return min(limit, _most.get(_key(p), limit))


def shorter(p: ProviderAccess, message: str) -> bool:
    """Whether the model refused the reply's limit saying a lower maximum, which is used from now on."""
    if not ABOUT_THE_LIMIT.search(message):
        return False
    limit = reply_limit(p)
    said = [n for n in map(int, ITS_MAXIMUM.findall(message)) if n < limit]
    if not said:
        return False
    _most[_key(p)] = max(said)
    emit("ai.model.adapted", provider=p.name, model=p.model, setting="reply_limit", limit=max(said))
    return True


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
    _most.clear()
