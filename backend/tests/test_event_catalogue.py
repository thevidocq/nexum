"""The event catalogue in code and the Event reference in docs/LOGGING.md are identical, and code uses only catalogue names."""

import pathlib
import re

from app.core.events import EVENTS

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOC = ROOT / "docs" / "LOGGING.md"
APP = ROOT / "backend" / "app"


def documented_events() -> set[str]:
    text = DOC.read_text()
    section = text.split("## Event reference", 1)[1]
    names: set[str] = set()
    for line in section.splitlines():
        if not line.startswith("| `"):
            continue
        cell = line.split("|")[1]
        tokens = re.findall(r"`([^`]+)`", cell)
        base = None
        for tok in tokens:
            if tok.startswith("."):
                assert base, f"suffix without a full name: {line}"
                names.add(base.rsplit(".", 1)[0] + tok)
            else:
                base = tok
                names.add(tok)
    return names


def test_catalogue_matches_documentation():
    documented = documented_events()
    in_code = set(EVENTS)
    assert sorted(in_code - documented) == [], "events in code but not in docs/LOGGING.md"
    assert sorted(documented - in_code) == [], "events in docs/LOGGING.md but not in code"


def test_code_uses_only_catalogue_names():
    pattern = re.compile(
        r"""(?:emit|emit_error|audit\.record|open_problem|note|resolve)\([^"']*?["']([a-z_]+(?:\.[a-z_]+)+)["']""")
    used: set[str] = set()
    for path in APP.rglob("*.py"):
        used.update(pattern.findall(path.read_text()))
    unknown = sorted(n for n in used if n not in EVENTS and not n.startswith("app."))
    assert unknown == []
    assert "auth.login.succeeded" in used  # the pattern does find names


def test_every_event_is_written_somewhere():
    text = "\n".join(p.read_text() for d in ("backend/app", "simulator") for p in (ROOT / d).rglob("*.py")
                     if p != APP / "core" / "events.py")
    # Names built from a decision or a state: `tuning.proposal.{decision}`.
    built = {m.rstrip(".") for m in re.findall(r"""f["']([a-z_.]+\.)\{""", text)}
    unused = [n for n in EVENTS if n not in text and n.rsplit(".", 1)[0] not in built]
    assert unused == []
