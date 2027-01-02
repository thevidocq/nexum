"""The guardrails, all of them: a control in the code that decides, limits or blocks something has its entry here, so the
page shows it. Those with a setting are read and written in the AI settings (app/ai/settings.py), each value inherited
on its own; the fixed ones have none: they are what makes the agent safe to run.

The texts of the page are in the UI's dictionaries (`guardrails.<key>` and `guardrails.<key>_hint`)."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.ai.settings import CORRELATION_BOUNDS, DEFAULTS, GUARDRAIL_BOUNDS, LEVEL_SECTIONS, QUERY_BOUNDS

GROUPS = ("verdict", "queries", "actions", "cases", "usage")
FIXED, SWITCH, NUMBER, CHOICE, TABLES = "fixed", "switch", "number", "choice", "tables"


@dataclass(frozen=True)
class Guardrail:
    key: str
    group: str
    kind: str = FIXED
    section: str = ""
    field: str = ""
    on: Any = True            # of a switch: the values stored when it is on and off
    off: Any = False
    low: int = 0
    high: int = 0
    unit: str = ""            # percent, hours, days, queries, rows, alarms, turns, analyses, tokens
    options: tuple[str, ...] = ()
    switch: str = ""          # of a number: the field of the same section that turns it on and off
    # Of a number or a choice without a switch: whether it stops anything at this value.
    active: Callable[[Any, dict[str, Any]], bool] | None = None
    counted: bool = True      # its interventions are recorded
    organization_only: bool = False

    def is_active(self, values: dict[str, dict[str, Any]]) -> bool:
        if self.kind == FIXED:
            return True
        section = values[self.section]
        value = section[self.field]
        if self.kind == SWITCH:
            return value == self.on
        if self.switch:
            return bool(section[self.switch])
        return self.active(value, section) if self.active else True


def _number(key: str, group: str, section: str, field: str, bounds: tuple[int, int], unit: str, **more: Any) -> Guardrail:
    return Guardrail(key, group, NUMBER, section, field, low=bounds[0], high=bounds[1], unit=unit, **more)


def _own(key: str, group: str, unit: str, **more: Any) -> Guardrail:
    """A number of the guardrails' own section, named after it."""
    return _number(key, group, "guardrails", key, GUARDRAIL_BOUNDS[key], unit, **more)


CATALOG: tuple[Guardrail, ...] = (
    Guardrail("invented_values", "verdict", SWITCH, "guardrails", "invented_values"),
    Guardrail("main_alarm", "verdict", SWITCH, "guardrails", "main_alarm"),
    Guardrail("evidence_steps", "verdict", SWITCH, "guardrails", "evidence_steps"),
    Guardrail("finished_verdict", "verdict", SWITCH, "guardrails", "finished_verdict"),
    _own("min_confidence", "verdict", "percent", switch="confidence_check"),
    Guardrail("open_questions", "verdict", SWITCH, "guardrails", "open_questions"),
    Guardrail("unproven_events", "verdict"),
    Guardrail("failed_steps", "verdict", counted=False),
    Guardrail("severity_unchanged", "verdict", counted=False),

    Guardrail("read_only", "queries"),
    Guardrail("tenant_data", "queries", counted=False),
    Guardrail("public_values", "queries"),
    Guardrail("alarm_time", "queries"),
    _number("max_queries", "queries", "queries", "max_queries", QUERY_BOUNDS["max_queries"], "queries"),
    _number("max_queries_follow_up", "queries", "queries", "max_queries_follow_up", QUERY_BOUNDS["max_queries_follow_up"],
            "queries"),
    _number("max_queries_check", "queries", "queries", "max_queries_check", QUERY_BOUNDS["max_queries_check"], "queries",
            active=lambda v, _: v > 0),
    _number("max_window_hours", "queries", "queries", "max_window_hours", QUERY_BOUNDS["max_window_hours"], "hours"),
    Guardrail("allowed_tables", "queries", TABLES, "queries", "allowed_tables", active=lambda v, _: bool(v)),
    Guardrail("query_approval", "queries", SWITCH, "approval", "queries", on="approval", off="within_limits"),
    _number("max_rows", "queries", "queries", "max_rows", QUERY_BOUNDS["max_rows"], "rows", counted=False),
    Guardrail("raw_logs", "queries", SWITCH, "data", "raw_logs", on=False, off=True, counted=False),
    Guardrail("exclude_llm", "queries", SWITCH, "data", "exclude_llm", counted=False, organization_only=True),
    _own("model_rows", "queries", "rows", counted=False),
    _own("max_turns", "queries", "turns", counted=False),
    _own("related_days", "queries", "days", counted=False),
    _own("known_fp_days", "queries", "days", counted=False),

    Guardrail("source_updates", "actions", CHOICE, "approval", "source_updates",
              options=("approval", "automatic", "never"), counted=False),
    _number("auto_min_confidence", "actions", "approval", "auto_min_confidence", (50, 100), "percent",
            active=lambda _, s: s["source_updates"] == "automatic"),
    Guardrail("auto_needs_data", "actions", SWITCH, "guardrails", "auto_needs_data"),
    Guardrail("auto_needs_check", "actions", SWITCH, "guardrails", "auto_needs_check"),
    Guardrail("auto_needs_analyses", "actions", SWITCH, "guardrails", "auto_needs_analyses"),
    Guardrail("automatic_scope", "actions", counted=False),
    Guardrail("close_on_approval", "actions", CHOICE, "guardrails", "close_on_approval", options=("source", "nexum", "off"),
              active=lambda v, _: v != "off", counted=False),
    Guardrail("close_duplicates", "actions", CHOICE, "guardrails", "close_duplicates", options=("source", "nexum", "off"),
              active=lambda v, _: v != "off"),
    Guardrail("pending_verdict", "actions", counted=False),
    Guardrail("playbooks_by_person", "actions", counted=False),

    _number("hub_threshold", "cases", "correlation", "hub_threshold", (2, 100), "alarms", counted=False),
    _number("max_alarms", "cases", "correlation", "max_alarms", (2, 200), "alarms"),
    _number("case_analyses", "cases", "correlation", "case_analyses", CORRELATION_BOUNDS["case_analyses"], "analyses",
            active=lambda v, _: v > 0),
    Guardrail("proven_links", "cases", SWITCH, "guardrails", "proven_links"),
    Guardrail("case_main_threat", "cases", SWITCH, "guardrails", "case_main_threat", counted=False),
    Guardrail("case_left_out", "cases", SWITCH, "guardrails", "case_left_out"),
    Guardrail("duplicate_address", "cases", SWITCH, "guardrails", "duplicate_address", counted=False),
    _own("common_share", "cases", "percent", counted=False),
    Guardrail("private_addresses", "cases", counted=False),
    Guardrail("case_merge", "cases", counted=False),

    Guardrail("reply_limit", "usage"),  # set on each model (its form), not in a settings section
    _number("analyses_per_hour", "usage", "limits", "analyses_per_hour", (0, 100_000), "analyses"),
    _number("tokens_per_day", "usage", "limits", "tokens_per_day", (0, 2_000_000_000), "tokens", active=lambda v, _: v > 0),
)
BY_KEY = {g.key: g for g in CATALOG}


def at_level(level: str) -> list[Guardrail]:
    """The guardrails of a settings level: the fixed ones, and those it may set."""
    return [g for g in CATALOG if g.kind == FIXED or (g.section in LEVEL_SECTIONS[level]
                                                      and (level == "organization" or not g.organization_only))]


__all__ = ["BY_KEY", "CATALOG", "DEFAULTS", "FIXED", "GROUPS", "Guardrail", "at_level"]
