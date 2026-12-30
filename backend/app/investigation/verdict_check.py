"""Verdict check (as Mentis's answer check): is the verdict about the alarm, and is what it says in the data?

Level 1 always runs, without a model, and checks what rules check exactly:
- `unknown_value`: an address (IP, MAC, URL, domain), an e-mail, a hash or a Windows path or registry key in the
  verdict that is nowhere in the alarm, the chain candidates or the investigation's steps (an invented or mistyped
  value). Values are read and compared by Mentis's value check (check_values, copied from Mentis): normalised, so
  "10[.]0[.]0[.]1" is 10.0.0.1 and an address with its port is the address;
- `main_alarm_absent`: the verdict names none of the main alarm's entities (it may be about another alarm).
Level 2: a model (the checker: the setting's model, or the investigation's) reads all that the analyst reads (the
verdict, its findings, the answers to the questions, the actions, and the classification) with the alarm and the
investigation's steps. It says whether the verdict assesses the main alarm, which statements the data does not support
(a question left open that a step answers included) and which words are not in the report's language. Its failure never fails the
investigation: the check says it could not run.

The checker also asks what was not looked for (`leads`): a lead in the data that nobody followed and that could change
the outcome, the severity or the reach of the attack. The verdict then goes back to the model once with its tools, and
the model decides how to look (agent.py); a lead that stays is minor. Nexum only passes the question on.

Modes (AI settings, section `verdict_check`):
- "warn" (default): the verdict goes back to the model once with its issues (setting `correct`, on by default) and is
  shown with those that remain;
- "block": a verdict with issues is sent back to the model once with them; if issues remain, approving needs the
  analyst to acknowledge them, and the verdict is never approved automatically;
- "off": level 2 does not run (level 1 still does).

An issue is important unless the checker says it could not change the outcome, the severity or the actions: a minor one
is kept apart (`minor`), and by itself neither flags a verdict nor sends it back. A word in another language is important
in the comment, which leaves Nexum, and minor elsewhere.

Stored in the verdict as `check`: {"mode", "status": "ok" | "issues", "judge": "ok" | "unavailable" | "off",
"issues": [{"level": 1, "code", "value"?} | {"level": 2, "code": "not_main_alarm" | "unsupported" | "wording", "text"}],
"minor": [as an "unsupported" or "wording" issue], "checker": "provider · model" | None, "retried": bool}.
"""

import json
from pathlib import Path
from typing import Any

from app.ai.prompts import ORIGINAL, Prompts
from app.investigation import check_values, verdict_text
from app.investigation.tools import UNDETERMINED

QUOTES = " «»“”\"."  # a statement quoted by the checker is quoted here once
MODES = ("warn", "block", "off")
MAX_ISSUES = 10
MAX_IMPORTANT = MAX_MINOR = 4  # statements of the checker's report, as its prompt asks
# The steps the checker reads, in characters: a part of its context window, between these bounds.
EVIDENCE_CHARS = (24_000, 90_000)
STEP_CHARS = 12_000
STUBS_CHARS = 4_000
CONTEXT_CHARS = 8_000
PARTS_CHARS = 10_000  # the verdict's findings, answers and actions
CLASSIFICATION_CHARS = 8_000
MAX_WORDING = 4
MAX_LEADS = 3
# What the investigation knew of other alarms before its first step: a verdict may state it without citing a step.
GIVEN = ("chain_candidates", "case", "known_false_positives")

# The kinds of value whose absence from the data means the model made them up. Times, dates, durations and numbers
# are left out (written in many forms across logs and prose), and so are codes (a MITRE technique is the model's
# reading, not a value of the data).
CHECKED_KINDS = {"ip", "email", "hash", "url", "domain", "path", "mac"}

# What a domain ends with: the top-level domains in use (tlds.txt, from the Public Suffix List) and the endings of internal
# and reserved names. Anything else with a dot is not one: two sentences written without the space ("shown.The").
TLDS = frozenset((Path(__file__).parent / "tlds.txt").read_text(encoding="ascii").split()) | {
    "local", "localdomain", "lan", "corp", "internal", "intranet", "home", "private", "domain", "ad", "onion", "arpa",
    "test", "example", "invalid", "localhost"}


def _text(verdict: dict[str, Any]) -> str:
    parts = [verdict.get("summary"), verdict.get("analysis"), (verdict.get("source_update") or {}).get("comment"),
             (verdict.get("severity") or {}).get("reason")]
    parts += [e.get("title") for e in verdict.get("events") or []]
    return "\n".join(str(p) for p in parts if p)


def _answers_text(verdict: dict[str, Any]) -> str:
    """The findings, the answers to the questions and what the verdict corrects of the classification: read by the
    analyst, so their values must exist too."""
    fixed = verdict.get("classification") or {}
    parts = [fixed.get("hypothesis"), fixed.get("rationale"), *(fixed.get("alarms") or {}).values()]
    parts += [e.get("finding") for e in verdict.get("evidence") or []] + [q.get("answer") for q in verdict.get("questions") or []]
    return "\n".join(str(p) for p in parts if p)


def _flat(data: Any) -> str:
    """A step's data (or the alarm) as plain text, one value per line, as written (no JSON escaping of paths)."""
    out: list[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif x is not None:
            out.append(str(x))
    walk(data)
    return "\n".join(out)


def _not_given(said: str, passages: list[str]) -> list[str]:
    """The values of a checked kind that no passage gives, read and compared as Mentis's check does. Its `check` also
    tells a value given for another fact, which is no issue here and takes most of its time: tens of seconds on the
    rows of a whole investigation."""
    values = [v for v in check_values.extract(said) if v.kind in CHECKED_KINDS
              and not (v.kind == "domain" and v.key.rsplit(".", 1)[-1] not in TLDS)]
    if not values:
        return []
    known = [k for p in passages for k in check_values.extract(p, passage=True)]
    hosts = {k.key for k in known if k.kind == "domain"} | {h for k in known if (h := check_values._host(k))}
    left = [v for v in values if not any(check_values._same(v, k) for k in known)
            and not (v.kind == "domain" and v.key in hosts)]
    # "10.0.0.5:443" for a passage that says "10.0.0.5 on port 443".
    pieces = [(s, set(), check_values.extract(s, passage=True)) for p in passages for s in check_values.segments(p)] \
        if any(v.kind == "ip" and ":" in v.key for v in left) else []
    return [v.text for v in left if not check_values._ip_port(v, pieces)]


# The guardrail (app/guardrails/catalog.py) each rule is.
GUARDRAIL = {"unknown_value": "invented_values", "main_alarm_absent": "main_alarm", "evidence_without_step": "evidence_steps"}


def rules(verdict: dict[str, Any], alarm_context: dict[str, Any], steps: list[dict[str, Any]],
          on: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Level 1: exact checks, no model. `on`: the guardrails' settings (none: every rule)."""
    on = on or dict.fromkeys(GUARDRAIL.values(), True)
    said = _text(verdict)
    passages = [_flat(alarm_context), *(_flat(s.get("data") or {}) for s in steps)]
    corpus = "\n".join(passages).lower()
    issues: list[dict[str, Any]] = []
    seen: set[str] = set()
    for value in _not_given(f"{said}\n{_answers_text(verdict)}", passages) if on["invented_values"] else []:
        if value.lower() in seen:
            continue
        # Written as in the data (an account's short form read as a domain, "e.russo"): not invented.
        if value.lower() in corpus:
            continue
        seen.add(value.lower())
        issues.append({"level": 1, "code": "unknown_value", "value": value})
    # An entity named in full or by its short form (an account without its domain, a host without its domain).
    values = {f for e in alarm_context.get("entities") or [] for v in [str(e.get("value") or "").lower()]
              for f in (v, v.split("@")[0], v.split("\\")[-1]) if len(f) >= 3}
    if on["main_alarm"] and values and not any(v in said.lower() for v in values):
        issues.append({"level": 1, "code": "main_alarm_absent"})
    # Evidence left with no step that showed something (it cited none, or only refused, failed or held ones).
    if on["evidence_steps"] and (without := [e.get("n") for e in verdict.get("evidence") or [] if not e.get("steps")]):
        issues.append({"level": 1, "code": "evidence_without_step", "ns": without})
    return issues[:MAX_ISSUES]


def cited(verdict: dict[str, Any]) -> set[int]:
    """The steps the verdict rests on."""
    parts = [*(verdict.get("evidence") or []), *(verdict.get("events") or []), *(verdict.get("questions") or [])]
    return {n for p in parts if isinstance(p, dict) for n in p.get("steps") or [] if isinstance(n, int)}


def evidence(steps: list[dict[str, Any]], raw_logs: bool, first: set[int] = frozenset(),  # type: ignore[assignment]
             budget: int = EVIDENCE_CHARS[0], rows: int | None = None) -> str:
    """The investigation's steps for the judge, compact and bounded, with what the agent itself was given of them: the
    rows (at most `rows` each) only where raw logs may leave (the checker can be another provider), else the summaries.
    Integration records (reputation, EDR, tickets) are evidence too. A query comes with the period it covered. Over the
    bound, the steps the verdict cites (`first`) stay, then the latest; of the others the judge gets what they looked
    for and how much they found."""
    items = [_item(s, raw_logs, rows) for s in steps]
    texts = [_fitted(x) for x in items]
    # Those behind the case's alarms are all cited, by the verdicts of their alarms.
    order = sorted(range(len(steps)), key=lambda i: (steps[i].get("seq") not in first and "of_alarm" not in steps[i], -i))
    kept: set[int] = set()
    size = 2
    for i in order:
        if size + len(texts[i]) + 1 <= budget:
            kept.add(i)
            size += len(texts[i]) + 1
    out = [texts[i] for i in range(len(steps)) if i in kept]
    if left := [i for i in range(len(steps)) if i not in kept]:
        stubs = [{k: str(items[i][k])[:160] if k == "purpose" else items[i][k]
                  for k in ("step", "of_alarm", "alarm_step", "kind", "status", "purpose", "row_count")
                  if k in items[i]} for i in left]
        while len(json.dumps(stubs, ensure_ascii=False)) > STUBS_CHARS:
            longest = next((x for x in stubs if "purpose" in x), None)
            if longest is None:
                break
            del longest["purpose"]
        out.insert(0, json.dumps({"left_out_for_length": stubs}, ensure_ascii=False))
    return "[" + ",".join(out) + "]"


def _item(s: dict[str, Any], raw_logs: bool, rows: int | None = None) -> dict[str, Any]:
    """A step as the judge reads it."""
    d = s.get("data") or {}
    number = {"of_alarm": s["of_alarm"], "alarm_step": s.get("alarm_step")} if "of_alarm" in s else {"step": s.get("seq")}
    item: dict[str, Any] = {**number, "kind": s.get("kind"), "status": s.get("status")}
    for k in ("purpose", "query", "row_count", "columns", "question", "answer", "value", "reason", "text",
              "product", "operation"):
        if d.get(k) not in (None, "", []):
            limit = 4000 if k == "answer" else 800
            item[k] = str(d[k])[:limit] if isinstance(d[k], str) else d[k]
    if s.get("kind") == "analysis":  # what the investigation of another alarm of the case concluded
        item |= {k: d[k] for k in ("ref", "title", "outcome", "summary", "evidence", "events", "with", "unlike", "answers",
                                   "check_issues") if d.get(k)}
    if d.get("start") and d.get("end"):
        item["period"] = {"from": d["start"], "to": d["end"]}
    if raw_logs and d.get("sample"):
        item["rows"] = d["sample"][:rows]
        if len(item["rows"]) < len(d["sample"]):
            item["rows_shown"] = len(item["rows"])
    if d.get("top_values"):
        item["top_values"] = d["top_values"]
    if d.get("records"):
        item["records"] = [r for r in d["records"][:10] if isinstance(r, dict)]
    if d.get("items"):
        item["alarms"] = [{"ref": a.get("reference"), "title": a.get("title"),
                            "at": a.get("first_event_at") or a.get("created_at"),
                            "from_this_alarm": a.get("from_this_alarm")} for a in d["items"][:10]
                          if isinstance(a, dict)]
    return item


def _fitted(item: dict[str, Any]) -> str:
    """The step as JSON within its bound: fewer rows (saying how many are shown), never a text cut in the middle."""
    item = dict(item)
    text = json.dumps(item, ensure_ascii=False, default=str)
    while len(text) > STEP_CHARS and item.get("rows"):
        item["rows"] = item["rows"][:len(item["rows"]) * 3 // 4]
        item["rows_shown"] = len(item["rows"])
        text = json.dumps(item, ensure_ascii=False, default=str)
    return text[:STEP_CHARS]


def _within(data: dict[str, Any], limit: int) -> str:
    """As JSON within the limit: the last items of the longest list are left out, saying so, never a text cut in half."""
    data, cut = {k: list(v) if isinstance(v, list) else v for k, v in data.items() if v}, 0
    while len(text := json.dumps({**data, **({"left_out_for_length": cut} if cut else {})}, ensure_ascii=False,
                                 default=str)) > limit:
        lists = [v for v in data.values() if isinstance(v, list) and v]
        if not lists:
            break
        max(lists, key=lambda v: len(json.dumps(v, ensure_ascii=False, default=str))).pop()
        cut += 1
    return text


def parts(verdict: dict[str, Any]) -> str:
    """What the verdict says besides its texts: the answers to the questions, the findings, the actions."""
    return _within({
        "questions": [{k: q.get(k) for k in ("question", "status", "answer", "steps") if q.get(k)}
                      for q in verdict.get("questions") or []],
        "findings": [{k: e.get(k) for k in ("finding", "steps") if e.get(k)} for e in verdict.get("evidence") or []],
        "recommendations": verdict.get("recommendations") or []}, PARTS_CHARS)


def classification(triage: dict[str, Any] | None) -> str:
    """The classification as the analyst reads it: the hypothesis and why, or the reason for each alarm of the case."""
    triage = triage or {}
    shown = {"hypothesis": triage.get("hypothesis"), "rationale": triage.get("rationale"),
             "alarms": [{k: a.get(k) for k in ("ref", "title", "outcome", "why") if a.get(k)}
                        for a in triage.get("alarms") or []]}
    return _within(shown, CLASSIFICATION_CHARS) if any(shown.values()) else ""


def judge_messages(verdict: dict[str, Any], alarm_context: dict[str, Any], steps: list[dict[str, Any]],
                   language: str, raw_logs: bool, prompts: Prompts = ORIGINAL, window: int = 0,
                   rows: int | None = None, triage: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    low, high = EVIDENCE_CHARS
    budget = min(high, max(low, window * 6 // 5))  # about 40% of the window, at 3 characters a token
    main = {k: alarm_context.get(k) for k in ("title", "description", "severity", "rule", "mitre_tactics",
                                              "first_event_at", "last_event_at", "now_utc",
                                              "entities", *(("raw",) if raw_logs else ()))}
    shown = {k: verdict.get(k) for k in ("outcome", "category", "severity", "summary", "analysis",
                                         "events")}
    shown["outcome"] = shown["outcome"] or UNDETERMINED
    shown["comment"] = (verdict.get("source_update") or {}).get("comment")
    given = {k: alarm_context[k] for k in GIVEN if alarm_context.get(k)}
    others = ("\n\nOTHER ALARMS (known to the investigation from the start):\n"
              + json.dumps(given, ensure_ascii=False, default=str)[:CONTEXT_CHARS]) if given else ""
    said, classified = parts(verdict), classification(triage)
    # What the checker reads more of the verdict comes out of the steps' room, so that the request does not grow.
    budget = max(low // 2, budget - len(said) - len(classified))
    return [{"role": "system", "content": prompts.render("verdict_check", {"language": language})},
            {"role": "user", "content": "MAIN ALARM:\n" + json.dumps(main, ensure_ascii=False, default=str)[:4000] + others
             + "\n\nVERDICT:\n" + json.dumps(shown, ensure_ascii=False, default=str)[:12000]
             + "\n\nANSWERS, FINDINGS AND ACTIONS OF THE VERDICT:\n" + said
             + (f"\n\nCLASSIFICATION (as the analyst reads it):\n{classified}" if classified else "")
             + "\n\nEVIDENCE:\n" + evidence(steps, raw_logs, cited(verdict), budget, rows)}]


def judge_issues(args: dict[str, Any] | None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Level 2: the checker's report as issues, the important ones and the minor ones. A statement that the checker,
    having given its reason, finds shown by the data is no issue."""
    args = args or {}
    issues: list[dict[str, Any]] = []
    important: list[dict[str, Any]] = []
    minor: list[dict[str, Any]] = []
    if args.get("about_main_alarm") is False:
        note = str(args.get("main_alarm_note") or "").strip()
        issues.append({"level": 2, "code": "not_main_alarm", "text": note[:400]})
    seen: set[str] = set()
    reported = args.get("unsupported")
    for u in reported if isinstance(reported, list) else []:  # the schema is not enforced by every provider
        if not isinstance(u, dict) or not str(u.get("statement") or "").strip():
            continue
        if u.get("finding") == "shown":
            continue
        statement, reason = verdict_text.text(u["statement"], 300).strip(QUOTES) or "…", verdict_text.text(u.get("reason"), 400)
        text = f"«{statement}»: {reason}" if reason else statement
        key = " ".join(text.casefold().split())
        if key in seen:
            continue  # a checker that reports the same statement more than once: shown once
        seen.add(key)
        (minor if u.get("importance") == "minor" else important).append({"level": 2, "code": "unsupported", "text": text})
    in_comment, elsewhere = _wording(args.get("wording"))
    return issues + important[:MAX_IMPORTANT] + in_comment, minor[:MAX_MINOR] + elsewhere


def leads(args: dict[str, Any] | None) -> list[dict[str, Any]]:
    """What the checker asks that nobody looked for."""
    out: list[dict[str, Any]] = []
    given = (args or {}).get("unexplored")
    for x in given if isinstance(given, list) else []:
        if not isinstance(x, dict) or not (question := verdict_text.text(x.get("question"), 300)):
            continue
        why = verdict_text.text(x.get("why"), 300)
        out.append({"level": 2, "code": "unexplored", "text": f"{question} {why}".strip()})
    return out[:MAX_LEADS]


def settled(check: dict[str, Any]) -> dict[str, Any]:
    """The check as stored: the leads that nobody follows any more are minor, for the analyst to read."""
    check = dict(check)
    found = check.pop("leads", [])
    return {**check, "minor": [*found, *check["minor"]]}


def _wording(given: Any) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The words in another language: those of the comment, which is sent to the source, and the others."""
    out: tuple[list[dict[str, Any]], list[dict[str, Any]]] = ([], [])
    seen: set[str] = set()
    for w in given if isinstance(given, list) else []:
        if not isinstance(w, dict):
            continue
        words, right = (verdict_text.text(w.get(k), 200).strip(QUOTES) for k in ("words", "correction"))
        if not words or not right or words.casefold() == right.casefold() or words.casefold() in seen:
            continue
        seen.add(words.casefold())
        out[0 if w.get("where") == "comment" else 1].append(
            {"level": 2, "code": "wording", "text": f"«{words}» → «{right}»"})
    return out[0][:MAX_WORDING], out[1][:MAX_WORDING]


def feedback(issues: list[dict[str, Any]]) -> str:
    """The issues, for the model asked to revise its verdict."""
    lines = []
    for i in issues:
        if i["code"] == "unknown_value":
            lines.append(f"- The value {i['value']} is in no step and not in the alarm: remove it or prove it.")
        elif i["code"] == "main_alarm_absent":
            lines.append("- The verdict names none of the main alarm's entities: assess the main alarm.")
        elif i["code"] == "evidence_without_step":
            lines.append(f"- Evidence {', '.join(str(n) for n in i['ns'])}: no step that showed data is cited. Cite one, "
                         "or remove the evidence.")
        elif i["code"] == "queries_waiting":
            lines.append("- None of this run's queries has run (they wait for an analyst): say so, and conclude nothing "
                         "from them.")
        elif i["code"] == "not_main_alarm":
            lines.append(f"- The verdict does not assess the main alarm. {i.get('text', '')}".rstrip())
        elif i["code"] == "unexplored":
            lines.append(f"- Not looked for: {i.get('text', '')}")
        elif i["code"] == "wording":
            lines.append(f"- Not in the report's language, write it so: {i.get('text', '')}")
        else:
            lines.append(f"- Not supported by the steps: {i.get('text', '')}")
    return "\n".join(lines)
