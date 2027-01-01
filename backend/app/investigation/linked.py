"""The other alarms a verdict can link to its own: those Nexum offers from the start (app.cases.chains) and those the
agent finds while it investigates. The model names each by a key (ALARM-1, ALARM-2, …) that means nothing outside the
investigation, so in every text the key gives way to the incident's number."""

import re
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.cases.chains import KEY
from app.domain.alarm_states import OPEN_STATES
from app.investigation import verdict_text
from app.models import Alarm

REASON_CHARS = 300
SENTENCES = re.compile(r"(?<=[.;!?])\s+|\n+")
JOINING = re.compile(r"[\s,;]*(?:\b(?:and|e|ed)\b)?[\s,;]*$", re.IGNORECASE)
KEYS = re.compile(rf"\b{KEY}(\d+)\b", re.IGNORECASE)


# What a short number comes after when it is an incident's ("incident 12", "incidenti n. 11, 12 e 13", "case number 12"):
# "12 failed logons", "at 12:30", "in this case 12 hosts" and "10.0.7.1" name none.
_OPEN = r"[\s(\[*_:]{0,4}#?"
_CLOSE = r"[)\]*_]{0,3}(?:\s?\([^()\n]{0,80}\))?"  # and its title in brackets
_NUMBER = r"(?:n|no|nr|num|number|numero|id)\b[.°:]?"
_JOIN = r"(?:,\s?(?:and|e|ed|or|o)\b|[,;/&–-]|\b(?:and|e|ed|or|o|to|al)\b)(?:\s?\b(?:il|the)\b)?"
CALLED = (rf"(?:\b(?:(?:incident|alarm|allarm|alert|offense|notable|ticket)\w*(?:\s(?:from|dal))?{_OPEN}(?:{_NUMBER}{_OPEN})?|"
          rf"(?:cases?|cas[oi])\s+{_NUMBER}{_OPEN})(?:\d{{1,12}}{_CLOSE}\s?{_JOIN}{_OPEN}){{0,30}})")
LONG = 4  # digits: a number this long, alone, is the incident's
_AFTER = r"(?![\w%-]|[.,:]\d|/\d{1,3}(?!\d))"
_ALONE = r"(?<![\w.,#-])(?<!\d:)(?<!\b\d/)(?<!\b\d\d/)"  # not of a time, a date, a decimal


def find_incident(text: str, name: str) -> re.Match | None:
    """Where the text names an incident (group `at`): its number with # (or as the source writes it) or its key; without #, a
    long number alone, or a short one said to be an incident's."""
    number = name.lstrip("#")
    if not number.isdigit():
        return re.search(rf"(?<!\w)(?P<at>#?{re.escape(number)})(?!\w)", text, re.IGNORECASE)
    if found := re.search(rf"(?<!\w)(?P<at>#{number})(?!\w)", text):
        return found
    if len(number) >= LONG and (found := re.search(rf"{_ALONE}(?P<at>{number}){_AFTER}", text)):
        return found
    return re.search(rf"{CALLED}(?P<at>{number}){_AFTER}", text, re.IGNORECASE)


def names_incident(text: str, name: str) -> bool:
    return find_incident(text, name) is not None


def is_incident(item: str, name: str) -> bool:
    """Whether an item of a list of incidents is this one: there its number needs nothing else ("12", "#12 (title)")."""
    return bool(re.search(rf"(?<!\w){re.escape(name.lstrip('#'))}(?!\w)", item, re.IGNORECASE))


class LinkedAlarms:
    def __init__(self, offered: list[dict[str, Any]], allowed: bool, confirmed: list[dict[str, Any]] | None = None,
                 own: str | None = None):
        self.offered = offered
        self.confirmed = confirmed or []  # already confirmed in the alarm's case: related, without a key
        self.own = own  # the number and title of the alarm investigated
        self.allowed = allowed  # grouping into cases is on for the organization: alarms out of the case can be linked
        self.found: list[dict[str, Any]] = []
        self.needs_proof = False  # guardrail `proven_links`: a link cites a step that holds data, or it is not one
        self.data: set[int] = set()  # the steps of the investigation that hold data
        self.cited: dict[str, list[int]] = {}  # by alarm: the steps last cited, for a verdict given again without them

    @property
    def by_key(self) -> dict[str, dict[str, Any]]:
        return {c["key"]: c for c in [*self.offered, *self.found]}

    async def add(self, db: AsyncSession, alarms: list[dict[str, Any]]) -> dict[str, str]:
        """The keys of the alarms a correlation found, by their id: open ones, not repetitions of another."""
        if not self.allowed or not alarms:
            return {}
        known = {c["alarm_id"]: c["key"] for c in self.by_key.values()}
        new = [a for a in alarms if a["id"] not in known]
        linkable = {str(i) for i in (await db.scalars(select(Alarm.id).where(
            Alarm.id.in_([uuid.UUID(a["id"]) for a in new]), Alarm.duplicate_of.is_(None),
            Alarm.state.in_(OPEN_STATES)))).all()} if new else set()
        for a in new:
            if a["id"] in linkable:
                key = f"{KEY}{len(self.offered) + len(self.found) + 1}"
                self.found.append({"key": key, "alarm_id": a["id"], "ref": a["reference"], "title": a["title"]})
                known[a["id"]] = key
        return {a["id"]: known[a["id"]] for a in alarms if a["id"] in known}

    def chain(self, given: Any) -> dict[str, Any] | None:
        """The alarms the model linked, by their keys (unknown keys are dropped)."""
        by_key = self.by_key
        if not by_key:
            return None
        offered = [c["alarm_id"] for c in self.offered]
        if not isinstance(given, dict):  # no assessment: nothing is taken out, but the candidates were seen
            return {"role": None, "alarms": [], "assessed": [], "offered": offered} if offered else None
        alarms, unproven, seen = [], [], set()
        listed = given.get("alarms")
        for x in listed if isinstance(listed, list) else []:  # the schema is not enforced by every provider
            c = by_key.get(str(x.get("key", "")).strip().upper()) if isinstance(x, dict) else None
            if c is None or c["key"] in seen:
                continue
            seen.add(c["key"])
            steps = self._steps(c["alarm_id"], x.get("steps"))
            (alarms if steps or not self.needs_proof else unproven).append({
                "alarm_id": c["alarm_id"], "ref": c["ref"], "title": c["title"],
                "role": verdict_text.text(self.named(x.get("role")), 500), "reason": self._reason(x), "steps": steps})
        # Every candidate offered was assessed: at approval, a case alarm to verify that is not linked is taken out.
        # One found meanwhile counts when it is linked. One whose link has no proof was given, and is not decided.
        given_ids = [*offered, *(a["alarm_id"] for a in [*alarms, *unproven] if a["alarm_id"] not in offered)]
        open_ids = {a["alarm_id"] for a in unproven}
        assessed = [x for x in given_ids if x not in open_ids]
        return {"role": verdict_text.text(self.named(given.get("role")), 500) or None, "alarms": alarms, "assessed": assessed,
                "offered": given_ids, "left_out": self._left_out(given, seen), "unproven": unproven}

    def _steps(self, alarm_id: str, given: Any) -> list[int]:
        """The steps cited for a link that hold data: a step refused, failed or empty ties nothing."""
        steps = sorted({s for s in given if isinstance(s, int) and s in self.data}) if isinstance(given, list) else []
        if steps:
            self.cited[alarm_id] = steps
        return steps or self.cited.get(alarm_id, [])

    def untraced(self, given: Any) -> list[str]:
        """The alarms linked with no step that ties them, by key."""
        chain = self.chain(given) if isinstance(given, dict) else None
        keys = {c["alarm_id"]: k for k, c in self.by_key.items()}
        return [f"{keys[a['alarm_id']]} ({a['ref'] or a['title']})" for a in (chain or {}).get("unproven", [])]

    def not_shown(self, chain: dict[str, Any] | None, reported: Any) -> list[dict[str, Any]]:
        """The links the checker says their steps do not show, each with why."""
        out: dict[str, dict[str, Any]] = {}
        for x in reported if isinstance(reported, list) else []:  # the schema is not enforced by every provider
            said = str(x.get("incident") or "").strip() if isinstance(x, dict) else ""
            for a in (chain or {}).get("alarms", []) if said else []:
                if is_incident(said, a["ref"] or a["title"]):
                    out.setdefault(a["alarm_id"], {"alarm_id": a["alarm_id"], "ref": a["ref"] or a["title"],
                                                   "text": verdict_text.text(x.get("reason"), REASON_CHARS)})
        return list(out.values())

    def _reason(self, x: dict[str, Any]) -> str | None:
        return verdict_text.text(self.named(str(x.get("reason") or "")), REASON_CHARS) or None

    def _left_out(self, given: dict[str, Any], linked: set[str]) -> list[dict[str, Any]]:
        """Why each alarm assessed and not linked is not part of the attack, for those the model says."""
        by_key, out, listed = self.by_key, {}, given.get("left_out")
        for x in listed if isinstance(listed, list) else []:
            c = by_key.get(str(x.get("key", "")).strip().upper()) if isinstance(x, dict) else None
            if c is not None and c["key"] not in linked and (reason := self._reason(x)):
                out.setdefault(c["key"], {"alarm_id": c["alarm_id"], "reason": reason})
        return list(out.values())

    def explained(self, chain: dict[str, Any] | None, comment: str, analyses: list[dict[str, Any]]) -> dict[str, Any] | None:
        """The chain, where every alarm of the case taken out has a reason: when the model still gave none (it is asked
        once), that of the investigation that found it to be something else, else what the comment says of it alone."""
        if chain is None or "left_out" not in chain:
            return chain
        before = {a["ref"]: a["unlike"][0]["reason"] for a in analyses if a.get("ref") and a.get("unlike")}
        linked = [a["ref"] for a in chain["alarms"] if a["ref"]]
        told = {a["alarm_id"] for a in [*chain["alarms"], *chain["left_out"], *chain["unproven"]]}
        more = []
        for c in self.offered:
            if c["alarm_id"] in told or not c.get("in_this_case") or not c["ref"]:
                continue
            said = next((x for x in SENTENCES.split(comment) if names_incident(x, c["ref"])
                         and not any(names_incident(x, r) for r in linked)), "")
            if reason := (before.get(c["ref"]) or self._about(c["ref"], said))[:REASON_CHARS]:
                more.append({"alarm_id": c["alarm_id"], "reason": reason})
        return {**chain, "left_out": [*chain["left_out"], *more]}

    def _about(self, ref: str, sentence: str) -> str:
        """Of a sentence that goes through several alarms, the piece about this one; the whole of it when it says the same
        of all of them."""
        whole = sentence.strip(" -*\n")
        others = [c["ref"] for c in self.offered if c["ref"] and c["ref"] != ref and names_incident(whole, c["ref"])]
        here = find_incident(whole, ref)
        if here is None or not others:
            return whole
        piece = whole[here.start("at"):]
        ends = [m.start() for o in others if (m := find_incident(piece, o)) and m.start() > 0]
        piece = JOINING.sub("", piece[:min(ends, default=len(piece))])
        return piece if len(piece.split()) > 2 else whole

    def unexplained(self, given: Any) -> list[str]:
        """The alarms of the case that the verdict neither links nor says why not: they would leave it with no reason."""
        chain = self.chain(given) if isinstance(given, dict) else None
        if chain is None:
            return []
        told = {a["alarm_id"] for a in [*chain["alarms"], *chain["left_out"], *chain["unproven"]]}
        return [f"{c['key']} ({c['ref'] or c['title']})" for c in self.offered
                if c.get("in_this_case") and c["alarm_id"] not in told]

    def raising(self, severity: Any, given: Any) -> tuple[list[dict[str, Any]], list[str]]:
        """The related incidents that raise the severity: those the verdict says, and those linked that its reason names.
        Then what it gave that is not related: neither linked by the verdict nor confirmed in the alarm's case."""
        severity = severity if isinstance(severity, dict) else {}
        listed, reason = severity.get("incidents"), str(severity.get("reason") or "")
        said = [str(x).strip() for x in listed if str(x).strip()] if isinstance(listed, list) else []
        keys = {c["alarm_id"]: k for k, c in self.by_key.items()}
        related = {a["alarm_id"]: a for a in [*(self.chain(given) or {}).get("alarms", []), *self.confirmed]}
        found, known = [], set()
        for alarm_id, a in related.items():
            names = [n for n in (keys.get(alarm_id), a["ref"] or a["title"]) if n]
            hits = {x for x in said if any(is_incident(x, n) for n in names)}
            known |= hits
            if hits or any(names_incident(reason, n) for n in names):
                found.append({"alarm_id": alarm_id, "ref": a["ref"], "title": a["title"]})
        return found, [x for x in said if x not in known]

    def named(self, value: Any) -> Any:
        """Every text with the incident's number (its title, for an alarm without one) in place of the key. Only the
        keys of this investigation: anything else stays."""
        if isinstance(value, dict):
            return {k: v if k == "chain" else self.named(v) for k, v in value.items()}
        if isinstance(value, list):
            return [self.named(v) for v in value]
        if not isinstance(value, str) or not KEYS.search(value):
            return value
        for key, c in self.by_key.items():
            name = c["ref"] or f"“{c['title']}”"
            k, n = re.escape(key), re.escape(name)
            # A key beside its own number is one name, not two.
            value = re.sub(rf"\b{k}\b\s*[(\[]\s*{n}\s*[)\]]|{n}\s*[(\[]\s*{k}\s*[)\]]|\b{k}\b", lambda _, name=name: name, value,
                           flags=re.IGNORECASE)
        return value

    def not_named(self, comment: str, given: Any) -> list[str]:
        """The incidents the comment does not name, with their titles: those the verdict links and, as the comment goes to
        each of them, the one investigated."""
        linked = (self.chain(given) or {}).get("alarms", [])
        own = [self.own] if linked and self.own and not names_incident(comment, self.own.split(" ", 1)[0]) else []
        return own + [f"{a['ref']} ({a['title']})" for a in linked if a["ref"] and not names_incident(comment, a["ref"])]


def without(verdict: dict[str, Any], untied: list[dict[str, Any]]) -> None:
    """The verdict where the links the checker found not shown are no longer links: an analyst decides on those alarms, and
    they do not raise the severity."""
    why = {x["alarm_id"]: x["text"] for x in untied}
    chain = verdict.get("chain")
    if not chain or not why:
        return
    moved = [{**a, "why": why[a["alarm_id"]]} for a in chain["alarms"] if a["alarm_id"] in why]
    verdict["chain"] = {**chain, "alarms": [a for a in chain["alarms"] if a["alarm_id"] not in why],
                        "assessed": [x for x in chain["assessed"] if x not in why],
                        "unproven": [*chain.get("unproven", []), *moved]}
    if severity := verdict.get("severity"):
        verdict["severity"] = {**severity, "incidents": [x for x in severity["incidents"] if x["alarm_id"] not in why]}
