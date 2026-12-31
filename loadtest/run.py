"""Twenty analysts at work: what they open and what their pages ask again by themselves (loadtest/README.md).

    python loadtest/run.py http://127.0.0.1:8000 --password ... [--analysts 20] [--seconds 120]

First each request alone, then all the analysts together. Prints the times by request, and fails when a request fails or
the queue or a detail page is over the target of docs/DESIGN.md (95% of them under 300 ms)."""

import argparse
import asyncio
import random
import statistics
import sys
import time
from collections import defaultdict

import httpx

TARGET_MS = 300
PAUSE = (2, 6)  # seconds an analyst reads before the next click
EXPECTED = {409}  # an alarm two analysts take at the same time: the second one is told
times: dict[str, list[float]] = defaultdict(list)
failed: dict[str, int] = defaultdict(int)


class Analyst:
    def __init__(self, base: str, n: int) -> None:
        self.n, self.http = n, httpx.AsyncClient(base_url=base, timeout=60, limits=httpx.Limits(keepalive_expiry=2),
                                            headers={"X-Nexum-Client": "web", "Origin": base})

    async def sign_in(self, password: str) -> None:
        r = await self.http.post("/api/v1/auth/login", json={"email": f"load-{self.n}@load.test", "password": password})
        if r.status_code != 200 or r.json()["step"] != "done":
            sys.exit(f"load-{self.n}@load.test cannot sign in: {r.status_code} {r.text[:200]}")

    async def ask(self, name: str, path: str, body: dict | None = None):
        start = time.perf_counter()
        r = await (self.http.get(path) if body is None else self.http.post(path, json=body))
        times[name].append((time.perf_counter() - start) * 1000)
        if r.status_code >= 400 and r.status_code not in EXPECTED:
            failed[f"{name}: {r.status_code} {r.text[:120]}"] += 1
            return None
        return r.json() if r.status_code < 300 and r.content else None

    async def shell(self) -> None:
        await asyncio.gather(self.ask("alarm counts", "/api/v1/alarms/counts"), self.ask("case counts", "/api/v1/cases/counts"))

    async def queue(self) -> list[dict]:
        view = random.choice(["open", "open", "awaiting", "all"])
        got = await asyncio.gather(
            self.ask(f"queue ({view})", f"/api/v1/alarms?view={view}&sort=-severity&limit=50"),
            self.ask("severity counts", f"/api/v1/alarms/severity-counts?view={view}"),
            self.ask("alarm trend", "/api/v1/alarms/trend"), self.shell())
        return (got[0] or {}).get("items", [])

    async def search(self) -> None:
        await self.ask("queue (search)", f"/api/v1/alarms?view=all&q=user{random.randrange(6000)}&limit=50")

    async def cases(self) -> list[dict]:
        got = await asyncio.gather(self.ask("cases (open)", "/api/v1/cases?view=open"),
                                   self.ask("case trend", "/api/v1/cases/trend"), self.shell())
        return got[0]["items"] if isinstance(got[0], dict) else got[0] or []

    async def alarm(self, alarm: dict) -> None:
        a = f"/api/v1/alarms/{alarm['id']}"
        await asyncio.gather(self.ask("alarm", a), self.ask("alarm investigations", f"{a}/investigations"))
        await self.ask("related alarms", f"{a}/related")
        await self.ask("alarm timeline", f"{a}/journal")

    async def case(self, case: dict) -> None:
        c = f"/api/v1/cases/{case['id']}"
        await asyncio.gather(self.ask("case", c), self.ask("case investigations", f"{c}/investigations"))
        await self.ask("case timeline", f"{c}/journal")

    async def work(self, alarm: dict) -> None:
        a = f"/api/v1/alarms/{alarm['id']}"
        if await self.ask("take", f"{a}/take", {}) is not None:
            await self.ask("note", f"{a}/journal", {"type": "note", "body": "Load test note"})

    async def shift(self, until: float) -> None:
        await asyncio.sleep(random.random() * 20)  # they do not all come in at the same second
        while time.monotonic() < until:
            for alarm in random.sample(rows := await self.queue(), min(2, len(rows))):
                await asyncio.sleep(random.uniform(*PAUSE))
                await self.alarm(alarm)
            if rows and random.random() < 0.3:
                await self.work(random.choice(rows[:5]))  # the first ones: the same for everybody
            if random.random() < 0.3:
                await self.search()
            for case in random.sample(found := await self.cases(), min(1, len(found))):
                await asyncio.sleep(random.uniform(*PAUSE))
                await self.case(case)
            await self.ask("system status", "/api/v1/status") if random.random() < 0.2 else None
            await asyncio.sleep(random.uniform(*PAUSE))


def report(title: str) -> bool:
    print(f"\n{title}\n{'request':<24}{'n':>6}{'half':>9}{'95%':>9}{'longest':>9}  ms")
    slow = False
    for name, ms in sorted(times.items(), key=lambda x: -statistics.median(x[1])):
        ms.sort()
        p95 = ms[min(len(ms) - 1, int(len(ms) * 0.95))]
        slow |= p95 > TARGET_MS
        print(f"{name:<24}{len(ms):>6}{statistics.median(ms):>9.0f}{p95:>9.0f}{ms[-1]:>9.0f}{'  over the target' if p95 > TARGET_MS else ''}")
    for what, n in failed.items():
        print(f"FAILED {n} times: {what}")
    return slow or bool(failed)


async def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("url")
    p.add_argument("--password", required=True)
    p.add_argument("--analysts", type=int, default=20)
    p.add_argument("--seconds", type=int, default=120)
    o = p.parse_args()
    random.seed(7)
    all_ = [Analyst(o.url, n + 1) for n in range(o.analysts)]
    for a in all_:
        await a.sign_in(o.password)
        await asyncio.sleep(0.2)
    first = all_[0]
    for _ in range(5):  # one request at a time
        for name, path in (("alarm counts", "/api/v1/alarms/counts"), ("case counts", "/api/v1/cases/counts"),
                           ("queue (open)", "/api/v1/alarms?view=open&sort=-severity&limit=50"),
                           ("queue (awaiting)", "/api/v1/alarms?view=awaiting&sort=-severity&limit=50"),
                           ("queue (all)", "/api/v1/alarms?view=all&sort=-severity&limit=50"),
                           ("alarm trend", "/api/v1/alarms/trend"), ("cases (all)", "/api/v1/cases?view=all"),
                           ("cases (open)", "/api/v1/cases?view=open"), ("case trend", "/api/v1/cases/trend"),
                           ("system status", "/api/v1/status")):
            await first.ask(name, path)
        await first.search()
    for alarm in ((await first.ask("queue (open)", "/api/v1/alarms?view=open&limit=50")) or {}).get("items", [])[:5]:
        await first.alarm(alarm)
    report("One request at a time")
    times.clear()
    start = time.monotonic()
    await asyncio.gather(*(a.shift(start + o.seconds) for a in all_))
    n = sum(map(len, times.values()))
    bad = report(f"{o.analysts} analysts for {o.seconds} s: {n} requests, {n / (time.monotonic() - start):.0f} a second")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
