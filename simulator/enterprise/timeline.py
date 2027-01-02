"""When things happen in a company: an attack at a time, and the legitimate activities that raise alarms in between.

Every activity depends only on the scenario, the company and its number, so that it is the same at every request and after
a restart. A person is not in two activities in the same days: what belongs together is known. Administrators and servers can
be, as in life."""

import uuid
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from simulator import engine, truth
from simulator.enterprise import attacks, everyday, intrusions, routines, workday
from simulator.enterprise.activity import Activity, H, M, Writer
from simulator.enterprise.directory import Company, Person, company
from simulator.enterprise.kinds import SENTINEL
from simulator.templates import Template

DAY = engine.DAY
WRITTEN = "written"
ATTACKS = attacks.ATTACKS | intrusions.ATTACKS
WHY = attacks.WHY | intrusions.WHY
FIRST_ATTACK, ATTACK_EVERY = 9 * H, 40 * H
APART = 2  # days between an everyday activity and any other of the same person, at least
EVERYDAY_FIRST = 5000  # their incidents have numbers of their own: the others keep theirs, already imported or not
LONGEST = 3  # days from the start of an activity to its last alarm, at most
CAST = 18  # the people of an activity at most: the first has the alarms, the others are only in the logs
HOURS = (*range(7, 17), *range(7, 17), *range(7, 17), 5, 6, 18, 19, 20, 22, 23)  # people work by day


SIEMS = {"sentinel": SENTINEL, "splunk": "Splunk Enterprise Security", "secops": "Google SecOps"}


def _raised_by(template: Template, source: engine.Source) -> Template:
    """What the SIEM itself detects has the name of the company's own SIEM."""
    return replace(template, products=tuple(SIEMS[source.type] if p == SENTINEL else p for p in template.products))


class Timeline(engine.Timeline):
    """The incidents of the companies of a scenario, from their activities; `background` is their everyday work."""

    def __init__(self, scenario: engine.Scenario, started_at: datetime):
        super().__init__(scenario, started_at)
        self._activities: dict[tuple[str, int], list[tuple[str, Activity]]] = {}
        self._seen: dict[tuple[str, int], set[str]] = {}  # the people with an alarm of a legitimate activity, by day
        self._everyday: dict[tuple[str, int], tuple[set[str], list[tuple[str, Activity]]]] = {}  # with who is in them
        self._work: dict[tuple[str, date], dict[str, list[dict[str, Any]]]] = {}

    def company(self, source: engine.Source) -> Company:
        return company(self.scenario.seed, self.scenario.organizations[source.organization])

    def _rng(self, *parts: object) -> Any:
        return engine._rng(self.scenario.seed, *parts)  # noqa: SLF001

    def _write(self, source: engine.Source, key: str, kind: str, start: datetime, people: list[Person]) -> tuple[str, Activity]:
        """`key`: of the activity, always the same."""
        co, rng = self.company(source), self._rng(source.key, key)
        if kind in ATTACKS:
            write, expected, why = ATTACKS[kind], truth.MALICIOUS, WHY[kind]
        else:
            write, _, expected, why = (routines.ROUTINES | everyday.EVERYDAY)[kind]
        w = Writer(co, rng, kind, expected, why)
        write(w, start, co, people)
        return key, w.activity

    def _victims(self, source: engine.Source) -> list[Person]:
        """Everybody but the administrators, in the order the attacks reach them."""
        people = list(self.company(source).people[3:])
        self._rng(source.key, "victims").shuffle(people)
        return people

    def _day_of(self, source: engine.Source, day: int) -> list[tuple[str, Activity]]:
        """The activities that start on a day of the scenario."""
        if (source.key, day) in self._activities:
            return self._activities[source.key, day]
        begin, out = self.origin + day * DAY, []
        kinds, victims = self.scenario.organizations[source.organization].attacks, self._victims(source)
        number = 0
        busy: set[str] = set()
        while (at := self.origin + FIRST_ATTACK + number * ATTACK_EVERY) < begin + 3 * DAY:
            who = victims[number % len(victims)]
            if at >= begin - LONGEST * DAY:
                busy.add(who.user)
            if begin <= at < begin + DAY:
                out.append(self._write(source, f"attack:{number}", kinds[number % len(kinds)], at, [who]))
            number += 1
        out += self._routines(source, day, begin, victims, busy)
        self._activities[source.key, day] = out
        return out

    def _routines(
        self,
        source: engine.Source,
        day: int,
        begin: datetime,
        people: list[Person],
        busy: set[str],
    ) -> list[tuple[str, Activity]]:
        rng, out = self._rng(source.key, day, "routines"), []
        names = list(routines.ROUTINES)
        weights = [routines.ROUTINES[n][1] for n in names]
        most = round(source.incidents_per_day * 1.5)
        count = min(most, max(1, round(rng.gauss(source.incidents_per_day, source.incidents_per_day * 0.2))))
        today: set[str] = set()
        for before in range(max(0, day - LONGEST + 1), day):
            self._day_of(source, before)
            busy = busy | self._seen[source.key, before]
        seen = self._seen[source.key, day] = set()
        # Each day takes the next ones of the list, from its end: the attacks take them from the beginning.
        turn = -1 - day * most
        for i in range(count):
            kind = rng.choices(names, weights=weights)[0]
            if kind in today and kind in routines.SCHEDULED:
                continue
            today.add(kind)
            start = begin
            if kind not in routines.SCHEDULED:
                start = begin.replace(minute=0, second=0, microsecond=0, hour=rng.choice(HOURS)) + rng.randrange(0, 60) * M
                start = start if start >= begin else start + DAY
            while people[turn % len(people)].user in busy:
                turn -= 1
            first = people[turn % len(people)]
            busy.add(first.user)
            if kind not in routines.IMPERSONAL:
                seen.add(first.user)
            others = [p for p in people if p is not first]
            rng.shuffle(others)
            out.append(self._write(source, f"routine:{day}:{i}", kind, start, [first, *others[: CAST - 1]]))
        return out

    def _everyday_of(self, source: engine.Source, day: int) -> tuple[set[str], list[tuple[str, Activity]]]:
        """The false positives and the benign activities of a day, with who is in them. Drawn apart from the others, which
        are the same with them or without."""
        if (source.key, day) in self._everyday:
            return self._everyday[source.key, day]
        rng, begin = self._rng(source.key, day, "everyday"), self.origin + day * DAY
        busy: set[str] = set()
        for near in range(max(0, day - APART), day + APART + 1):
            self._day_of(source, near)
            busy |= self._seen[source.key, near]
            if near < day:
                busy |= self._everyday_of(source, near)[0]
        people = self._victims(source)
        busy |= self._attacked(people, begin - LONGEST * DAY, begin + (APART + 1) * DAY)
        free = [p for p in people if p.user not in busy]
        rng.shuffle(free)
        kinds, weights = list(everyday.EVERYDAY), [x[1] for x in everyday.EVERYDAY.values()]
        who_is_in, out = set(), []
        for i in range(min(rng.choice((1, 1, 2, 2, 3)), len(free))):
            start = begin.replace(minute=0, second=0, microsecond=0, hour=rng.choice(range(8, 17))) + rng.randrange(0, 60) * M
            start = start if start >= begin else start + DAY
            others = [p for p in people if p is not free[i]]
            rng.shuffle(others)
            who_is_in.add(free[i].user)
            kind = rng.choices(kinds, weights=weights)[0]
            out.append(self._write(source, f"everyday:{day}:{i}", kind, start, [free[i], *others[: CAST - 1]]))
        self._everyday[source.key, day] = who_is_in, out
        return who_is_in, out

    def _attacked(self, victims: list[Person], since: datetime, until: datetime) -> set[str]:
        """Who the attacks that start in a period reach first."""
        out, number = set(), 0
        while (at := self.origin + FIRST_ATTACK + number * ATTACK_EVERY) < until:
            if at >= since:
                out.add(victims[number % len(victims)].user)
            number += 1
        return out

    def _day(self, source: engine.Source, day: int) -> list[engine.Incident]:
        key = (source.key, day)
        if key in self._days:
            return self._days[key]
        if day > 0:
            self._day(source, day - 1)  # numbering follows the days in order
        begin, out = self.origin + day * DAY, []
        found = [
            (alarm, n, name, activity)
            for d in range(max(0, day - LONGEST), day + 1)
            for name, activity in (*self._day_of(source, d), *self._everyday_of(source, d)[1])
            for n, alarm in enumerate(activity.alarms)
            if begin <= alarm.at < begin + DAY
        ]
        for alarm, n, name, activity in sorted(found, key=lambda x: (x[0].at, x[2])):
            own = activity.kind in everyday.EVERYDAY
            counter = f"{source.key}:everyday" if own else source.key
            number = self._numbers[counter] = self._numbers.get(counter, EVERYDAY_FIRST if own else 1000) + 1
            inc = engine.Incident(
                name=str(uuid.uuid5(uuid.NAMESPACE_URL, f"nexum-sim:{self.scenario.name}:{source.key}:{name}:{n}")),
                number=number,
                source=source.key,
                template=_raised_by(alarm.template, source),
                created=alarm.at,
                severity=alarm.severity,
                values=alarm.values,
                entities=engine._entities(alarm.template, alarm.values),  # noqa: SLF001
                expected=activity.expected,
                rows=lambda _t, _v, rows=alarm.rows: rows,
                kind=activity.kind,
                activity=activity.kind if activity.kind in routines.IMPERSONAL else name,
                why=activity.why,
            )
            if self._rng(inc.name, "source").random() < 0.3:  # somebody looks at it in the source
                inc.changes.append((alarm.at + timedelta(minutes=25), {"status": "Active"}))
            out.append(inc)
        self._days[key] = out
        return out

    def background(self, source_key: str, since: datetime, now: datetime) -> dict[str, list[dict[str, Any]]]:
        source = self.scenario.sources[source_key]
        out: dict[str, list[dict[str, Any]]] = defaultdict(list)
        day, last = since.astimezone(UTC).date(), now.astimezone(UTC).date()
        for key in [k for k in self._work if k[0] == source_key and k[1] < day]:
            del self._work[key]  # out of the logs for good
        while day <= last:
            if (source_key, day) not in self._work:
                self._work[source_key, day] = workday.rows(self.scenario.seed, self.company(source), day)
            for table, rows in self._work[source_key, day].items():
                out[table] += rows
            day += DAY
        return out


def of(scenario: engine.Scenario, started_at: datetime) -> engine.Timeline:
    """The timeline of a scenario: of its activities, or of alarms drawn one by one."""
    return (Timeline if scenario.activities == WRITTEN else engine.Timeline)(scenario, started_at)
