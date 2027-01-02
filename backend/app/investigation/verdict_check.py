"""Verdict check (as Mentis's answer check): is the verdict about the alarm, and is what it says in the data?

Level 1 always runs, without a model, and checks what rules check exactly:
- `unknown_value`: an address (IP, MAC, URL, domain), an e-mail, a hash or a Windows path or registry key in the
  verdict that is nowhere in the alarm, the chain candidates or the investigation's steps (an invented or mistyped
  value). Values are read and compared by Mentis's value check (check_values, copied from Mentis): normalised, so
  "10[.]0[.]0[.]1" is 10.0.0.1 and an address with its port is the address;
- `main_alarm_absent`: the verdict names none of the main alarm's entities (it may be about another alarm);
- `evidence_without_step`: an evidence cites no step that showed data;
- `link_not_shown` (added by the agent from the checker's `links`): the steps cited for an alarm linked do not tie it. What
  remains of it at the end is no issue: the alarm is no longer linked and an analyst decides (guardrail `proven_links`);
- `queries_waiting` (added by the agent): none of the queries of an analyst's request has run, they wait for an approval.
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

A verdict that is no final one (`unfinished`: it says that the work goes on) is asked for once more after the correction. If it
is still unfinished, the earlier one that was final stands (`not_finished`), for an analyst to decide (guardrail
`finished_verdict`).

An issue is important unless the checker says it could not change the outcome, the severity or the actions: a minor one
is kept apart (`minor`), and by itself neither flags a verdict nor sends it back. A word in another language is important
in the comment, which leaves Nexum, and minor elsewhere.

Stored in the verdict as `check`: {"mode", "status": "ok" | "issues", "judge": "ok" | "unavailable" | "off",
"issues": [{"level": 1, "code", "value"?} | {"level": 2, "code": "not_main_alarm" | "unfinished" | "unsupported" |
"wording", "text"}],
"minor": [as an "unsupported" or "wording" issue], "checker": "provider · model" | None, "retried": bool}.
"""

import ipaddress
import json
import re
from typing import Any

from app.ai.prompts import ORIGINAL, Prompts
from app.cases.keys import short_key
from app.domain.names import INTERNAL_ENDINGS, PUBLIC_ENDINGS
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

# What a domain ends with: the top-level domains in use (app/domain/names.py) and the endings of internal
# and reserved names. Anything else with a dot is not one: two sentences written without the space ("shown.The").
TLDS = PUBLIC_ENDINGS | INTERNAL_ENDINGS


def _text(verdict: dict[str, Any]) -> str:
    """What the verdict says of the alarm: its own texts."""
    parts = [verdict.get("summary"), verdict.get("analysis"), (verdict.get("source_update") or {}).get("comment"),
             (verdict.get("severity") or {}).get("reason"), verdict.get("reclassification_reason")]
    parts += [e.get("title") for e in verdict.get("events") or []]
    return "\n".join(str(p) for p in parts if p)


ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.DOTALL)


def _escaped(text: str) -> str:
    """A text that is, or holds, JSON (the original event, a cell with an object) as its values are written: a line break or
    a tab ends a value."""
    def plain(m: re.Match) -> str:
        c = m[1]
        if len(c) == 5:
            return chr(int(c[1:], 16))
        return " " if c in "nrtbf" else c if c in "\\/\"" else m[0]
    return ESCAPE.sub(plain, text)


# Markdown around a value: `C:\\Temp\\a.exe`, **https://…**. A space, so that the value ends there.
MARKS = re.compile(r"`+|\*\*+")


# What ends a value of each kind on its left and on its right, where it is a piece of a longer one otherwise. %2F and the
# like, before a value in an address, are the character they stand for.
EDGES = {"ip": (r"(?<![\d.])", r"(?!\d|\.\d)"), "hash": (r"(?<![0-9a-f])", r"(?![0-9a-f])"),
         "domain": (r"(?:(?<![\w-])|(?<=%[0-9a-f]{2}))", r"(?![\w-]|\.\w)")}
EDGE = (r"(?:(?<![\w.-])|(?<=%[0-9a-f]{2}))", r"(?![\w-]|\.\w)")
SHORTENED = r"\s?(?:…|\.\.\.|\[(?:…|\.\.\.)\])"


def _in_data(value: check_values.Value, corpus: str, said: str) -> bool:
    """The value is written in the data as it is, not as a piece of another one ("10.0.0.1" of "110.0.0.12"), or as its
    beginning where the verdict says so ("a1b2c3…"). A domain is also in its subdomains and in the addresses of its
    mailboxes."""
    text = value.text.lower().rstrip(")]}*,;:.") if value.kind in ("path", "url") else value.text.lower()
    left, right = EDGES.get(value.kind, EDGE)
    if re.search(re.escape(text) + SHORTENED, said.lower()):
        right = ""
    return any(re.search(left + re.escape(x) + right, corpus) for x in {text, check_values.normalize(text).lower()})


def _answers_text(verdict: dict[str, Any]) -> str:
    """The findings, the answers to the questions and what the verdict corrects of the classification: read by the
    analyst, so their values must exist too."""
    fixed = verdict.get("classification") or {}
    parts = [fixed.get("hypothesis"), fixed.get("rationale"), *(fixed.get("alarms") or {}).values()]
    parts += [e.get("finding") for e in verdict.get("evidence") or []] + [q.get("answer") for q in verdict.get("questions") or []]
    return "\n".join(str(p) for p in parts if p)


NESTED = 2  # JSON as a value of JSON


def _json(text: str) -> dict | list | None:
    if not text.lstrip().startswith(("{", "[")):
        return None
    try:
        found = json.loads(text)
    except (ValueError, RecursionError):
        return None
    return found if isinstance(found, (dict, list)) else None


def _flat(data: Any) -> str:
    """A step's data (or the alarm) as plain text, one value per line, as written (no JSON escaping of paths)."""
    out: list[str] = []

    def walk(x: Any) -> None:
        if isinstance(x, dict):
            for k, v in x.items():
                walk(k)
                walk(v)
        elif isinstance(x, (list, tuple)):
            for v in x:
                walk(v)
        elif x is not None:
            text = str(x)
            if "\\" in text and (inner := _json(text)) is not None:
                walk(inner)
                return
            out.append(text)
            for _ in range(NESTED):  # JSON cut short, or within another text, also as its values are written
                if "\\" not in text or (plain := _escaped(text)) == text:
                    break
                out.append(plain)
                text = plain
    walk(data)
    return "\n".join(out)


def _not_given(said: str, passages: list[str]) -> list[str]:
    return [v.text for v in _missing(_checked(said), passages)]


def _checked(said: str) -> list[check_values.Value]:
    """The values of a checked kind that a text states."""
    return [v for v in check_values.extract(said) if v.kind in CHECKED_KINDS
            and not (v.kind == "domain" and v.key.rsplit(".", 1)[-1] not in TLDS)]


def _advised(said: str) -> list[check_values.Value]:
    """Of a recommendation, only what can come from nowhere but the data: a hash, a public address. It may well name a
    private network to block, a mailbox to write to, a file to collect or a page to open that no step showed."""
    return [v for v in _checked(said) if v.kind == "hash" or v.kind == "ip" and _public(v.key)]


def _public(address: str) -> bool:
    try:
        return ipaddress.ip_address(address).is_global
    except ValueError:  # a network, an address with its port
        return False


def _missing(values: list[check_values.Value], passages: list[str]) -> list[check_values.Value]:
    """The values of a checked kind that no passage gives, read and compared as Mentis's check does. Its `check` also
    tells a value given for another fact, which is no issue here and takes most of its time: tens of seconds on the
    rows of a whole investigation."""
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
        texts = MARKS.sub(" ", f"{said}\n{_answers_text(verdict)}")
        advice = MARKS.sub(" ", "\n".join(str(x) for x in verdict.get("recommendations") or []))
        missing = _missing([*_checked(texts), *_advised(advice)], passages)
        whole = f"{texts}\n{advice}"
        whole += "\n" + check_values.normalize(whole)
        # Written as in the data (an account's short form read as a domain, "e.russo"): not invented.
        unknown = dict.fromkeys(v.text.lower() for v in missing if not _in_data(v, corpus, whole))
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
    parts = [*(verdict.get("evidence") or []), *(verdict.get("events") or []), *(verdict.get("questions") or []),
             *((verdict.get("chain") or {}).get("alarms") or [])]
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
        # With where each stands: the verdict may say it, and unseen it was reported as not shown.
        item["alarms"] = [{"ref": a.get("reference"), "title": a.get("title"),
                            **{k: a[k] for k in ("severity", "state", "outcome", "matched_as", "matched_value") if a.get(k)},
                            **({"can_be_linked": a["linkable"]} if "linkable" in a else {}),
                            "at": a.get("first_event_at") or a.get("created_at"),
                            "from_this_alarm": a.get("from_this_alarm")} for a in d["items"][:10]
                          if isinstance(a, dict)]
    return item


def _fitted(item: dict[str, Any]) -> str:
    """The step as JSON within its bound: fewer items of its longest list (rows, records, findings: saying how many are
    shown), never cut in the middle."""
    item = dict(item)

    def size(v: Any) -> int:
        return len(json.dumps(v, ensure_ascii=False, default=str))

    while size(item) > STEP_CHARS and (lists := [k for k, v in item.items() if isinstance(v, list) and v]):
        k = max(lists, key=lambda x: size(item[x]))
        item[k] = item[k][:len(item[k]) * 3 // 4]
        item[f"{k}_shown"] = len(item[k])
    text = json.dumps(item, ensure_ascii=False, default=str)
    if len(text) > STEP_CHARS:  # one value alone is longer: its start, said to be cut
        known = {k: item[k] for k in ("step", "of_alarm", "alarm_step", "kind", "status") if k in item}
        text = json.dumps({**known, "cut": True, "text": text[:STEP_CHARS // 2]}, ensure_ascii=False)
    return text


def _part(value: dict[str, Any], limit: int) -> str:
    """A part of the message within its limit; the checker is told when it does not have all of it."""
    text = json.dumps(value, ensure_ascii=False, default=str)
    return text if len(text) <= limit else text[:limit] + CUT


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
        "links": [{"incident": a.get("ref") or a.get("title"), "why": a.get("reason") or a.get("role"), "steps": a["steps"]}
                  for a in (verdict.get("chain") or {}).get("alarms") or [] if a.get("steps")],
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
    # The longest last: the analysis, if anything, is cut, never the comment that goes to the source.
    shown = {**{k: verdict.get(k) for k in ("outcome", "category", "severity", "summary")},
             "comment": (verdict.get("source_update") or {}).get("comment"),
             **{k: verdict.get(k) for k in ("events", "analysis")}}
    shown["outcome"] = shown["outcome"] or UNDETERMINED
    given = {k: alarm_context[k] for k in GIVEN if alarm_context.get(k)}
    others = ("\n\nOTHER ALARMS (known to the investigation from the start):\n"
              + json.dumps(given, ensure_ascii=False, default=str)[:CONTEXT_CHARS]) if given else ""
    alarm = _part(main, min(MAIN_CHARS[1], max(MAIN_CHARS[0], window // 2)))
    said, classified = parts(verdict), classification(triage)
    # What the checker reads more of the verdict, and of a long original event, comes out of the steps' room, so that the
    # request does not grow.
    budget = max(low // 2, budget - len(said) - len(classified) - max(0, len(alarm) - MAIN_CHARS[0]))
    return [{"role": "system", "content": prompts.render("verdict_check", {"language": language})},
            {"role": "user", "content": "MAIN ALARM:\n" + alarm + others
             + "\n\nVERDICT:\n" + _part(shown, VERDICT_CHARS)
             + "\n\nANSWERS, FINDINGS AND ACTIONS OF THE VERDICT:\n" + said
             + (f"\n\nCLASSIFICATION (as the analyst reads it):\n{classified}" if classified else "")
             + "\n\nEVIDENCE:\n" + evidence(steps, raw_logs, cited(verdict), budget, rows)}]


def judge_issues(args: dict[str, Any] | None, finished: bool = True) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Level 2: the checker's report as issues, the important ones and the minor ones. A statement that the checker,
    having given its reason, finds shown by the data is no issue. `finished`: the guardrail `finished_verdict` is on."""
    args = args or {}
    issues: list[dict[str, Any]] = []
    important: list[dict[str, Any]] = []
    minor: list[dict[str, Any]] = []
    if args.get("about_main_alarm") is False:
        note = str(args.get("main_alarm_note") or "").strip()
        issues.append({"level": 2, "code": "not_main_alarm", "text": note[:400]})
    if finished and args.get("finished") is False:
        note = verdict_text.text(args.get("finished_note"), 400)
        issues.append({"level": 2, "code": "unfinished", "text": note})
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


def unfinished(check: dict[str, Any]) -> bool:
    """The checker found that the verdict is no final one: a note on work in progress."""
    return any(i["code"] == "unfinished" for i in check["issues"])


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


def without_links(check: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The check without the links not shown, and these: they are taken out of the verdict, so they flag it no more."""
    untied = [i for i in check["issues"] if i["code"] == "link_not_shown"]
    issues = [i for i in check["issues"] if i["code"] != "link_not_shown"]
    return {**check, "issues": issues, "status": "issues" if issues else "ok"}, untied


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
        elif i["code"] == "link_not_shown":
            lines.append(f"- The link with {i['ref']} is not shown by the steps it cites: {i.get('text', '')} Cite in `chain` "
                         "the step that ties it, or put it in `left_out` and take it out of the texts.")
        elif i["code"] == "queries_waiting":
            lines.append("- None of this run's queries has run (they wait for an analyst): say so, and conclude nothing "
                         "from them.")
        elif i["code"] == "not_main_alarm":
            lines.append(f"- The verdict does not assess the main alarm. {i.get('text', '')}".rstrip())
        elif i["code"] == "unfinished":
            lines.append("- It is not a final verdict: it says that the work goes on. Conclude with what the steps show. "
                         f"{i.get('text', '')}".rstrip())
        elif i["code"] == "unexplored":
            lines.append(f"- Not looked for: {i.get('text', '')}")
        elif i["code"] == "wording":
            lines.append(f"- Not in the report's language, write it so: {i.get('text', '')}")
        else:
            lines.append(f"- Not supported by the steps: {i.get('text', '')}")
    return "\n".join(lines)
