"""Verdict check (as Mentis's answer check): is the verdict about the alarm, and is what it says in the data?

Level 1 always runs, without a model, and checks what rules check exactly:
- `unknown_value`: an address, an e-mail or a hash in the verdict that is nowhere in the alarm, the chain candidates
  or the investigation's steps (an invented or mistyped value);
- `main_alarm_absent`: the verdict names none of the main alarm's entities (it may be about another alarm).
Level 2: a model (the checker: the setting's model, or the investigation's) reads the verdict with the alarm and the
investigation's steps and says whether the verdict assesses the main alarm and which statements the data does not
support. Its failure never fails the investigation: the check says it could not run.

Modes (AI settings, section `verdict_check`):
- "warn" (default): the verdict is shown with the issues;
- "block": a verdict with issues is sent back to the model once with them; if issues remain, approving needs the
  analyst to acknowledge them, and the verdict is never approved automatically;
- "off": level 2 does not run (level 1 still does).

Stored in the verdict as `check`: {"mode", "status": "ok" | "issues", "judge": "ok" | "unavailable" | "off",
"issues": [{"level": 1, "code", "value"?} | {"level": 2, "code": "not_main_alarm" | "unsupported", "text"}],
"checker": "provider · model" | None, "retried": bool}.
"""

import json
import re
from typing import Any

MODES = ("warn", "block", "off")
MAX_ISSUES = 10
EVIDENCE_CHARS = 24_000

IPV4 = re.compile(r"\b(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)\b")
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
HASH = re.compile(r"\b(?:[A-Fa-f0-9]{64}|[A-Fa-f0-9]{40}|[A-Fa-f0-9]{32})\b")

JUDGE_TOOL = {
    "name": "report_check",
    "description": "Report the check of the verdict.",
    "parameters": {
        "type": "object",
        "properties": {
            "about_main_alarm": {"type": "boolean", "description": "Does the verdict assess the MAIN alarm (its "
                                 "detection, as in its title and description), not only another alarm of the chain?"},
            "main_alarm_note": {"type": "string", "description": "When it does not: one sentence on what it "
                                "assesses instead."},
            "unsupported": {"type": "array", "maxItems": 8, "items": {"type": "object", "properties": {
                "statement": {"type": "string", "description": "The statement of the verdict, quoted briefly."},
                "reason": {"type": "string", "description": "Why the data does not support it, one sentence."}},
                "required": ["statement", "reason"]}},
        },
        "required": ["about_main_alarm", "unsupported"],
    },
}

JUDGE_SYSTEM = """You check the verdict of a SOC investigation before an analyst reads it.
You get the MAIN alarm, the verdict, and the EVIDENCE: the investigation's steps (queries with their results, answers
of the organization's knowledge base, related alarms).
1. Does the verdict assess the MAIN alarm, i.e. what its title and description detected? A verdict that judges only
   another alarm of the chain (for instance a sign-in alarm when the main alarm is a file execution) does not.
2. Which statements of the verdict (summary, analysis, comment, severity reason, events) are not supported by the
   evidence: facts, values, times or conclusions that no step shows. Reasoning that follows from what the steps show
   is supported; a conclusion presented as a fact without a step is not.
Report only real problems, at most 8, each in one sentence, in {language}. Call report_check."""


def _text(verdict: dict[str, Any]) -> str:
    parts = [verdict.get("summary"), verdict.get("analysis"), (verdict.get("source_update") or {}).get("comment"),
             (verdict.get("severity") or {}).get("reason")]
    parts += [e.get("title") for e in verdict.get("events") or []]
    return "\n".join(str(p) for p in parts if p)


def rules(verdict: dict[str, Any], alarm_context: dict[str, Any], steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Level 1: exact checks, no model."""
    said = _text(verdict)
    known = (json.dumps(alarm_context, ensure_ascii=False, default=str) + "\n"
             + json.dumps(steps, ensure_ascii=False, default=str)).lower()
    issues: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pattern in (IPV4, EMAIL, HASH):
        for value in pattern.findall(said):
            v = value.lower()
            if v not in seen and v not in known:
                seen.add(v)
                issues.append({"level": 1, "code": "unknown_value", "value": value})
    # An entity named in full or by its short form (an account without its domain, a host without its domain).
    values = {f for e in alarm_context.get("entities") or [] for v in [str(e.get("value") or "").lower()]
              for f in (v, v.split("@")[0], v.split("\\")[-1]) if len(f) >= 3}
    if values and not any(v in said.lower() for v in values):
        issues.append({"level": 1, "code": "main_alarm_absent"})
    return issues[:MAX_ISSUES]


def evidence(steps: list[dict[str, Any]]) -> str:
    """The investigation's steps for the judge, compact and bounded."""
    out = []
    for s in steps:
        d = s.get("data") or {}
        item: dict[str, Any] = {"step": s.get("seq"), "kind": s.get("kind"), "status": s.get("status")}
        for k in ("purpose", "query", "row_count", "columns", "question", "answer", "value", "reason", "text"):
            if d.get(k) not in (None, "", []):
                item[k] = str(d[k])[:800] if isinstance(d[k], str) else d[k]
        if d.get("sample"):
            item["rows"] = d["sample"][:5]
        if d.get("top_values"):
            item["top_values"] = d["top_values"]
        if d.get("items"):
            item["alarms"] = [{"title": a.get("title"), "at": a.get("first_event_at")} for a in d["items"][:5]
                              if isinstance(a, dict)]
        out.append(item)
    return json.dumps(out, ensure_ascii=False, default=str)[:EVIDENCE_CHARS]


def judge_messages(verdict: dict[str, Any], alarm_context: dict[str, Any], steps: list[dict[str, Any]],
                   language: str) -> list[dict[str, Any]]:
    main = {k: alarm_context.get(k) for k in ("title", "description", "severity", "rule", "mitre_tactics",
                                              "first_event_at", "entities")}
    shown = {k: verdict.get(k) for k in ("outcome", "confidence", "category", "severity", "summary", "analysis",
                                         "events")}
    shown["comment"] = (verdict.get("source_update") or {}).get("comment")
    return [{"role": "system", "content": JUDGE_SYSTEM.replace("{language}", language)},
            {"role": "user", "content": "MAIN ALARM:\n" + json.dumps(main, ensure_ascii=False, default=str)[:4000]
             + "\n\nVERDICT:\n" + json.dumps(shown, ensure_ascii=False, default=str)[:12000]
             + "\n\nEVIDENCE:\n" + evidence(steps)}]


def judge_issues(args: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Level 2: the checker's report as issues."""
    args = args or {}
    issues: list[dict[str, Any]] = []
    if args.get("about_main_alarm") is False:
        note = str(args.get("main_alarm_note") or "").strip()
        issues.append({"level": 2, "code": "not_main_alarm", "text": note[:400]})
    for u in args.get("unsupported") or []:
        if not isinstance(u, dict) or not str(u.get("statement") or "").strip():
            continue
        statement, reason = str(u["statement"]).strip()[:300], str(u.get("reason") or "").strip()[:300]
        issues.append({"level": 2, "code": "unsupported", "text": f"«{statement}»: {reason}" if reason else statement})
    return issues[:MAX_ISSUES]


def feedback(issues: list[dict[str, Any]]) -> str:
    """The issues, for the model asked to revise its verdict (block mode)."""
    lines = []
    for i in issues:
        if i["code"] == "unknown_value":
            lines.append(f"- The value {i['value']} is in no step and not in the alarm: remove it or prove it.")
        elif i["code"] == "main_alarm_absent":
            lines.append("- The verdict names none of the main alarm's entities: assess the main alarm.")
        elif i["code"] == "not_main_alarm":
            lines.append(f"- The verdict does not assess the main alarm. {i.get('text', '')}".rstrip())
        else:
            lines.append(f"- Not supported by the steps: {i.get('text', '')}")
    return "\n".join(lines)
