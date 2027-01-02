"""The tools of the investigation as the code reads them: names, types, allowed values. What they mean to the model
(their descriptions) is text the administrators can edit: app.ai.prompts, group "tools"."""

from typing import Any

from app.domain.alarm_states import OUTCOMES
from app.domain.severity import SEVERITIES

# First stage: the classification of the alarm, before any query.
CATEGORIES = ("identity_access", "phishing_email", "malware_execution", "ransomware_impact", "lateral_movement",
              "exfiltration", "network_threat", "defense_evasion", "policy_violation", "other")
# MITRE ATT&CK tactics, as a label on the events of the attack graph.
TACTICS = ("reconnaissance", "resource_development", "initial_access", "execution", "persistence",
           "privilege_escalation", "defense_evasion", "credential_access", "discovery", "lateral_movement",
           "collection", "command_and_control", "exfiltration", "impact")
EVENT_STATUSES = ("confirmed", "suspected", "ruled_out")

TEXT = {"type": "string"}
STEPS = {"type": "array", "items": {"type": "integer"}}


def _object(required: list[str] | None = None, **properties: Any) -> dict[str, Any]:
    return {"type": "object", "properties": properties, **({"required": required} if required else {})}


def _list(items: dict[str, Any], **limits: Any) -> dict[str, Any]:
    return {"type": "array", "items": items, **limits}


def _one_of(values: Any) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


# The verdict of an investigation whose data does not decide: stored without an outcome, always an analyst's to settle.
UNDETERMINED = "undetermined"

TOOLS: dict[str, dict[str, Any]] = {name: {"name": name, "parameters": parameters} for name, parameters in {
    "query_source": _object(["query", "purpose"], query=TEXT, start=TEXT, end=TEXT, purpose=TEXT),
    "describe_table": _object(["table"], table=TEXT),
    # `integration` gets the names of the organization's integrations at each run.
    "integration_lookup": _object(["integration", "operation", "args"], integration=TEXT, operation=TEXT,
                                  args={"type": "object"}, purpose=TEXT),
    "related_alarms": _object(["value"], value=TEXT),
    "threat_guidance": _object(["category", "reason"], category=_one_of(CATEGORIES), reason=TEXT),
    "classify_alarm": _object(["category", "hypothesis", "questions"], category=_one_of(CATEGORIES), hypothesis=TEXT,
                              rationale=TEXT, questions=_list(TEXT, maxItems=8),
                              # Only for a case, in place of `rationale` (case_alarms.tool)
                              alarms=_list(_object(["incident", "why"], incident=TEXT, why=TEXT))),
    "propose_verdict": _object(
        ["outcome", "confidence", "summary", "analysis", "evidence", "questions", "category", "severity", "events",
         "source_update", "classification"],
        outcome=_one_of([*OUTCOMES, UNDETERMINED]), confidence={"type": "number", "minimum": 0, "maximum": 1}, summary=TEXT,
        source_update=_object(["comment"], comment=TEXT), analysis=TEXT,
        evidence=_list(_object(["finding"], finding=TEXT, steps=STEPS)),
        questions=_list(_object(["question", "status", "answer"], question=TEXT,
                                status=_one_of(("confirmed", "ruled_out", "inconclusive")), answer=TEXT, steps=STEPS)),
        category=_one_of(CATEGORIES), severity=_object(["value", "reason"], value=_one_of(tuple(reversed(SEVERITIES))),
                                                               reason=TEXT, incidents=_list(TEXT)),
        # What the steps show to be wrong in the classification, rewritten (app.investigation.corrections)
        classification=_object(hypothesis=TEXT, rationale=TEXT, alarms=_list(
            _object(["incident", "why"], incident=TEXT, why=TEXT))),
        reclassification_reason=TEXT, recommendations=_list(TEXT),
        events=_list(_object(["title", "status", "steps"], title=TEXT, time=TEXT, entities=_list(TEXT),
                             tactic=_one_of(TACTICS), status=_one_of(EVENT_STATUSES), steps=STEPS)),
        # Only where alarms can be linked (with_chain)
        chain=_object(["alarms"], role=TEXT, alarms=_list(_object(
                          ["key", "role", "steps"], key=TEXT, role=TEXT, reason=TEXT, steps=STEPS)),
                      left_out=_list(_object(["key", "reason"], key=TEXT, reason=TEXT)))),
    "report_check": _object(["about_main_alarm", "finished", "unsupported"], about_main_alarm={"type": "boolean"},
                            main_alarm_note=TEXT, finished={"type": "boolean"}, finished_note=TEXT,
                            unsupported=_list(_object(["statement", "reason", "finding", "importance"],
                                                 statement=TEXT, reason=TEXT,
                                                 finding=_one_of(("contradicted", "not_shown", "shown")),
                                                 importance=_one_of(("important", "minor"))), maxItems=8),
                            links=_list(_object(["incident", "reason"], incident=TEXT, reason=TEXT), maxItems=20),
                            unexplored=_list(_object(["question", "why"], question=TEXT, why=TEXT), maxItems=3),
                            wording=_list(_object(["words", "correction", "where"], words=TEXT, correction=TEXT,
                                                  where=_one_of(("comment", "other"))), maxItems=8)),
}.items()}


def with_chain(verdict: dict[str, Any], candidates: bool, optional: bool = False) -> dict[str, Any]:
    """The verdict tool; with chain candidates, the verdict must also say which belong to the same threat. `optional`:
    without candidates, it may still link the alarms the investigation finds."""
    params = verdict["parameters"]
    if candidates:
        return {**verdict, "parameters": {**params, "required": [*params["required"], "chain"]}}
    if optional:
        return verdict
    return {**verdict, "parameters": {**params, "properties": {k: v for k, v in params["properties"].items()
                                                                if k != "chain"}}}


def integration_names(available: list[tuple[Any, Any]]) -> str:
    """The organization's integrations by product and kind, for a stage that does not read them."""
    return ", ".join(f"{c.manifest.label} ({c.manifest.type})" for _, c in available)


def integration_lines(available: list[tuple[Any, Any]]) -> str:
    """The organization's integrations: each instance with its product and read operations (the same operations as in
    Mentis's `#` integrations)."""
    lines = []
    for inst, c in available:
        ops = "; ".join(f"{o.name} ({o.description} Params: "
                        + (", ".join(f"{k}: {p.description}" for k, p in o.params.items()) or "none") + ")"
                        for o in c.operations)
        lines.append(f"- {inst.name}: {c.manifest.label} ({c.manifest.type}). Operations: {ops}")
    return "\n".join(lines)
