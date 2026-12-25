"""The ticket list: filters and sorting behind the column names, and the colours of the statuses."""
import uuid

from sqlalchemy import select

from app.db.seed import DEFAULT_STATUSES
from app.models import User
from tests.conftest import TestSessionLocal, login_as

ADMIN = "superadmin@opsdesk-test.com"
CLIENT = "clienta@opsdesk-test.com"
JUNIOR = "junior@opsdesk-test.com"


async def _tickets(client, **params) -> list:
    res = await client.get("/tickets", params={"page_size": 200, **params})
    assert res.status_code == 200, res.text
    return res.json()["data"]


async def test_filter_and_sort_by_person(client):
    await login_as(client, ADMIN)
    project = next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == "EXTA")
    async with TestSessionLocal() as db:
        junior = (await db.execute(select(User).where(User.email == JUNIOR))).scalar_one()
    word = f"person{uuid.uuid4().hex[:8]}"
    for owner in (junior.id, None):
        body = {"project_id": project["id"], "subject": word, "original_description": "Who does it?", "severity": "low"}
        res = await client.post("/tickets", json={**body, "action_owner_id": str(owner)} if owner else body)
        assert res.status_code == 201, res.text

    mine = await _tickets(client, search=word, action_owner_id=str(junior.id))
    nobody = await _tickets(client, search=word, unassigned=True)
    assert [t["action_owner"]["id"] for t in mine] == [str(junior.id)] and [t["action_owner"] for t in nobody] == [None]
    ordered = await _tickets(client, search=word, sort_by="owner", sort_dir="asc")
    assert [bool(t["action_owner"]) for t in ordered] == [True, False]  # nobody comes last

    # Clients do not learn who works on a ticket, also not from the filter or the order
    await login_as(client, CLIENT)
    everything = [t["id"] for t in await _tickets(client, search=word)]
    assert len(everything) == 2
    for params in ({"action_owner_id": str(junior.id)}, {"unassigned": True}, {"sort_by": "owner"}):
        assert [t["id"] for t in await _tickets(client, search=word, **params)] == everything


def test_status_colours_follow_the_progress():
    for status in DEFAULT_STATUSES:
        expected = {"success", "neutral"} if status["is_closed"] else {"danger"} if status["name"] == "Open" else {"warning"}
        assert status["tone"] in expected, status["name"]
