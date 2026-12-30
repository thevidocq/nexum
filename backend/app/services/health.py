"""What `check.sh` asks after an installation, an upgrade or a restore: one result a line, `ok|…`, `warn|…` or `fail|…`."""

import re
import sys
from pathlib import Path

from redis.exceptions import RedisError
from sqlalchemy import func, select, text

from app.core import crypto
from app.core.config import get_settings
from app.core.db import session_scope
from app.core.heartbeat import alive
from app.core.redis import get_redis
from app.models import Connector, Integration, LlmProvider, User

Result = tuple[str, str]
MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations" / "versions"
REVISION = re.compile(r"""^revision[^=]*= *["']([^"']+)["']""", re.M)
PREVIOUS = re.compile(r"""^down_revision[^=]*= *["']([^"']+)["']""", re.M)


def head() -> str | None:
    """The latest migration this version has: the one no other follows. Read from the files, which run only inside Alembic."""
    found: dict[str, str | None] = {}
    for file in MIGRATIONS.glob("*.py"):
        source = file.read_text()
        if revision := REVISION.search(source):
            before = PREVIOUS.search(source)
            found[revision[1]] = before[1] if before else None
    last = [r for r in found if r not in found.values()]
    return last[0] if len(last) == 1 else None


async def _database() -> list[Result]:
    async with session_scope("platform") as db:
        revision = await db.scalar(text("SELECT version_num FROM alembic_version"))
        admins = await db.scalar(select(func.count(User.id)).where(User.tenant_id.is_(None), User.status == "active"))
        latest = head()
        out: list[Result] = [("ok", f"database at migration {revision}") if revision == latest else
                             ("fail", f"database at migration {revision}, this version needs {latest}")]
        out.append(("ok", "a super admin exists") if admins else
                   ("warn", "no super admin yet: docker compose exec api python -m app.cli create-admin"))
        out.append(await _secrets(db))
    return out


async def _secrets(db) -> Result:
    """Whether NEXUM_SECRET_KEY opens what is stored: after a restore with another .env it does not."""
    for column in SECRETS:
        value = await db.scalar(select(column).where(column.is_not(None)).limit(1))
        if value:
            try:
                crypto.decrypt(value)
            except crypto.SecretUnreadable:
                return "fail", "NEXUM_SECRET_KEY does not open the stored credentials: it is not the key they were saved with"
    return "ok", "the stored credentials can be read"


SECRETS = (User.totp_secret_enc, Connector.secrets_enc, Integration.secrets_enc, LlmProvider.api_key_enc)


async def _services() -> list[Result]:
    version = get_settings().version
    try:
        found = await alive(get_redis())
    except (RedisError, OSError) as exc:
        return [("fail", f"Redis does not answer ({type(exc).__name__})")]
    out: list[Result] = [("ok", "Redis answers")]
    for service in ("worker", "scheduler"):
        versions = {x["version"] for x in found if x["service"] == service}
        if not versions:
            out.append(("fail", f"no {service} has reported in the last 45 seconds"))
        elif versions != {version}:
            out.append(("fail", f"{service} of another version is running: {', '.join(sorted(versions))}"))
        else:
            out.append(("ok", f"{service} is working"))
    return out


async def results() -> list[Result]:
    out: list[Result] = [("ok", f"version {get_settings().version}")]
    try:
        out += await _database()
    except Exception as exc:  # noqa: BLE001 - any failure is the answer
        return [*out, ("fail", f"the database cannot be read ({type(exc).__name__})")]
    return out + await _services()


async def command() -> int:
    found = await results()
    sys.stdout.write("".join(f"{state}|{what}\n" for state, what in found))
    return int(any(state == "fail" for state, _ in found))
