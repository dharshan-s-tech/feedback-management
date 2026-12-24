"""SLA timers: who may set them, when they restart, and what counts as late."""
import datetime
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app import worker
from app.models import Ticket, WorkflowStatus
from tests.conftest import TestSessionLocal, login_as

ADMIN = "superadmin@opsdesk-test.com"
JUNIOR = "junior@opsdesk-test.com"
CLIENT = "clienta@opsdesk-test.com"


def _past(minutes: int = 5):
    return datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=minutes)


async def _project(client: AsyncClient, **extra):
    body = {"code": f"S{uuid.uuid4().hex[:6]}", "name": f"Sla {uuid.uuid4().hex[:6]}", "space_type": "external", **extra}
    res = await client.post("/projects", json=body)
    assert res.status_code == 201, res.text
    return res.json()["project"]["id"]


async def _raise(client: AsyncClient, project_id: str, **extra):
    body = {"project_id": project_id, "subject": "Slow page", "original_description": "It is slow", "severity": "high", **extra}
    return await client.post("/tickets", json=body)


async def _sla(client: AsyncClient, ticket_id: str):
    return (await client.get(f"/tickets/{ticket_id}")).json()["ticket"]["sla"]


async def _set(ticket_id: str, **values):
    async with TestSessionLocal() as db:
        await db.execute(update(Ticket).where(Ticket.id == uuid.UUID(ticket_id)).values(**values))
        await db.commit()


async def _statuses(client: AsyncClient):
    return {s["name"]: s["id"] for s in (await client.get("/statuses")).json()["data"]}


@pytest.mark.asyncio
async def test_project_timers_are_validated_and_can_be_removed(client: AsyncClient):
    await login_as(client, ADMIN)
    pid = await _project(client, sla_minutes={"high": 60})
    for bad in ({"high": 0}, {"high": 10**9}, {"urgent": 5}):
        assert (await client.patch(f"/projects/{pid}", json={"sla_minutes": bad})).status_code == 422
        assert (await client.patch(f"/projects/{pid}", json={"custom_settings": {"sla_minutes": bad}})).status_code == 422
    assert (await client.patch(f"/projects/{pid}", json={"sla_minutes": {"low": 30, "high": None}})).status_code == 200
    assert (await client.get(f"/projects/{pid}")).json()["project"]["sla_minutes"] == {"low": 30}
    # Other settings leave the timers alone
    assert (await client.patch(f"/projects/{pid}", json={"custom_settings": {"x": 1}})).status_code == 200
    assert (await client.get(f"/projects/{pid}")).json()["project"]["sla_minutes"] == {"low": 30}


@pytest.mark.asyncio
async def test_saving_a_ticket_does_not_restart_its_timer(client: AsyncClient):
    await login_as(client, ADMIN)
    pid = await _project(client, sla_minutes={"high": 60})
    tid = (await _raise(client, pid, sla_enabled=True)).json()["ticket"]["id"]
    before = (await _sla(client, tid))["due_at"]

    same = {"remarks": "Looked at it", "sla_enabled": True, "sla_minutes": 60}
    assert (await client.patch(f"/tickets/{tid}", json=same)).status_code == 200
    assert (await _sla(client, tid))["due_at"] == before

    assert (await client.patch(f"/tickets/{tid}", json={"sla_minutes": 90})).status_code == 200
    changed = await _sla(client, tid)
    assert changed["minutes"] == 90 and changed["due_at"] > before

    assert (await client.patch(f"/tickets/{tid}", json={"sla_enabled": False})).status_code == 200
    assert (await _sla(client, tid))["enabled"] is False


@pytest.mark.asyncio
async def test_ticket_released_in_time_stays_met_when_closed_later(client: AsyncClient, monkeypatch):
    await login_as(client, ADMIN)
    pid = await _project(client)
    status = await _statuses(client)
    tid = (await _raise(client, pid, sla_enabled=True, sla_minutes=60)).json()["ticket"]["id"]
    released = {"status_id": status["Released"], "remarks": "Done"}
    assert (await client.patch(f"/tickets/{tid}", json=released)).status_code == 200

    # Its time runs out afterwards, then the worker moves it from Released to Closed
    await _set(tid, sla_due_at=_past(), status_changed_at=_past(60 * 24 * 30))
    monkeypatch.setattr(worker, "AsyncSessionLocal", TestSessionLocal)
    assert await worker.auto_close_released_tickets({}) >= 1
    assert (await _sla(client, tid))["status"] == "met"

    # Reopened, it is overdue again; closing it now is late
    assert (await client.patch(f"/tickets/{tid}", json={"status_id": status["In Progress"]})).status_code == 200
    assert (await _sla(client, tid))["status"] == "breached"
    assert (await client.patch(f"/tickets/{tid}", json={"status_id": status["Closed"]})).status_code == 200
    assert (await _sla(client, tid))["status"] == "closed_breached"
    assert (await client.patch(f"/tickets/{tid}", json={"sla_minutes": 5})).status_code == 422


@pytest.mark.asyncio
async def test_timers_need_permission_and_stay_hidden_from_clients(client: AsyncClient):
    await login_as(client, ADMIN)
    project = next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == "EXTA")
    pid = project["id"]
    assert (await client.patch(f"/projects/{pid}", json={"sla_minutes": {"high": 45}})).status_code == 200
    tid = (await _raise(client, pid, sla_enabled=True)).json()["ticket"]["id"]
    await _set(tid, sla_due_at=_past())
    stats = (await client.get(f"/projects/{pid}")).json()["project"]["stats"]
    assert stats["sla_breached"] >= 1

    await login_as(client, JUNIOR)
    assert (await client.patch(f"/tickets/{tid}", json={"sla_enabled": False})).status_code == 403
    assert (await client.patch(f"/tickets/{tid}", json={"sla_minutes": 500})).status_code == 403
    assert (await _raise(client, pid, sla_enabled=True)).status_code == 403
    assert (await client.get(f"/projects/{pid}/ticket-schema")).json()["capabilities"]["can_set_sla"] is False
    alerts = (await client.get(f"/tickets/sla-alerts?project_id={pid}&limit=1")).json()
    assert alerts["total"] >= 1 and len(alerts["alerts"]) == 1

    await login_as(client, CLIENT)
    assert (await _raise(client, pid, sla_enabled=True)).status_code == 403
    seen = (await client.get(f"/projects/{pid}")).json()["project"]
    assert seen["sla_minutes"] is None and "sla_minutes" not in seen["custom_settings"]
    assert seen["stats"]["sla_breached"] == 0
    schema = (await client.get(f"/projects/{pid}/ticket-schema")).json()
    assert schema["sla_minutes"] is None and schema["capabilities"]["can_set_sla"] is False
    # The filter must not tell clients which tickets are late
    everything = (await client.get("/tickets")).json()["total"]
    assert (await client.get("/tickets?sla_breached=true")).json()["total"] == everything

    async with TestSessionLocal() as db:
        row = (await db.execute(select(Ticket, WorkflowStatus).join(WorkflowStatus).where(Ticket.id == uuid.UUID(tid)))).first()
        assert row[0].sla_minutes == 45 and row[1].is_closed is False
