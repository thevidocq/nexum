"""Alarm state machine: the only place that decides which state changes are allowed.

    new ──take/assign──▶ acknowledged ◀──▶ waiting_organization
                              ▲   │              │
                              │   ▼              ▼
                              └ escalated ◀──────┘
    any open state ──close (outcome + note)──▶ closed ──reopen──▶ acknowledged (new without an owner)

    new ──repeats an open alarm──▶ in_series ──the series' first alarm is closed──▶ closed (duplicate)
                                       └──separated (not part of the series)──▶ new (acknowledged with an owner)

`in_series`: an occurrence of a series (same detection, all the same entities). It is not worked on its own: it follows the
series' first alarm and is closed with it.

`acknowledged` ("in charge") is the working state: an analyst owns the alarm and works on it. There is no separate
"in progress" (until 0.6 it repeated `acknowledged`; migration 0019 merged it).

Ownership is separate from state: take/assign set the owner (and move `new` to `acknowledged`);
release clears it (and moves `acknowledged` back to `new`).
"""

OPEN_STATES = ("new", "in_series", "acknowledged", "waiting_organization", "escalated")
STATES = (*OPEN_STATES, "closed")
OUTCOMES = ("true_positive_malicious", "true_positive_authorized", "benign", "false_positive", "duplicate")

# Changes made with the "change state" action (close and reopen have their own actions).
TRANSITIONS: dict[str, frozenset[str]] = {
    "new": frozenset(),
    "in_series": frozenset(),
    "acknowledged": frozenset({"waiting_organization", "escalated"}),
    "waiting_organization": frozenset({"acknowledged", "escalated"}),
    "escalated": frozenset({"acknowledged", "waiting_organization"}),
    "closed": frozenset(),
}


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())


def is_open(state: str) -> bool:
    return state in OPEN_STATES


def state_after_take(current: str) -> str:
    return "acknowledged" if current == "new" else current


def state_after_release(current: str) -> str:
    return "new" if current == "acknowledged" else current


def state_after_reopen(owner: object) -> str:
    """A reopened alarm is back in charge of its owner, or new when it has none."""
    return "acknowledged" if owner else "new"


def state_after_separate(owner: object) -> str:
    """An occurrence separated from its series is an alarm of its own: in charge of its owner, or new."""
    return "acknowledged" if owner else "new"
