"""The prompts Nexum sends, in the order of the settings page."""

import hashlib
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path

DEFAULTS = Path(__file__).parent / "defaults"
MAX_CHARS = 20_000
# The categories with a guidance of their own; every other alarm gets "guidance.other".
GUIDED = ("identity_access", "phishing_email", "malware_execution", "ransomware_impact", "lateral_movement",
          "exfiltration", "network_threat", "defense_evasion", "policy_violation")
MENTIS_LANGUAGES = ("it", "en")  # Mentis answers in the language it is asked in: one text per language


@dataclass(frozen=True)
class Prompt:
    key: str
    group: str
    variables: tuple[str, ...] = ()  # filled in by Nexum: {name}
    conditions: tuple[str, ...] = ()  # parts sent only when they hold: [[if name]] ... [[end]]
    required: tuple[str, ...] = ()  # variables without which the prompt has no sense
    tool: str | None = None  # the descriptions of this tool, one section per field (tool_text)

    @cached_property
    def original(self) -> str:
        return (DEFAULTS / f"{self.key}.txt").read_text(encoding="utf-8").strip()

    @cached_property
    def locked(self) -> str | None:
        """Security rules always added after the text; shown, never editable."""
        path = DEFAULTS / f"{self.key}.locked.txt"
        return path.read_text(encoding="utf-8").strip() if path.exists() else None


_ALL = (
    Prompt("classification", "investigation", ("organization", "language", "tables", "integrations"),
           ("knowledge", "tables_known", "integrations")),
    Prompt("investigation", "investigation",
           ("organization", "language", "tools", "source", "query_language", "allowed_tables", "max_window_hours",
            "max_rows", "max_queries", "tables"),
           ("source_queryable", "tables_known", "schema_unknown", "approval_required", "integrations", "mentis")),
    Prompt("follow_up", "investigation", ("request", "questions"), required=("request",)),
    Prompt("rejection_classification", "investigation", ("request",), required=("request",)),
    Prompt("rejection", "investigation", ("request", "questions"), required=("request",)),
    Prompt("verdict_check", "investigation", ("language",)),
    *(Prompt(f"guidance.{c}", "guidance") for c in (*GUIDED, "other")),
    *(Prompt(f"mentis.{name}.{lang}", "mentis", variables, conditions, required)
      for name, variables, conditions, required in (
          ("classification", ("organization", "title", "category", "hypothesis", "items"), (), ()),
          ("rejection", ("organization", "title", "category", "hypothesis", "items", "request"), (), ("request",)),
          ("enrichment", ("organization", "items"), (), ("items",)),
          ("final", ("organization", "title", "draft", "items", "request"), ("rejected",), ()),
          ("request", ("organization", "title", "request"), (), ("request",)))
      for lang in MENTIS_LANGUAGES),
    Prompt("tool.query_source", "tools", ("source", "query_language", "query_example"), tool="query_source"),
    Prompt("tool.describe_table", "tools", tool="describe_table"),
    Prompt("tool.integration_lookup", "tools", ("integrations",), required=("integrations",), tool="integration_lookup"),
    Prompt("tool.related_alarms", "tools", tool="related_alarms"),
    Prompt("tool.threat_guidance", "tools", tool="threat_guidance"),
    Prompt("tool.classify_alarm", "tools", tool="classify_alarm"),
    Prompt("tool.propose_verdict", "tools", tool="propose_verdict"),
    Prompt("tool.report_check", "tools", tool="report_check"),
)
CATALOG: dict[str, Prompt] = {p.key: p for p in _ALL}


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()
