"""The running scenario: name and start time, persisted so a restart serves the same timeline."""

import json
import os
from datetime import datetime
from pathlib import Path

from simulator import engine, evaluation
from simulator.enterprise import timeline

STATE_FILE = Path(os.environ.get("NEXUM_SIMULATOR_STATE", "/data/state.json"))
_timeline: engine.Timeline | None = None


def running() -> engine.Timeline | None:
    return _timeline


def serving(source: str) -> engine.Timeline | None:
    """The timeline a source belongs to: an evaluation's own, or the running scenario's."""
    return evaluation.timeline(source) or _timeline


def start(name: str, started_at: datetime | None = None) -> engine.Timeline:
    global _timeline
    scenario = engine.load(name)
    _timeline = timeline.of(scenario, started_at or engine.now())
    STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"scenario": name, "started_at": _timeline.started_at.isoformat()}))
    tmp.replace(STATE_FILE)
    return _timeline


def stop() -> None:
    global _timeline
    _timeline = None
    STATE_FILE.unlink(missing_ok=True)
    from simulator import writes  # writes belong to the scenario that is stopping
    writes.reset()


def restore() -> None:
    """At startup: resume the scenario that was running before a restart."""
    if STATE_FILE.exists():
        data = json.loads(STATE_FILE.read_text())
        start(data["scenario"], datetime.fromisoformat(data["started_at"]))
