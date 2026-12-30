"""Verdict check (as Mentis's answer check): is the verdict about the alarm, and is what it says in the data?

Level 1 always runs, without a model, and checks what rules check exactly:
- `unknown_value`: an address (IP, MAC, URL, domain), an e-mail, a hash or a Windows path or registry key in the
  verdict that is nowhere in the alarm, the chain candidates or the investigation's steps (an invented or mistyped
  value). Values are read and compared by Mentis's value check (check_values, copied from Mentis): normalised, so
  "10[.]0[.]0[.]1" is 10.0.0.1 and an address with its port is the address;
- `main_alarm_absent`: the verdict names none of the main alarm's entities (it may be about another alarm);
- `evidence_without_step`: an evidence cites no step that showed data;
- `queries_waiting` (added by the agent): none of the queries of an analyst's request has run, they wait for an approval.
Level 2: a model (the checker: the setting's model, or the investigation's) reads the verdict with the alarm and the
investigation's steps and says whether the verdict assesses the main alarm and which statements the data does not
support. Its failure never fails the investigation: the check says it could not run.

Modes (AI settings, section `verdict_check`):
- "warn" (default): the verdict goes back to the model once with its issues (setting `correct`, on by default) and is
  shown with those that remain;
- "block": a verdict with issues is sent back to the model once with them; if issues remain, approving needs the
  analyst to acknowledge them, and the verdict is never approved automatically;
- "off": level 2 does not run (level 1 still does).

An issue is important unless the checker says it could not change the outcome, the severity or the actions: a minor one
is kept apart (`minor`), and by itself neither flags a verdict nor sends it back.

Stored in the verdict as `check`: {"mode", "status": "ok" | "issues", "judge": "ok" | "unavailable" | "off",
"issues": [{"level": 1, "code", "value"?} | {"level": 2, "code": "not_main_alarm" | "unsupported", "text"}],
"minor": [as an "unsupported" issue], "checker": "provider · model" | None, "retried": bool}.
"""

import json
import re
from pathlib import Path
from typing import Any

from app.ai.prompts import ORIGINAL, Prompts
from app.cases.keys import short_key
from app.investigation import check_values, verdict_text
from app.investigation.tools import UNDETERMINED

QUOTES = " «»“”\"."  # a statement quoted by the checker is quoted here once
MODES = ("warn", "block", "off")
MAX_ISSUES = 10
MAX_VALUES = 6  # invented values reported at once: more never hide the other issues
MAX_IMPORTANT = MAX_MINOR = 4  # statements of the checker's report, as its prompt asks
# The steps the checker reads, in characters: a part of its context window, between these bounds.
EVIDENCE_CHARS = (24_000, 90_000)
STEP_CHARS = 12_000
STUBS_CHARS = 4_000
MAIN_CHARS = (4_000, 24_000)  # the alarm, with its original event: a part of the window too
VERDICT_CHARS = 16_000
CUT = " … [cut here: more follows that is not shown; do not report what may be in it]"
CONTEXT_CHARS = 8_000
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
    """What the verdict says of the alarm, the recommendations aside."""
    parts = [verdict.get("summary"), verdict.get("analysis"), (verdict.get("source_update") or {}).get("comment"),
             (verdict.get("severity") or {}).get("reason"), verdict.get("reclassification_reason")]
    for field, key in (("events", "title"), ("evidence", "finding"), ("questions", "answer")):
        parts += [x.get(key) for x in verdict.get(field) or [] if isinstance(x, dict)]
    return "\n".join(str(p) for p in parts if p)


def _escaped(text: str) -> str:
    """A text that is, or holds, JSON (the original event, a cell with an object) as its values are written."""
    return text.replace("\\\\", "\\").replace("\\/", "/").replace('\\"', '"')


# Markdown around a value: `C:\\Temp\\a.exe`, **https://…**. A space, so that the value ends there.
MARKS = re.compile(r"`+|\*\*+")


def _in_data(value: check_values.Value, corpus: str) -> bool:
    """The value is written in the data as it is, not as a piece of another one ("10.0.0.1" of "110.0.0.12"). A domain is also
    in its subdomains and in the addresses of its mailboxes."""
    text = value.text.lower().rstrip(")]}*,;:.") if value.kind in ("path", "url") else value.text.lower()
    before = r"(?<![\w-])" if value.kind == "domain" else r"(?<![\w.-])"
    return bool(re.search(before + re.escape(text) + r"(?![\w-]|\.\w)", corpus))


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
            if "\\" in out[-1] and (plain := _escaped(out[-1])) != out[-1]:
                out.append(plain)
    walk(data)
    return "\n".join(out)


def _not_given(said: str, passages: list[str]) -> list[str]:
    return [v.text for v in _missing(said, passages)]


def _missing(said: str, passages: list[str]) -> list[check_values.Value]:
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
    return [v for v in left if not check_values._ip_port(v, pieces)]


def _names(entities: list[dict[str, Any]]) -> set[str]:
    """The forms an entity can be named by: in full, an account without its domain, a host without its own."""
    out = set()
    for e in entities:
        kind, value = str(e.get("type") or ""), str(e.get("value") or "").strip().lower()
        out |= {value, value.split("@")[0], value.split("\\")[-1], short_key(kind, value) or value}
        if kind == "ip":
            out.add(check_values._ip_key(value))
    return {x for x in out if len(x) >= 3}


def _names_one(said: str, names: set[str]) -> bool:
    plain = check_values.normalize(said)
    text = f"{said}\n{plain}".lower()
    return any(re.search(rf"(?<!\w){re.escape(n)}(?!\w)", text) for n in names) \
        or any(v.kind == "ip" and v.key in names for v in check_values.extract(plain))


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
    if on["invented_values"]:
        # A recommendation may send to a page or a site that the data does not name.
        todo = "\n".join(str(x) for x in verdict.get("recommendations") or [])
        missing = [*_missing(MARKS.sub(" ", said), passages),
                   *(v for v in _missing(MARKS.sub(" ", todo), passages) if v.kind not in ("url", "domain"))]
        # Written as in the data (an account's short form read as a domain, "e.russo"): not invented.
        unknown = dict.fromkeys(v.text.lower() for v in missing if not _in_data(v, corpus))
        written = {v.text.lower(): v.text for v in reversed(missing)}
        issues = [{"level": 1, "code": "unknown_value", "value": written[x]} for x in unknown][:MAX_VALUES]
    names = _names(alarm_context.get("entities") or [])
    if on["main_alarm"] and names and not _names_one(said, names):
        issues.append({"level": 1, "code": "main_alarm_absent"})
    # Evidence left with no step that showed something (it cited none, or only refused, failed or held ones).
    if on["evidence_steps"] and (without := [e.get("n") for e in verdict.get("evidence") or [] if not e.get("steps")]):
        issues.append({"level": 1, "code": "evidence_without_step", "ns": without})
    return issues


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
    order = sorted(range(len(steps)), key=lambda i: (steps[i].get("seq") not in first, -i))
    kept: set[int] = set()
    size = 2
    for i in order:
        if size + len(texts[i]) + 1 <= budget:
            kept.add(i)
            size += len(texts[i]) + 1
    out = [texts[i] for i in range(len(steps)) if i in kept]
    if left := [i for i in range(len(steps)) if i not in kept]:
        stubs = [{k: str(items[i][k])[:160] if k == "purpose" else items[i][k]
                  for k in ("step", "kind", "status", "purpose", "row_count") if k in items[i]} for i in left]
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
    item: dict[str, Any] = {"step": s.get("seq"), "kind": s.get("kind"), "status": s.get("status")}
    for k in ("purpose", "query", "row_count", "columns", "question", "answer", "value", "reason", "text",
              "product", "operation"):
        if d.get(k) not in (None, "", []):
            limit = 4000 if k == "answer" else 800
            item[k] = str(d[k])[:limit] if isinstance(d[k], str) else d[k]
    if s.get("kind") == "analysis":  # what the investigation of another alarm of the case concluded
        item |= {k: d[k] for k in ("ref", "title", "outcome", "summary", "evidence", "events", "with", "unlike") if d.get(k)}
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
    """The step as JSON within its bound: fewer rows or records (saying how many are shown), never cut in the middle."""
    item = dict(item)
    text = json.dumps(item, ensure_ascii=False, default=str)
    for k in ("rows", "records", "alarms"):
        while len(text) > STEP_CHARS and item.get(k):
            item[k] = item[k][:len(item[k]) * 3 // 4]
            item[f"{k}_shown"] = len(item[k])
            text = json.dumps(item, ensure_ascii=False, default=str)
    if len(text) > STEP_CHARS:  # one value alone is longer: its start, said to be cut
        text = json.dumps({"step": item.get("step"), "kind": item.get("kind"), "status": item.get("status"), "cut": True,
                           "text": text[:STEP_CHARS // 2]}, ensure_ascii=False)
    return text


def _part(value: dict[str, Any], limit: int) -> str:
    """A part of the message within its limit; the checker is told when it does not have all of it."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + CUT


def judge_messages(verdict: dict[str, Any], alarm_context: dict[str, Any], steps: list[dict[str, Any]],
                   language: str, raw_logs: bool, prompts: Prompts = ORIGINAL, window: int = 0,
                   rows: int | None = None) -> list[dict[str, Any]]:
    low, high = EVIDENCE_CHARS
    budget = min(high, max(low, window * 6 // 5))  # about 40% of the window, at 3 characters a token
    main = {k: alarm_context.get(k) for k in ("title", "description", "severity", "rule", "mitre_tactics",
                                              "first_event_at", "last_event_at", "now_utc",
                                              "entities", *(("raw",) if raw_logs else ()))}
    # The longest last: the analysis, if anything, is cut, never the comment that goes to the source.
    shown = {**{k: verdict.get(k) for k in ("outcome", "category", "severity", "summary")},
             "comment": (verdict.get("source_update") or {}).get("comment"),
             **{k: verdict.get(k) for k in ("events", "analysis")}}
    shown["outcome"] = shown["outcome"] or UNDETERMINED
    given = {k: alarm_context[k] for k in GIVEN if alarm_context.get(k)}
    others = ("\n\nOTHER ALARMS (known to the investigation from the start):\n"
              + json.dumps(given, ensure_ascii=False, default=str)[:CONTEXT_CHARS]) if given else ""
    return [{"role": "system", "content": prompts.render("verdict_check", {"language": language})},
            {"role": "user", "content": "MAIN ALARM:\n" + _part(main, min(MAIN_CHARS[1], max(MAIN_CHARS[0], window // 2)))
             + others + "\n\nVERDICT:\n" + _part(shown, VERDICT_CHARS)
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
    return issues + important[:MAX_IMPORTANT], minor[:MAX_MINOR]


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
        else:
            lines.append(f"- Not supported by the steps: {i.get('text', '')}")
    return "\n".join(lines)
