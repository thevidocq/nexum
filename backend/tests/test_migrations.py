"""The migrated database is the one the models describe."""

import pathlib

from alembic import command
from alembic.config import Config

BACKEND = pathlib.Path(__file__).resolve().parents[1]


def test_the_models_match_the_migrated_database():
    """Raises with the differences: a model changed without its migration, or a constraint named otherwise."""
    config = Config(str(BACKEND / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND / "migrations"))
    command.check(config)
