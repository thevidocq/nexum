"""Every error the API can answer with has its text in both languages (the UI translates the code)."""

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
RAISED = re.compile(r'\b(?:Invalid|Conflict|NotFound|Forbidden|AppError|Unavailable|NotAuthenticated)\(\s*"([a-z0-9_]+)"')


def test_every_error_has_a_text_in_both_languages():
    codes = {c for p in (ROOT / "backend" / "app").rglob("*.py") for c in RAISED.findall(p.read_text())}
    assert len(codes) > 100  # the pattern does find them
    for language in ("en", "it"):
        texts = json.loads((ROOT / "frontend" / "src" / "i18n" / f"{language}.json").read_text())["errors"]
        assert sorted(codes - set(texts)) == [], language


def test_no_text_is_written_twice():
    """Two fixes that add the same key: the second hides the first, and nothing says so."""
    def once(pairs):
        keys = [k for k, _ in pairs]
        assert len(keys) == len(set(keys)), sorted({k for k in keys if keys.count(k) > 1})
        return dict(pairs)

    for language in ("en", "it"):
        json.loads((ROOT / "frontend" / "src" / "i18n" / f"{language}.json").read_text(), object_pairs_hook=once)
