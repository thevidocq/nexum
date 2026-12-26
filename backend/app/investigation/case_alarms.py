"""The alarms of a case in its classification: one line each, made by Nexum (number, title and what its investigation
concluded), with the reason in the model's words. The model fills in one reason per alarm; it never lists them itself, so
none is missing, and no outcome is misquoted."""

from typing import Any

from app.investigation.linked import names_incident
from app.investigation.verdict_text import text

WHY_CHARS = 600
NOTE = ("The alarms of the case, each already investigated, `main` being this one: the most serious threat found. Classify "
        "the case as a whole, once: the hypothesis tells what happened from the first alarm on, says what the main threat is "
        "and which alarms are part of it; `alarms` has one entry per alarm of the case, with why it is what it is; the "
        "category is that of the main threat. The questions are only what is still open: what links the alarms, and what "
        "their investigations left open.")


def listed(main: dict[str, Any], analysed: list[dict[str, Any]], others: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The case's alarms: the one the verdict is about (with what its own investigation found, when it had one), those
    with an investigation of their own (each with the alike ones it stands for), then the rest, which this one assesses."""
    out = [{"alarm_id": main["alarm_id"], "ref": main["ref"], "title": main["title"], "main": True, "analysed": False}]
    covered: set[str] = {main["alarm_id"]}
    for a in analysed:
        alike = [x["ref"] or x["title"] for x in a.get("with") or []]
        covered |= {a["alarm_id"], *alike}
        if a.get("main"):
            names = [n for n in (a["ref"] or a["title"], *alike) if n != (main["ref"] or main["title"])]
            out[0] |= {"analysed": True, "outcome": a.get("outcome"), "with": names, "summary": a.get("summary")}
            continue
        out.append({"alarm_id": a["alarm_id"], "ref": a["ref"], "title": a["title"], "main": False, "analysed": True,
                    "outcome": a.get("outcome"), "with": alike, "summary": a.get("summary")})
    out += [{"alarm_id": a["alarm_id"], "ref": a["ref"], "title": a["title"], "main": False, "analysed": False}
            for a in others if a["alarm_id"] not in covered and (a["ref"] or a["title"]) not in covered]
    return out


def name(alarm: dict[str, Any]) -> str:
    return alarm["ref"] or alarm["title"]


def tool(classify: dict[str, Any], alarms: list[dict[str, Any]]) -> dict[str, Any]:
    """The classification tool: for a case, a reason for each of its alarms in place of the one rationale."""
    params = classify["parameters"]
    drop = "rationale" if alarms else "alarms"
    properties = {k: v for k, v in params["properties"].items() if k != drop}
    if not alarms:
        return {**classify, "parameters": {**params, "properties": properties}}
    items = properties["alarms"]["items"]
    incident = {**items["properties"]["incident"], "enum": [name(a) for a in alarms]}
    items = {**items, "properties": {**items["properties"], "incident": incident}}
    properties["alarms"] = {**properties["alarms"], "items": items}
    return {**classify, "parameters": {**params, "properties": properties, "required": [*params["required"], "alarms"]}}


def reasons(alarms: list[dict[str, Any]], given: Any) -> dict[str, str]:
    """The reasons the model gave, by the alarm's id; what names no alarm of the case is dropped."""
    out: dict[str, str] = {}
    for x in given if isinstance(given, list) else []:
        said, why = (str(x.get("incident") or ""), text(x.get("why"), WHY_CHARS)) if isinstance(x, dict) else ("", "")
        alarm = next((a for a in alarms if said.strip() == name(a) or (a["ref"] and names_incident(said, a["ref"]))), None)
        if alarm is not None and why:
            out.setdefault(alarm["alarm_id"], why)
    return out


def lines(alarms: list[dict[str, Any]], given: dict[str, str]) -> list[dict[str, Any]]:
    """The lines as stored and shown. Without a reason, an alarm has the summary of its own investigation."""
    return [{**{k: v for k, v in a.items() if k != "summary"},
             "why": given.get(a["alarm_id"]) or text(a.get("summary"), WHY_CHARS) or None} for a in alarms]
