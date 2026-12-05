"""Apply database migrations (owner role), waiting for PostgreSQL to accept connections."""

import sys
import time

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.core.logging import configure_logging, emit, emit_error

WAIT_SECONDS = 60


def main() -> int:
    configure_logging("migrate")
    url = get_settings().migration_database_url
    deadline = time.monotonic() + WAIT_SECONDS
    while True:
        try:
            with create_engine(url).connect() as conn:
                conn.execute(text("SELECT 1"))
            break
        except OperationalError as exc:
            if time.monotonic() > deadline:
                emit_error("system.dependency.unavailable", exc, dependency="database")
                return 1
            time.sleep(2)
    cfg = Config("alembic.ini")
    command.upgrade(cfg, "head")
    with create_engine(url).connect() as conn:
        head = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    emit("system.migration.applied", revision=head)
    return 0


if __name__ == "__main__":
    sys.exit(main())
