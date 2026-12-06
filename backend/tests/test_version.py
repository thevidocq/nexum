"""The version is written in three places; they must name the same release."""

import json
import re
import tomllib
from pathlib import Path

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[2]


def _pep440(version: str) -> str:
    """0.3.0-alpha.2 -> 0.3.0a2 (the form Python packaging uses)."""
    return re.sub(r"-(alpha|beta|rc)\.?(\d+)$", lambda m: {"alpha": "a", "beta": "b", "rc": "rc"}[m[1]] + m[2], version)


def test_versions_agree():
    backend = tomllib.loads((ROOT / "backend" / "pyproject.toml").read_text())["project"]["version"]
    frontend = json.loads((ROOT / "frontend" / "package.json").read_text())["version"]
    app = Settings.model_fields["version"].default
    assert app == frontend
    assert _pep440(app) == backend
