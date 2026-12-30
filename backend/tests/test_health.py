"""What check.sh asks: the answers it turns into OK, WARN and FAIL."""

import pathlib
import re

from app.core import crypto
from app.core.config import get_settings
from app.core.heartbeat import beat
from app.core.redis import get_redis
from app.services import health
from tests.conftest import make_user, owner_conn

ROOT = pathlib.Path(__file__).resolve().parents[2]


async def _found() -> dict[str, str]:
    return {what: state for state, what in await health.results()}


async def test_health_of_a_new_installation(client):
    found = await _found()
    assert found[f"version {get_settings().version}"] == "ok"
    assert found[f"database at migration {health.head()}"] == "ok"
    assert [s for w, s in found.items() if w.startswith("no super admin yet")] == ["warn"]
    assert [s for w, s in found.items() if w.startswith("no worker")] == ["fail"]
    assert await health.command() == 1


async def test_a_working_installation(client):
    make_user("root@nexum.test", "super_admin")
    for service in ("worker", "scheduler"):
        await beat(get_redis(), service, "one")
    assert set((await _found()).values()) == {"ok"}
    assert await health.command() == 0
    # Restored with another .env: said at once, not when the first source fails.
    with owner_conn() as c:
        c.execute("UPDATE users SET totp_secret_enc = 'gAAAAABnot-with-this-key'")
    assert [w for w, s in (await _found()).items() if s == "fail"] == [
        "NEXUM_SECRET_KEY does not open the stored credentials: it is not the key they were saved with"]
    with owner_conn() as c:
        c.execute("UPDATE users SET totp_secret_enc = %s", (crypto.encrypt("ABC"),))
    assert await health.command() == 0


def test_the_scripts_find_the_version_and_the_migrations():
    """check.sh and restore.sh read them from the sources, without a container."""
    version = re.search(r'version: str = "([^"]+)"', (ROOT / "backend/app/core/config.py").read_text())
    assert version and version[1] == get_settings().version
    found = [m[1] for f in (ROOT / "backend/migrations/versions").glob("*.py")
             if (m := re.search(r"""^revision[^=]*= *["']([^"']+)["']""", f.read_text(), re.M))]
    assert health.head() in found and len(found) == len(set(found))
