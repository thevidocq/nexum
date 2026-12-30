"""What the documents list and the code decides: the tables, and the variables of the installation."""

import pathlib
import re

import app.models  # noqa: F401
from app.models.base import Base

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_design_lists_the_tables():
    section = (ROOT / "docs/DESIGN.md").read_text().split("## Data model (tables)", 1)[1].strip().split("\n", 1)[0]
    assert sorted(re.findall(r"`(\w+)`", section)) == sorted(Base.metadata.tables)


def test_the_variables_of_install_reach_the_containers_or_the_scripts():
    install = (ROOT / "INSTALL.md").read_text()
    documented = {n for line in install.splitlines() if line.startswith("| `NEXUM_")
                  for n in re.findall(r"`(NEXUM_\w+)`", line.split("|")[1])}
    compose, backup = (ROOT / "docker-compose.yml").read_text(), (ROOT / "backup.sh").read_text()
    assert documented and sorted(n for n in documented if "${" + n not in compose and f"setting {n})" not in backup) == []
