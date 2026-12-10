"""What clients wrote to the emulated sources (incident comments and labels), persisted next to the scenario state.

The scenario's incidents are generated; writes are kept apart and applied on read, so a restart keeps them and
a new scenario starts clean.
"""

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from simulator import state

_lock = threading.Lock()
_data: dict[str, dict[str, Any]] | None = None  # "source/incident" -> {"labels", "comments", "modified"}


def _file() -> Path:
    return state.STATE_FILE.with_name("writes.json")


def _load() -> dict[str, dict[str, Any]]:
    global _data
    if _data is None:
        f = _file()
        _data = json.loads(f.read_text()) if f.exists() else {}
    return _data


def _save() -> None:
    f = _file()
    f.parent.mkdir(parents=True, exist_ok=True)
    tmp = f.with_suffix(".tmp")
    tmp.write_text(json.dumps(_data))
    tmp.replace(f)


def reset() -> None:
    global _data
    with _lock:
        _data = {}
        _file().unlink(missing_ok=True)


def of(source: str, name: str) -> dict[str, Any]:
    with _lock:
        return dict(_load().get(f"{source}/{name}") or {"labels": [], "comments": {}, "modified": None})


def set_labels(source: str, name: str, labels: list[str], now: datetime) -> None:
    with _lock:
        rec = _load().setdefault(f"{source}/{name}", {"labels": [], "comments": {}, "modified": None})
        rec["labels"], rec["modified"] = labels, now.isoformat()
        _save()


def set_closed(source: str, name: str, classification: str, comment: str | None, now: datetime) -> None:
    """A client closed the incident (status Closed, with a classification)."""
    with _lock:
        rec = _load().setdefault(f"{source}/{name}", {"labels": [], "comments": {}, "modified": None})
        rec["closed"] = {"classification": classification, "comment": comment}
        rec["modified"] = now.isoformat()
        _save()


def put_comment(source: str, name: str, comment_id: str, message: str, author: str, now: datetime) -> tuple[dict, bool]:
    """Create or replace a comment (the id is the client's: repeating the call is harmless). (comment, created)."""
    with _lock:
        rec = _load().setdefault(f"{source}/{name}", {"labels": [], "comments": {}, "modified": None})
        created = comment_id not in rec["comments"]
        old = rec["comments"].get(comment_id) or {"created": now.isoformat()}
        rec["comments"][comment_id] = {"message": message, "author": author, "created": old["created"]}
        rec["modified"] = now.isoformat()
        _save()
        return rec["comments"][comment_id], created
