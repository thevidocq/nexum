"""What each model accepts, learned from the model itself.

Models differ in the request settings they take: some refuse a temperature, a forced tool, an effort, or name the
reply's limit otherwise, and refuse the whole request (HTTP 400) saying which. Instead of a list of models to keep, the
setting a model names is left out, the request is sent again and the model is remembered while the process runs. A
setting already left out is never tried again, so a request is repeated a bounded number of times.

The level of reasoning is the administrator's choice, and a model that gets none may reason at its highest: a level that
a model does not take becomes the nearest one it says it takes, or the lowest, and is left out only when that is refused
too. A refusal that names other settings beside it ("temperature is controlled by reasoning_effort") is not about it.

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
    (TEMPERATURE, re.compile(r"temperature|top_p|sampling", re.I)),
    (EFFORT, re.compile(r"output_config|reasoning_effort|\beffort\b", re.I)),  # last: named by refusals of the others
)
LEVELS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
LEVEL = re.compile(rf"\b({'|'.join(LEVELS)})\b", re.I)
# A refusal of the reply's limit that says the most the model writes: "at most 16384 completion tokens",
# "max_tokens: 100000 > 64000, which is the maximum allowed number of output tokens".
ABOUT_THE_LIMIT = re.compile(r"max_(?:completion_|output_)?tokens|(?:completion|output) tokens", re.I)
ITS_MAXIMUM = re.compile(r"(?:at most|> ?|<= ?|less than or equal to|(?:maximum|limit)[^\d]{0,40}?)\s*(\d{3,7})\b", re.I)

_left_out: dict[tuple[str, str, str], set[str]] = {}
_efforts: dict[tuple[str, str, str, str], list[str]] = {}  # the levels tried in place of the one chosen, refused but the last
_most: dict[tuple[str, str, str], int] = {}  # the longest reply of a model that refused a longer one


def _key(p: ProviderAccess) -> tuple[str, str, str]:
    return p.kind, p.endpoint or "", p.model


def left_out(p: ProviderAccess) -> set[str]:
    return _left_out.get(_key(p), set())


def _chosen(p: ProviderAccess) -> str:
    """Off is "none", also read by Ollama, llama.cpp and vLLM; Anthropic has none, its lowest is low."""
    return p.reasoning if p.reasoning != "off" else "low" if p.kind == "anthropic" else "none"


def effort(p: ProviderAccess) -> str | None:
    """The level of reasoning to ask for; none: the provider's setting is its default, or the model takes no level."""
    if p.reasoning == "default":
        return None
    chosen = _chosen(p)
    tried = _efforts.get((*_key(p), chosen))
    return chosen if tried is None else tried[-1] if tried else None


def _another_effort(p: ProviderAccess, message: str) -> None:
    """After a refusal of the level: the nearest, below first, of those the model says it takes; else the lowest one most
    models take; else none."""
    now, chosen = effort(p), _chosen(p)
    key = (*_key(p), chosen)
    refused_so_far = {chosen, *_efforts.get(key, [])}
    at = LEVELS.index(chosen)
    said = {x.lower() for x in LEVEL.findall(message)} - refused_so_far
    named = sorted(said, key=lambda x: (LEVELS.index(x) > at, abs(LEVELS.index(x) - at)))
    following = named[0] if len(said) > 1 else "low" if "low" not in refused_so_far else None
    _efforts[key] = [*_efforts.get(key, []), following] if following else []
    emit("ai.model.adapted", provider=p.name, model=p.model, setting=EFFORT, refused=now, used=following or "")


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
    """The setting, among those sent, that the model's refusal is about: left out, or changed, from now on."""
    for what, pattern in REFUSED:
        if what in sent and pattern.search(message):
            if what == EFFORT:
                _another_effort(p, message)
            elif what != STALE_THINKING:
                _left_out.setdefault(_key(p), set()).add(what)
                emit("ai.model.adapted", provider=p.name, model=p.model, setting=what)
            return what
    return None


def forget() -> None:
    """Every model is asked again with every setting (tests)."""
    _left_out.clear()
    _efforts.clear()
    _most.clear()
