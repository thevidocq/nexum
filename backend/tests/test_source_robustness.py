"""What a source may answer in practice: records of an odd shape, characters the database cannot keep, a write whose
answer is lost. None of them stops the import, and a comment is written once."""

import json

import httpx
import pytest
from connectors.secops import cases
from connectors.splunk import notables

from app.connectors.base import InvalidRecord
from app.ingestion import runner
from tests.conftest import make_connector, make_organization, make_tenant, owner_conn
from tests.sentinel_fake import FakeAzure, incident


def q(sql, *args):
    with owner_conn() as c:
        return c.execute(sql, args).fetchall()


@pytest.mark.parametrize("field,value,quarantined", [
    ("title", 5, True), ("additionalData", ["x"], True), ("createdTimeUtc", 5, True), ("lastModifiedTimeUtc", 5, True),
    (None, "text", True), ("name", "n" * 300, True),
    ("title", "cmd\x00.exe", False), ("description", "half \ud800 pair", False), ("other", "\x00", False)])
async def test_one_odd_record_never_stops_the_import(field, value, quarantined):
    tid = make_tenant("SOC")
    cid = make_connector(tid, make_organization(tid, "Banca"))
    odd, good = incident("odd", 1, modified_ago=20), incident("good", 2, modified_ago=10, title="Another rule")
    if field is None:
        odd["properties"] = value
    elif field == "name":
        odd["name"] = value
    else:
        odd["properties"][field] = value
    fake = FakeAzure([])

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/incidents"):
            return httpx.Response(200, content=json.dumps({"value": [odd, good]}))
        return fake.handler(request)

    out = await runner.run_fetch(cid, job_id="t", transport=httpx.MockTransport(answer))
    assert out.status == ("partial" if quarantined else "succeeded"), out
    assert q("SELECT count(*) FROM alarms WHERE external_id = 'good'")[0][0] == 1
    assert q("SELECT count(*) FROM ingest_quarantine")[0][0] == (1 if quarantined else 0)


def test_times_no_calendar_has_are_an_invalid_record():
    for read, value in ((notables.ts, "1e300"), (notables.ts, "inf"), (cases.ms, "9" * 30)):
        with pytest.raises(InvalidRecord):
            read(value)
