"""Regression tests for the findings of the full code audit."""
import asyncio
import datetime
import io
import uuid

import openpyxl
import pytest
from httpx import AsyncClient
from sqlalchemy import select, update

from app import worker
from app.core.config import settings
from app.models import EmailDeliveryLog, Team, Ticket, TicketComment, User, WorkflowStatus
from tests.conftest import TestSessionLocal, login_as

ADMIN, SUPPORT, JUNIOR, CLIENT = (f"{n}@opsdesk-test.com" for n in ("superadmin", "bs", "junior", "clienta"))


async def _project(client: AsyncClient, code: str) -> dict:
    return next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == code)


async def _ticket(client: AsyncClient, project_id: str, subject: str = "Audit") -> dict:
    body = {"project_id": project_id, "severity": "low", "subject": subject, "original_description": "Something is wrong"}
    res = await client.post("/tickets", json=body)
    assert res.status_code == 201, res.text
    return res.json()["ticket"]


async def _user_id(client: AsyncClient, email: str) -> str:
    return next(u["id"] for u in (await client.get("/rbac/users")).json()["data"] if u["email"] == email)


@pytest.mark.asyncio
async def test_support_team_comments_stay_hidden_from_developers(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    ticket = await _ticket(client, project["id"])
    url = f"/tickets/{ticket['id']}"
    private = await client.post(f"{url}/comments", json={"content": "About the contract", "visibility": "bs_internal"})
    assert private.status_code == 201
    assert (await client.post(f"{url}/comments", json={"content": "For the team", "visibility": "dev_internal"})).status_code == 201

    await login_as(client, JUNIOR)
    seen = [c["visibility"] for c in (await client.get(url)).json()["ticket"]["comments"]]
    assert seen == ["dev_internal"]
    assert (await client.delete(f"{url}/comments/{private.json()['comment_id']}")).status_code == 404
    assert (await client.post(f"{url}/comments", json={"content": "x", "visibility": "bs_internal"})).status_code == 403
    schema = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()
    assert "bs_internal" not in schema["comment_visibilities"] and "dev_internal" in schema["comment_visibilities"]


@pytest.mark.asyncio
async def test_managing_people_cannot_be_used_to_gain_permissions(client: AsyncClient):
    await login_as(client, ADMIN)
    created = await client.post(
        "/rbac/roles",
        json={"slug": "hr_desk", "name": "HR desk", "dashboard_archetype": "admin", "hierarchy_rank": 90, "permission_keys": ["user:manage"]},
    )
    assert created.status_code == 201, created.text
    roles = {r["slug"]: r["id"] for r in (await client.get("/rbac/roles")).json()["data"]}
    hr = {"name": "Hana HR", "email": "hr@opsdesk-test.com", "role_id": roles["hr_desk"], "password": "TestPass@2026"}
    assert (await client.post("/rbac/users", json=hr)).status_code == 201
    support_id, junior_id = await _user_id(client, SUPPORT), await _user_id(client, JUNIOR)

    await login_as(client, hr["email"])
    new = {"name": "Second Account", "email": "second@opsdesk-test.com", "role_id": roles["business_support"]}
    assert (await client.post("/rbac/users", json=new)).status_code == 403
    assert (await client.patch(f"/rbac/users/{junior_id}", json={"role_id": roles["business_support"]})).status_code == 403
    assert (await client.post(f"/rbac/users/{support_id}/reset-password")).status_code == 403
    assert (await client.patch(f"/rbac/users/{junior_id}", json={"shift": "Morning"})).status_code == 200


@pytest.mark.asyncio
async def test_owner_must_be_able_to_open_the_project(client: AsyncClient):
    await login_as(client, ADMIN)
    junior = await _user_id(client, JUNIOR)
    alpha, beta = await _project(client, "EXTA"), await _project(client, "EXTB")
    inside, outside = await _ticket(client, alpha["id"]), await _ticket(client, beta["id"])
    assert (await client.patch(f"/tickets/{inside['id']}", json={"action_owner_id": junior})).status_code == 200
    refused = await client.patch(f"/tickets/{outside['id']}", json={"action_owner_id": junior})
    assert refused.status_code == 400 and "External Beta" in refused.json()["detail"]
    for project, listed in ((alpha, True), (beta, False)):
        people = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()["assignable_users"]
        assert (junior in [p["id"] for p in people]) is listed
        # Support sees every project without being a member
        assert SUPPORT in [p["email"] for p in people]


@pytest.mark.asyncio
async def test_last_open_status_cannot_be_archived_or_closed(client: AsyncClient):
    await login_as(client, ADMIN)
    rows = [s for s in (await client.get("/statuses")).json()["data"] if not s["is_closed"] and s["project_id"] is None]
    ids = [uuid.UUID(s["id"]) for s in rows]
    async with TestSessionLocal() as db:  # leave exactly one open status
        await db.execute(update(WorkflowStatus).where(WorkflowStatus.id.in_(ids[1:])).values(status="archived"))
        await db.commit()
    try:
        assert (await client.patch(f"/statuses/{ids[0]}", json={"status": "archived"})).status_code == 400
        assert (await client.patch(f"/statuses/{ids[0]}", json={"is_closed": True})).status_code == 400
    finally:
        async with TestSessionLocal() as db:
            await db.execute(update(WorkflowStatus).where(WorkflowStatus.id.in_(ids)).values(status="active", is_closed=False))
            await db.commit()


@pytest.mark.asyncio
async def test_unscanned_file_is_not_called_safe(client: AsyncClient):
    await login_as(client, ADMIN)
    ticket = await _ticket(client, (await _project(client, "EXTA"))["id"])
    upload = await client.post("/evidence/upload", data={"ticket_id": ticket["id"]}, files={"file": ("a.txt", b"hello", "text/plain")})
    attachment = upload.json()["attachment"]
    assert attachment["scan_verdict"] == "not_scanned"  # no scanner in the tests, and the policy is "optional"
    link = (await client.get(f"/evidence/{attachment['id']}/download-url")).json()["download_url"]
    assert (await client.get(link.removeprefix(settings.API_V1_STR))).content == b"hello"


@pytest.mark.asyncio
async def test_client_cannot_infer_staff_data_or_other_projects(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    ticket = await _ticket(client, project["id"], "Blocked one")
    assert (await client.patch(f"/tickets/{ticket['id']}", json={"is_blocked": True, "blocker_reason": "Budget"})).status_code == 200

    await login_as(client, CLIENT)
    totals = [(await client.get(f"/tickets{query}")).json()["total"] for query in ("", "?only_blocked=true")]
    assert totals[0] == totals[1]
    row = (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]
    assert row["assigned_team_id"] is None and row["aging_minutes"] == 0 and not row["status"]["requires_remarks"]
    modules = (await client.get(f"/projects/{project['id']}/modules")).json()["data"]
    assert modules and all(m["default_team_id"] is None and m["default_assignee_id"] is None for m in modules)
    answers = [await client.get(f"/projects/{ref}") for ref in ("external-beta", "internal-test-project", "no-such-project")]
    assert [a.status_code for a in answers] == [404] * 3
    assert len({a.json()["detail"] for a in answers}) == 1


@pytest.mark.asyncio
async def test_mailboxes_of_other_projects_are_out_of_reach(client: AsyncClient):
    await login_as(client, ADMIN)
    alpha, beta = await _project(client, "EXTA"), await _project(client, "EXTB")
    box = {"project_id": beta["id"], "provider": "webhook", "mailbox_address": "beta-box@opsdesk-test.com"}
    saved = (await client.post("/notifications/mailboxes", json=box)).json()["mailbox"]
    junior = await _user_id(client, JUNIOR)
    granted = await client.patch(f"/rbac/users/{junior}", json={"granted_permissions": ["email_route:manage"]})
    assert granted.status_code == 200, granted.text
    try:
        await login_as(client, JUNIOR)
        listed = (await client.get("/notifications/mailboxes")).json()["data"]
        assert saved["id"] not in [m["id"] for m in listed]
        assert (await client.post("/notifications/mailboxes", json={**box, "project_id": alpha["id"]})).status_code == 403
        assert (await client.post(f"/notifications/mailboxes/{saved['id']}/sync")).status_code == 403
    finally:
        await login_as(client, ADMIN)
        await client.patch(f"/rbac/users/{junior}", json={"granted_permissions": []})


@pytest.mark.asyncio
async def test_staff_list_hides_what_the_permissions_do_not_cover(client: AsyncClient):
    await login_as(client, JUNIOR)
    people = (await client.get("/rbac/users")).json()["data"]
    assert people and all(p["active_tickets"] is None and p["two_factor_enabled"] is None and p["last_active_at"] is None for p in people)
    project = await _project(client, "EXTA")
    team = (await client.get("/rbac/teams")).json()["data"][0]["id"]
    body = {"project_id": project["id"], "severity": "low", "subject": "Team", "original_description": "Text", "assigned_team_id": team}
    assert (await client.post("/tickets", json=body)).status_code == 403
    await login_as(client, SUPPORT)
    assert all(isinstance(p["active_tickets"], int) for p in (await client.get("/rbac/users")).json()["data"])


@pytest.mark.asyncio
async def test_email_reply_of_staff_stays_private(client: AsyncClient):
    await login_as(client, ADMIN)
    ticket = await _ticket(client, (await _project(client, "EXTA"))["id"], "Mail thread")
    async with TestSessionLocal() as db:
        row = (await db.execute(select(Ticket).where(Ticket.id == uuid.UUID(ticket["id"])))).scalar_one()
    for sender in (SUPPORT, CLIENT):
        mail = {
            "message_id": f"<{uuid.uuid4()}@mail>", "from_email": sender, "subject": "Re: Mail thread", "body_text": f"From {sender}",
            "to_email": f"{settings.SUPPORT_EMAIL_LOCAL}+{row.ticket_token}@{settings.SUPPORT_DOMAIN}",
        }
        res = await client.post("/webhooks/email/inbound", json=mail, headers={"X-Webhook-Secret": settings.WEBHOOK_SECRET})
        assert res.status_code == 200, res.text
    async with TestSessionLocal() as db:
        found = (await db.execute(select(TicketComment).where(TicketComment.ticket_id == row.id))).scalars().all()
    assert {c.content: c.visibility for c in found} == {f"From {SUPPORT}": "dev_internal", f"From {CLIENT}": "client_public"}


@pytest.mark.asyncio
async def test_input_edges(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    for ids in ("²", "abc", "9" * 40):
        res = await client.get("/audit-logs", params={"ids": ids})
        assert res.status_code == 200 and res.json()["total"] == 0
    blank = {"project_id": project["id"], "severity": "low", "subject": "     ", "original_description": "Text"}
    assert (await client.post("/tickets", json=blank)).status_code == 422
    ticket = await _ticket(client, project["id"], "  Padded  ")
    url = f"/tickets/{ticket['id']}"
    assert (await client.get(url)).json()["ticket"]["subject"] == "Padded"
    assert (await client.patch(url, json={"subject": "    "})).status_code == 422  # also on optional fields
    assert (await client.post(f"{url}/comments", json={"content": "   "})).status_code == 422
    assert (await client.patch(f"/projects/{project['id']}", json={"name": "   "})).status_code == 422

    # The activity log speaks in words
    assert (await client.patch(url, json={"is_blocked": True, "blocker_reason": "Waiting", "remarks": "Note"})).status_code == 200
    entry = (await client.get("/audit-logs", params={"ids": str(ticket["serial_no"])})).json()["data"][0]["what_changed"]
    assert "blocked: no -> yes" in entry and "is_blocked" not in entry


@pytest.mark.asyncio
async def test_deactivated_and_waiting_accounts_get_the_right_message(client: AsyncClient):
    async with TestSessionLocal() as db:
        template = (await db.execute(select(User).where(User.email == JUNIOR))).scalar_one()
        for name, pending in (("gone", False), ("waiting", True)):
            db.add(User(name=name, email=f"{name}@opsdesk-test.com", initials="XX", password_hash=template.password_hash, role_id=template.role_id, is_active=False, pending_approval=pending))
        await db.commit()
    for name, word in (("gone", "deactivated"), ("waiting", "approval")):
        res = await client.post("/auth/login", json={"email": f"{name}@opsdesk-test.com", "password": "TestPass@2026"})
        assert res.status_code == 403 and word in res.json()["detail"]


@pytest.mark.asyncio
async def test_auto_close_reopen_and_edits_do_not_block_each_other(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    target = (await client.post("/statuses", json={"name": "Auto done", "is_closed": True})).json()["workflow_status"]
    source = {"name": "Auto wait", "is_closed": True, "auto_close_hours": 1, "auto_target_status_name": target["name"]}
    source = (await client.post("/statuses", json=source)).json()["workflow_status"]
    ids = [(await _ticket(client, project["id"], f"Race {n}"))["id"] for n in range(6)]
    old = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=5)
    async with TestSessionLocal() as db:
        await db.execute(update(Ticket).where(Ticket.id.in_([uuid.UUID(i) for i in ids])).values(status_id=uuid.UUID(source["id"]), status_changed_at=old))
        await db.commit()

    answers = await asyncio.gather(
        worker.auto_close_released_tickets({}),
        *(client.post(f"/tickets/{i}/reopen", json={"reason": "Still broken"}) for i in ids),
        *(client.patch(f"/tickets/{i}", json={"remarks": "Meanwhile"}) for i in ids),
        client.post("/tickets/bulk-update", json={"ticket_ids": ids, "severity": "high"}),
    )
    assert all(a.status_code == 200 for a in answers[1:]), [a.text for a in answers[1:] if a.status_code != 200]
    # Whichever came first, a reopened ticket is never closed again by the worker
    for ticket_id in ids:
        assert (await client.get(f"/tickets/{ticket_id}")).json()["ticket"]["status"]["is_closed"] is False


@pytest.mark.asyncio
async def test_internal_projects_offer_nothing_about_clients(client: AsyncClient):
    await login_as(client, ADMIN)
    for code, has_client in (("INT", False), ("EXTA", True)):
        project = await _project(client, code)
        capabilities = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()["capabilities"]
        assert (capabilities["has_client"], capabilities["can_mark_internal_only"]) == (has_client, has_client)
        ticket = await _ticket(client, project["id"])
        assert (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]["is_client_visible"] is has_client


@pytest.mark.asyncio
async def test_activity_log_names_things_in_words(client: AsyncClient):
    await login_as(client, ADMIN)
    project = (await client.post("/projects", json={"code": "WORDS", "name": "Words", "space_type": "internal"})).json()["project"]
    # The form sends every field; only the changed ones are logged
    body = {"name": "Words", "status": "at_risk", "health_summary": "Late", "description": None}
    assert (await client.patch(f"/projects/{project['id']}", json=body)).status_code == 200
    junior = await _user_id(client, JUNIOR)
    assert (await client.post(f"/projects/{project['id']}/members", json={"user_id": junior})).status_code < 300
    assert (await client.delete(f"/projects/{project['id']}/members/{junior}")).status_code == 200
    rows = (await client.get("/audit-logs", params={"project_id": project["id"]})).json()["data"]
    texts = [row["what_changed"] for row in rows]
    assert "Updated project 'Words' (status, project status text)" in texts
    name = next(u["name"] for u in (await client.get("/rbac/users")).json()["data"] if u["id"] == junior)
    assert f"Removed {name} from 'Words'" in texts
    assert any(text.startswith("Created project 'Words' (Internal Projects") for text in texts)


async def _status(client: AsyncClient, name: str) -> dict:
    return next(s for s in (await client.get("/statuses")).json()["data"] if s["name"] == name)


@pytest.mark.asyncio
async def test_client_confirms_or_reopens_finished_work(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    released, closed = await _status(client, "Released"), await _status(client, "Closed")
    fixed, broken = await _ticket(client, project["id"], "Fixed"), await _ticket(client, project["id"], "Broken")
    for ticket in (fixed, broken):
        done = await client.patch(f"/tickets/{ticket['id']}", json={"status_id": released["id"], "remarks": "Done"})
        assert done.status_code == 200, done.text
    assert (await client.post(f"/tickets/{fixed['id']}/confirm")).status_code == 403

    await login_as(client, CLIENT)
    assert (await client.get(f"/tickets/{fixed['id']}")).json()["ticket"]["can_confirm"] is True
    assert (await client.post(f"/tickets/{fixed['id']}/confirm")).status_code == 200
    assert (await client.get(f"/tickets/{fixed['id']}")).json()["ticket"]["can_confirm"] is False
    assert (await client.post(f"/tickets/{fixed['id']}/confirm")).status_code == 409
    assert (await client.post(f"/tickets/{broken['id']}/reopen", json={"reason": "Still fails"})).status_code == 200
    assert (await client.get(f"/tickets/{broken['id']}")).json()["ticket"]["reopened_by_client"] is False  # a note for staff

    await login_as(client, ADMIN)
    assert (await client.get(f"/tickets/{fixed['id']}")).json()["ticket"]["status"]["id"] == closed["id"]
    url = f"/tickets/{broken['id']}"
    assert (await client.get(url)).json()["ticket"]["reopened_by_client"] is True
    progress = await _status(client, "In Progress")
    assert (await client.patch(url, json={"status_id": progress["id"]})).status_code == 200
    assert (await client.get(url)).json()["ticket"]["reopened_by_client"] is False


@pytest.mark.asyncio
async def test_asking_the_client_sends_the_question_and_waits(client: AsyncClient):
    await login_as(client, ADMIN)
    offered = {}
    for code in ("EXTA", "INT"):
        project = await _project(client, code)
        offered[code] = (await client.get(f"/projects/{project['id']}/ticket-schema")).json()["capabilities"]["can_ask_client"]
        ticket = await _ticket(client, project["id"], f"Question {code}")
        res = await client.post(f"/tickets/{ticket['id']}/ask-client", json={"question": "Which browser is it?"})
        assert res.status_code == (200 if code == "EXTA" else 409), res.text
        if code == "EXTA":
            asked = ticket
    assert offered == {"EXTA": True, "INT": False}

    seen = (await client.get(f"/tickets/{asked['id']}")).json()["ticket"]
    assert not seen["status"]["is_closed"] and not seen["status"]["is_aging"]

    await login_as(client, CLIENT)
    seen = (await client.get(f"/tickets/{asked['id']}")).json()["ticket"]
    assert [(c["content"], c["is_clarification_request"]) for c in seen["comments"]] == [("Which browser is it?", True)]
    assert (await client.post(f"/tickets/{asked['id']}/ask-client", json={"question": "Me too?"})).status_code == 403


@pytest.mark.asyncio
async def test_client_export_uses_everyday_words(client: AsyncClient):
    for email, expected in ((CLIENT, ("Area", "Priority")), (ADMIN, ("Module", "Severity"))):
        await login_as(client, email)
        res = await client.get("/tickets/export.xlsx")
        if res.status_code == 403:  # the role has no export permission
            continue
        header = next(openpyxl.load_workbook(io.BytesIO(res.content), read_only=True).active.iter_rows(max_row=1, values_only=True))
        assert (header[3], header[5]) == expected
        assert header[10] == ("Summary" if email == CLIENT else "Subject")


@pytest.mark.asyncio
async def test_roles_say_which_projects_they_see(client: AsyncClient):
    await login_as(client, ADMIN)
    created = []
    for slug, archetype, keys in (
        ("sees_clients", "developer", ["project:view_external"]),
        ("sees_all", "developer", ["project:view_all"]),
        ("sees_own", "developer", []),
        ("client_own", "client", []),
    ):
        body = {"slug": slug, "name": slug, "dashboard_archetype": archetype, "ticket_form_mode": archetype, "permission_keys": keys}
        res = await client.post("/rbac/roles", json=body)
        created.append((slug, res.status_code, res.text))
    access = {r["slug"]: r["project_access"] for r in (await client.get("/rbac/roles")).json()["data"]}
    assert access["super_admin"] == "All projects"
    expected = {
        "sees_clients": "All External Projects",
        "sees_all": "All projects",
        "sees_own": "Assigned projects only",
        "client_own": "Assigned projects only",
    }
    assert {slug: access.get(slug) for slug in expected} == expected, created


async def _news(client: AsyncClient) -> dict:
    return {u["id"]: u.get("text") for u in (await client.get("/tickets/updates")).json()["data"]}


@pytest.mark.asyncio
async def test_staff_news_covers_own_tickets_without_private_comments(client: AsyncClient):
    await login_as(client, ADMIN)
    junior = await _user_id(client, JUNIOR)
    project = await _project(client, "EXTA")
    own, other = await _ticket(client, project["id"], "Mine"), await _ticket(client, project["id"], "Not mine")
    assert (await client.patch(f"/tickets/{own['id']}", json={"action_owner_id": junior})).status_code == 200
    comments = f"/tickets/{own['id']}/comments"

    await login_as(client, JUNIOR)
    assert "reassigned" in (await _news(client))[own["id"]] and other["id"] not in await _news(client)
    assert (await client.get("/tickets/updates")).json()["data"][0]["status"]["is_closed"] is False
    assert (await client.post("/tickets/updates/seen")).status_code == 200
    assert await _news(client) == {}
    # What somebody did is no news to them
    assert (await client.post(comments, json={"content": "On it", "visibility": "dev_internal"})).status_code == 201
    assert await _news(client) == {}

    await login_as(client, ADMIN)
    assert (await client.post(comments, json={"content": "Contract", "visibility": "bs_internal"})).status_code == 201
    await login_as(client, JUNIOR)
    assert await _news(client) == {}
    await login_as(client, ADMIN)
    assert (await client.post(comments, json={"content": "Hello", "visibility": "dev_internal"})).status_code == 201
    await login_as(client, JUNIOR)
    assert "Added a comment" in (await _news(client))[own["id"]]


async def _mails(ticket_id: str, event_type: str) -> list:
    async with TestSessionLocal() as db:
        rows = await db.execute(
            select(EmailDeliveryLog).where(
                EmailDeliveryLog.ticket_id == uuid.UUID(ticket_id), EmailDeliveryLog.event_type == event_type
            )
        )
        return [(row.to_emails, row.body_text) for row in rows.scalars()]


@pytest.mark.asyncio
async def test_late_ticket_is_announced_once_to_owner_and_team_lead(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(worker, "AsyncSessionLocal", TestSessionLocal)
    await login_as(client, ADMIN)
    junior, support = await _user_id(client, JUNIOR), await _user_id(client, SUPPORT)
    project = await _project(client, "EXTA")
    team = await client.post("/rbac/teams", json={"name": f"Late {uuid.uuid4().hex[:6]}", "lead_user_id": support})
    assert team.status_code == 201, team.text
    async with TestSessionLocal() as db:
        team_id = (await db.execute(select(Team.id).where(Team.lead_user_id == uuid.UUID(support)))).scalars().first()
    ticket = await _ticket(client, project["id"], "Late one")
    url = f"/tickets/{ticket['id']}"
    changes = {"action_owner_id": junior, "assigned_team_id": str(team_id), "sla_minutes": 60}
    assert (await client.patch(url, json=changes)).status_code == 200
    late = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(minutes=1)

    async def pass_limit():
        async with TestSessionLocal() as db:
            await db.execute(update(Ticket).where(Ticket.id == uuid.UUID(ticket["id"])).values(sla_due_at=late))
            await db.commit()

    await worker.alert_late_tickets({})
    assert await _mails(ticket["id"], "sla_late") == []
    await pass_limit()
    await asyncio.gather(worker.alert_late_tickets({}), worker.alert_late_tickets({}))
    await worker.alert_late_tickets({})
    assert sorted(to for to, _ in await _mails(ticket["id"], "sla_late")) == [[SUPPORT], [JUNIOR]]

    await login_as(client, SUPPORT)
    assert "past its time limit" in (await _news(client))[ticket["id"]]
    await login_as(client, CLIENT)
    assert "sla_alerted_at" not in (await client.get(url)).text and "past its time limit" not in (await client.get(url)).text

    # A new time limit counts again
    await login_as(client, ADMIN)
    assert (await client.patch(url, json={"sla_minutes": 90})).status_code == 200
    async with TestSessionLocal() as db:
        assert (await db.get(Ticket, uuid.UUID(ticket["id"]))).sla_alerted_at is None


@pytest.mark.asyncio
async def test_client_messages_reach_the_reporter_by_email(client: AsyncClient):
    await login_as(client, CLIENT)
    project = await _project(client, "EXTA")
    ticket = await _ticket(client, project["id"], "Mail me")
    url = f"/tickets/{ticket['id']}/comments"
    assert (await client.post(url, json={"content": "My own words", "visibility": "client_public"})).status_code == 201
    await login_as(client, ADMIN)
    assert (await client.post(url, json={"content": "Team only", "visibility": "dev_internal"})).status_code == 201
    assert await _mails(ticket["id"], "client_message") == []
    assert (await client.post(url, json={"content": "It is fixed", "visibility": "client_public"})).status_code == 201
    assert (await client.post(f"/tickets/{ticket['id']}/ask-client", json={"question": "Does it work?"})).status_code == 200
    sent = await _mails(ticket["id"], "client_message")
    assert [to for to, _ in sent] == [[CLIENT], [CLIENT]]
    assert "It is fixed" in "".join(body for _, body in sent) and "Does it work?" in "".join(body for _, body in sent)

    # Reported by email, without an account
    async with TestSessionLocal() as db:
        await db.execute(
            update(Ticket)
            .where(Ticket.id == uuid.UUID(ticket["id"]))
            .values(raised_by_id=None, source="email", custom_fields={"reporter_email": "someone@example.org"})
        )
        await db.commit()
    assert (await client.post(url, json={"content": "Hello by mail", "visibility": "client_public"})).status_code == 201
    assert ["someone@example.org"] in [to for to, _ in await _mails(ticket["id"], "client_message")]


@pytest.mark.asyncio
async def test_search_finds_owners_and_takes_special_characters_literally(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    ticket = await _ticket(client, project["id"], "Discount of 15% is missing")
    junior = next(u for u in (await client.get("/rbac/users")).json()["data"] if u["email"] == JUNIOR)
    assert (await client.patch(f"/tickets/{ticket['id']}", json={"action_owner_id": junior["id"]})).status_code == 200

    async def found(text: str) -> list:
        res = await client.get("/tickets", params={"search": text, "project_id": project["id"], "page_size": 100})
        return [row["id"] for row in res.json()["data"]]

    assert ticket["id"] in await found(junior["name"].lower())
    assert await found("15% is") == [ticket["id"]]
    number = (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]["ticket_number"]
    assert await found(f"#{number}") == [ticket["id"]]
    assert ticket["id"] not in await found("_")
    for path in ("/audit-logs", "/notifications/email-logs"):
        res = await client.get(path, params={"search": "zz%_"})
        assert res.status_code == 200 and res.json()["total"] == 0, path

    # Clients do not see the owner, so the search must not tell them either
    await login_as(client, CLIENT)
    assert ticket["id"] not in await found(junior["name"].lower()) and ticket["id"] in await found("15%")


@pytest.mark.asyncio
async def test_clients_do_not_learn_how_many_tickets_exist(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _project(client, "EXTA")
    ticket = await _ticket(client, project["id"], "Numbered")
    assert ticket["serial_no"]
    await login_as(client, CLIENT)
    own = await _ticket(client, project["id"], "Own")
    detail = (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]
    rows = (await client.get("/tickets")).json()["data"]
    assert own["serial_no"] is None and detail["serial_no"] is None and {row["serial_no"] for row in rows} == {None}


@pytest.mark.asyncio
async def test_module_and_category_names_ignore_capitals(client: AsyncClient):
    await login_as(client, ADMIN)
    body = {"code": f"N{uuid.uuid4().hex[:6]}", "name": f"Names {uuid.uuid4().hex[:6]}", "initial_modules": ["Login", "login", "Search"]}
    url = f"/projects/{(await client.post('/projects', json=body)).json()['project']['id']}"
    assert sorted(m["name"] for m in (await client.get(f"{url}/modules")).json()["data"]) == ["Login", "Search"]
    for kind in ("modules", "categories"):
        first = (await client.get(f"{url}/{kind}")).json()["data"][0]
        assert (await client.post(f"{url}/{kind}", json={"name": first["name"].upper()})).status_code == 400
        made = await client.post(f"{url}/{kind}", json={"name": "Reports"})
        assert made.status_code == 201
        other = next(row for row in (await client.get(f"{url}/{kind}")).json()["data"] if row["name"] == "Reports")
        assert (await client.patch(f"{url}/{kind}/{other['id']}", json={"name": first["name"].lower()})).status_code == 400
        # Only the capitals of its own name may change
        assert (await client.patch(f"{url}/{kind}/{other['id']}", json={"name": "REPORTS"})).status_code == 200


@pytest.mark.asyncio
async def test_refused_files_are_explained_in_plain_words(client: AsyncClient):
    await login_as(client, ADMIN)
    ticket = await _ticket(client, (await _project(client, "EXTA"))["id"])
    for name, data, words in (
        ("a.xlsx", b"PK\x03\x04\x00\x00", "Allowed types: PNG, JPG"),
        ("a.exe", b"MZ\x00", "Programs and scripts are not allowed"),
        ("a.txt", b"", "The file is empty"),
    ):
        res = await client.post("/evidence/upload", data={"ticket_id": ticket["id"]}, files={"file": (name, data, "text/plain")})
        assert res.status_code == 422 and words in res.json()["detail"], res.text


@pytest.mark.asyncio
async def test_a_blocked_ticket_needs_a_reason(client: AsyncClient):
    await login_as(client, ADMIN)
    url = f"/tickets/{(await _ticket(client, (await _project(client, 'EXTA'))['id']))['id']}"
    for body in ({"is_blocked": True}, {"is_blocked": True, "blocker_reason": "  "}):
        assert (await client.patch(url, json=body)).status_code == 422
    assert (await client.patch(url, json={"is_blocked": True, "blocker_reason": "Waiting"})).status_code == 200
    assert (await client.patch(url, json={"blocker_reason": ""})).status_code == 422
    assert (await client.patch(url, json={"is_blocked": False, "blocker_reason": None})).status_code == 200


@pytest.mark.asyncio
async def test_the_form_knows_who_may_leave_a_ticket_unassigned(client: AsyncClient):
    for email, allowed in ((ADMIN, True), (SUPPORT, True), (JUNIOR, False)):
        await login_as(client, email)
        schema = (await client.get(f"/projects/{(await _project(client, 'EXTA'))['id']}/ticket-schema")).json()
        assert schema["capabilities"]["can_unassign"] is allowed, email


@pytest.mark.asyncio
async def test_links_can_be_attached(client: AsyncClient):
    await login_as(client, CLIENT)
    ticket = await _ticket(client, (await _project(client, "EXTA"))["id"])

    async def add(url: str):
        return await client.post("/evidence/link", json={"ticket_id": ticket["id"], "url": url})

    for text, stored in (
        ("https://1drv.ms/b/s!Abc?e=1", "https://1drv.ms/b/s!Abc?e=1"),
        ("  onedrive.live.com/view ", "https://onedrive.live.com/view"),
    ):
        res = await add(text)
        assert res.status_code == 200 and res.json()["attachment"]["link_url"] == stored, res.text
    for bad in (
        "", "hello", "javascript:alert(1)", "javascript://x.example/%0aalert(1)", "data:text/html,x", "file:///etc/passwd",
        "ftp://files.example/a", "mailto:a@b.example", "https://bank.example@evil.example/", "https://", "https://localhost/x",
        "https://a.example/" + "x" * 2000,
    ):
        assert (await add(bad)).status_code == 422, bad

    files = (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]["attachments"]
    assert {(f["file_name"], f["link_url"], f["scan_verdict"]) for f in files} == {
        ("1drv.ms/b/s!Abc", "https://1drv.ms/b/s!Abc?e=1", "link"),
        ("onedrive.live.com/view", "https://onedrive.live.com/view", "link"),
    }
    # There is no file behind it
    assert (await client.get(f"/evidence/{files[0]['id']}/download-url")).status_code == 403

    # Only people who can open the ticket may add to it
    await login_as(client, ADMIN)
    body = {"code": f"O{uuid.uuid4().hex[:6]}", "name": f"Other {uuid.uuid4().hex[:6]}"}
    ticket = await _ticket(client, (await client.post("/projects", json=body)).json()["project"]["id"])
    await login_as(client, CLIENT)
    assert (await add("https://a.example/x")).status_code == 403


@pytest.mark.asyncio
async def test_a_project_with_links_can_be_deleted(client: AsyncClient):
    await login_as(client, ADMIN)
    body = {"code": f"L{uuid.uuid4().hex[:6]}", "name": f"Links {uuid.uuid4().hex[:6]}"}
    project = (await client.post("/projects", json=body)).json()["project"]
    ticket = await _ticket(client, project["id"])
    assert (await client.post("/evidence/link", json={"ticket_id": ticket["id"], "url": "https://a.example/x"})).status_code == 200
    assert (await client.delete(f"/projects/{project['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_the_form_names_the_file_types_that_the_server_accepts(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "ALLOWED_UPLOAD_MIME_TYPES", ["application/pdf", "image/png"])
    await login_as(client, CLIENT)
    types = (await client.get("/rbac/options")).json()["upload_types"]
    assert types == [{"value": "application/pdf", "label": "PDF"}, {"value": "image/png", "label": "PNG"}]
