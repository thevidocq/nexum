"""Time zone and clock of a user: chosen in the account, for that user only."""

from tests.conftest import make_tenant, make_user, sign_in

H = {"X-Nexum-Client": "web"}


async def test_user_chooses_time_zone_and_clock(client):
    tid = make_tenant("Acme")
    make_user("ana@acme.test", "analyst", tid, mfa_required=False)
    make_user("leo@acme.test", "analyst", tid, mfa_required=False)

    async def mine() -> tuple[str, str]:
        me = (await client.get("/api/v1/auth/me")).json()
        return me["time_zone"], me["hour_format"]

    await sign_in(client, "ana@acme.test")
    assert await mine() == ("auto", "24h")
    for zone in ("America/New_York", "Asia/Calcutta", "UTC"):  # a browser may still send an old name
        assert (await client.patch("/api/v1/account", json={"time_zone": zone}, headers=H)).status_code == 204
    assert (await client.patch("/api/v1/account", json={"hour_format": "12h"}, headers=H)).status_code == 204
    assert await mine() == ("UTC", "12h")
    assert (await client.patch("/api/v1/account", json={"time_zone": "Mars/Olympus"}, headers=H)).status_code == 422
    assert (await client.patch("/api/v1/account", json={"hour_format": "36h"}, headers=H)).status_code == 422
    assert (await client.patch("/api/v1/account", json={"time_zone": "auto"}, headers=H)).status_code == 204
    assert await mine() == ("auto", "12h")

    await sign_in(client, "leo@acme.test")
    assert await mine() == ("auto", "24h")
