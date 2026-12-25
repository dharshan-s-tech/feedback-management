import datetime
import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy import update
from app.models import Ticket
from tests.conftest import TestSessionLocal, login_as


@pytest.mark.asyncio
async def test_manual_ticket_workflow_flags_translation_visibility_and_exports(client: AsyncClient):
    await login_as(client, "clienta@opsdesk-test.com")
    proj = (await client.get("/projects")).json()["data"][0]
    schema = (await client.get(f"/projects/{proj['id']}/ticket-schema")).json()

    create_res = await client.post(
        "/tickets",
        json={
            "project_id": proj["id"],
            "module_id": schema["modules"][0]["id"],
            "category_id": schema["categories"][0]["id"],
            "severity": "high",
            "subject": "Manual client observation for status rules",
            "original_description": "Observed timeout on button click.",
        },
    )
    assert create_res.status_code == 201
    tid = create_res.json()["ticket"]["id"]

    await login_as(client, "bs@opsdesk-test.com")
    statuses = (await client.get(f"/statuses?project_id={proj['id']}")).json()["data"]
    clarification = next(s for s in statuses if s["name"] == "Clarification Raised")
    fixing = next(s for s in statuses if s["name"] == "Fixing in Progress")

    assert (await client.patch(f"/tickets/{tid}", json={"status_id": clarification["id"]})).status_code == 422
    assert (await client.patch(f"/tickets/{tid}", json={"status_id": fixing["id"]})).status_code == 422

    ok_upd = await client.patch(
        f"/tickets/{tid}",
        json={
            "status_id": clarification["id"],
            "remarks": "Awaiting HAR file",
            "bs_translated_brief": "Check button handler timeout",
            "client_status_note": "Team requested network trace to reproduce.",
        },
    )
    assert ok_upd.status_code == 200

    await client.post(f"/tickets/{tid}/comments", json={"content": "Internal dev stack info", "visibility": "dev_internal"})
    await client.post(f"/tickets/{tid}/comments", json={"content": "Please attach HAR file", "visibility": "client_public"})

    await login_as(client, "clienta@opsdesk-test.com")
    detail = (await client.get(f"/tickets/{tid}")).json()["ticket"]
    assert detail["bs_translated_brief"] is None
    assert detail["remarks"] is None
    assert detail["client_status_note"] == "Team requested network trace to reproduce."
    assert all(c["visibility"] == "client_public" for c in detail["comments"])

    charts = await client.get(f"/tickets/survey-charts?project_id={proj['id']}")
    assert charts.status_code == 200
    assert charts.json()["total"] >= 1

    xlsx = await client.get(f"/tickets/export.xlsx?project_id={proj['id']}")
    assert xlsx.status_code == 200
    assert xlsx.content[:2] == b"PK"

    # Raise a low-severity ticket to verify asc/desc sorting
    await client.post(
        "/tickets",
        json={
            "project_id": proj["id"],
            "module_id": schema["modules"][0]["id"],
            "category_id": schema["categories"][0]["id"],
            "severity": "low",
            "subject": "Alpha sorting test ticket",
            "original_description": "Low severity entry.",
        },
    )
    asc_rows = (await client.get("/tickets?sort_by=serial_no&sort_dir=asc")).json()["data"]
    desc_rows = (await client.get("/tickets?sort_by=serial_no&sort_dir=desc")).json()["data"]
    # Clients may sort by it, but do not see the number itself
    for rows, latest_first in ((asc_rows, False), (desc_rows, True)):
        dates = [r["created_at"] for r in rows]
        assert len(rows) > 1 and dates == sorted(dates, reverse=latest_first)
    sev_rows = (await client.get("/tickets?sort_by=severity&sort_dir=asc")).json()["data"]
    assert sev_rows[0]["severity"] == "low"


@pytest.mark.asyncio
async def test_inbound_email_dedup_scrubber_and_email_logs(client: AsyncClient):
    msg_id = f"<msg-{uuid.uuid4().hex[:8]}@opsdesk-test.com>"
    res1 = await client.post(
        "/webhooks/email/inbound",
        json={
            "message_id": msg_id,
            "from_email": "clienta@opsdesk-test.com",
            "from_name": "Client Alpha",
            "to_email": "support@opsdesk.internal",
            "subject": "Zoom bug",
            "body_text": "Map zooms out. api_key=SECRET12345",
            "project_code": "EXTA",
        },
    )
    assert res1.status_code == 200
    assert res1.json()["action"] == "ticket_created"
    assert res1.json()["redactions_applied"] >= 1

    res2 = await client.post(
        "/webhooks/email/inbound",
        json={
            "message_id": msg_id,
            "from_email": "clienta@opsdesk-test.com",
            "to_email": "support@opsdesk.internal",
            "subject": "Zoom bug",
            "body_text": "Map zooms out",
            "project_code": "EXTA",
        },
    )
    assert res2.status_code == 200
    assert res2.json().get("duplicate") is True

    await login_as(client, "bs@opsdesk-test.com")
    logs = await client.get("/notifications/email-logs")
    assert logs.status_code == 200
    assert len(logs.json()["data"]) >= 1


@pytest.mark.asyncio
async def test_admin_sla_config_and_breach_alerts_for_devs_and_admins(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    proj = next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == "EXTA")

    # Unconfigured project starts with empty sla_minutes (no hardcoded default timers)
    init_schema = (await client.get(f"/projects/{proj['id']}/ticket-schema")).json()
    assert init_schema["sla_minutes"] == {}
    no_sla_res = await client.post(
        "/tickets",
        json={
            "project_id": proj["id"],
            "severity": "critical",
            "subject": "Unconfigured SLA rejected",
            "original_description": "Should require configured timer or duration",
            "sla_enabled": True,
        },
    )
    assert no_sla_res.status_code == 422

    # Configure per-severity SLA timers for EXTA
    patch_sla = await client.patch(
        f"/projects/{proj['id']}",
        json={"sla_minutes": {"critical": 15, "high": 60, "medium": 180, "low": 720}},
    )
    assert patch_sla.status_code == 200, patch_sla.text

    schema = (await client.get(f"/projects/{proj['id']}/ticket-schema")).json()
    assert schema["sla_minutes"]["critical"] == 15
    assert schema["capabilities"]["can_set_sla"] is True

    # Raise a critical ticket with SLA enabled -> picks up 15m timer automatically
    c_res = await client.post(
        "/tickets",
        json={
            "project_id": proj["id"],
            "severity": "critical",
            "subject": "SLA critical checkout failure",
            "original_description": "Verify SLA timer and breach alert behavior",
            "sla_enabled": True,
        },
    )
    assert c_res.status_code == 201, c_res.text
    tid = c_res.json()["ticket"]["id"]

    t_active = (await client.get(f"/tickets/{tid}")).json()["ticket"]
    assert t_active["sla"]["enabled"] is True
    assert t_active["sla"]["minutes"] == 15
    assert t_active["sla"]["is_breached"] is False
    assert t_active["sla"]["status"] == "active"

    # Simulate timer expiry on the DB ticket row
    past = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=5)
    async with TestSessionLocal() as db:
        await db.execute(update(Ticket).where(Ticket.id == uuid.UUID(tid)).values(sla_due_at=past))
        await db.commit()

    # Admin and Junior Dev both see the BREACHED alert
    admin_alerts = (await client.get("/tickets/sla-alerts")).json()
    assert any(a["id"] == tid and a["sla"]["is_breached"] is True for a in admin_alerts["alerts"])

    await login_as(client, "junior@opsdesk-test.com")
    dev_alerts = (await client.get("/tickets/sla-alerts")).json()
    assert any(a["id"] == tid and a["sla"]["is_breached"] is True for a in dev_alerts["alerts"])
    dev_breached_list = (await client.get("/tickets?sla_breached=true")).json()["data"]
    assert any(t["id"] == tid and t["sla"]["status"] == "breached" for t in dev_breached_list)

    # Clients do NOT see SLA timers or internal breach alerts
    await login_as(client, "clienta@opsdesk-test.com")
    client_alerts = (await client.get("/tickets/sla-alerts")).json()
    assert client_alerts["total"] == 0
    client_ticket = (await client.get(f"/tickets/{tid}")).json()["ticket"]
    assert client_ticket["sla"] is None

    # Closing the ticket clears it from active breach alerts while preserving historical state
    await login_as(client, "superadmin@opsdesk-test.com")
    closed_ws = next(s for s in (await client.get("/statuses")).json()["data"] if s["name"] == "Closed")
    assert (await client.patch(f"/tickets/{tid}", json={"status_id": closed_ws["id"]})).status_code == 200
    alerts_after_close = (await client.get("/tickets/sla-alerts")).json()["alerts"]
    assert not any(a["id"] == tid for a in alerts_after_close)
    t_closed = (await client.get(f"/tickets/{tid}")).json()["ticket"]
    assert t_closed["sla"]["status"] == "closed_breached"
