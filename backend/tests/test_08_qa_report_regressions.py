"""Regressions for the internal QA report; IDs refer to that report."""
import uuid

from sqlalchemy import select

from app.models import AuditLog, EmailDeliveryLog, Permission, Project, ProjectMembership, Role, Team, User
from tests.conftest import TestSessionLocal, login_as
from tests.test_06_authorization_and_sessions import PW, make_user, new_ticket, other, project, role_id  # noqa: F401


async def custom_role(archetype: str, permissions: list[str], rank: int = 30) -> Role:
    async with TestSessionLocal() as db:
        perms = (await db.execute(select(Permission).where(Permission.key.in_(permissions)))).scalars().all()
        role = Role(
            slug=f"r_{uuid.uuid4().hex[:8]}", name="Custom", dashboard_archetype=archetype,
            ticket_form_mode=archetype, hierarchy_rank=rank, permissions=list(perms),
        )
        db.add(role)
        await db.commit()
        return role


async def test_b02_roles_cannot_cross_the_client_boundary(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    client_role, dev_role = await role_id(client, "client"), await role_id(client, "junior_dev")
    assert (await client.patch(f"/rbac/roles/{client_role}", json={"dashboard_archetype": "admin"})).status_code == 400
    assert (await client.patch(f"/rbac/roles/{dev_role}", json={"dashboard_archetype": "client"})).status_code == 400
    assert (await client.patch(f"/rbac/roles/{dev_role}", json={"dashboard_archetype": "admin"})).status_code == 400
    assert (await client.patch(f"/rbac/roles/{client_role}", json={"permission_keys": ["user:manage"]})).status_code == 400


async def test_b02_staff_permissions_on_a_client_role_have_no_effect(client):
    role = await custom_role("client", ["user:manage", "audit:view", "ticket:create_client"])
    user = await make_user(role.slug)
    await login_as(client, user.email)
    assert (await client.get("/audit-logs")).status_code == 403
    body = {"name": "Evil", "email": "evil@opsdesk-test.com", "role_id": str(role.id)}
    assert (await client.post("/rbac/users", json=body)).status_code == 403


async def test_b05_upload_needs_a_ticket_permission_and_deleted_tickets_are_sealed(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    proj = await project(client, "EXTA")
    ticket = await new_ticket(client, proj)
    up = await client.post("/evidence/upload", data={"ticket_id": ticket["id"]}, files={"file": ("a.txt", b"x", "text/plain")})
    att = up.json()["attachment"]["id"]
    link = (await client.get(f"/evidence/{att}/download-url")).json()["download_url"].removeprefix("/api/v1")
    assert (await client.get(link)).status_code == 200

    reader = await make_user((await custom_role("developer", ["project:view_all"])).slug)
    await login_as(client, reader.email)
    res = await client.post("/evidence/upload", data={"ticket_id": ticket["id"]}, files={"file": ("b.txt", b"x", "text/plain")})
    assert res.status_code == 403

    await login_as(client, "superadmin@opsdesk-test.com")
    assert (await client.delete(f"/tickets/{ticket['id']}")).status_code == 200
    assert (await client.get(f"/evidence/{att}/download-url")).status_code == 404
    assert (await client.get(link)).status_code == 404


async def test_b09_email_change_needs_password_and_ends_other_sessions(client, other):  # noqa: F811
    user = await make_user("junior_dev")
    await login_as(client, user.email)
    await login_as(other, user.email)
    new = f"new_{uuid.uuid4().hex[:8]}@opsdesk-test.com"
    assert (await client.patch("/auth/profile", json={"email": new})).status_code == 400
    assert (await client.patch("/auth/profile", json={"email": new, "current_password": "wrong"})).status_code == 400
    assert (await client.patch("/auth/profile", json={"email": user.email, "phone": "1"})).status_code == 200
    assert (await client.patch("/auth/profile", json={"email": new, "current_password": PW})).status_code == 200
    assert (await client.get("/auth/me")).json()["user"]["email"] == new
    assert (await other.get("/auth/me")).status_code == 401


async def test_logout_revokes_bearer_tokens(client, other):  # noqa: F811
    user = await make_user("junior_dev")
    await login_as(client, user.email)
    headers = {"Authorization": f"Bearer {client.cookies['access_token']}"}
    assert (await other.get("/auth/me", headers=headers)).status_code == 200
    await other.post("/auth/logout", headers=headers)
    assert (await other.get("/auth/me", headers=headers)).status_code == 401


async def test_client_cannot_probe_staff_through_backup_assignee(client):
    dev = await make_user("junior_dev")
    customer = await make_user("client")
    await login_as(client, customer.email)
    assert (await client.patch("/auth/profile", json={"backup_assignee_id": str(dev.id)})).status_code == 403


async def test_preferences_are_bounded(client):
    await login_as(client, (await make_user("client")).email)
    for bad in ({f"k{i}": [] for i in range(21)}, {"a": ["x"] * 51}, {"a": ["x" * 65]}):
        assert (await client.patch("/auth/preferences", json={"column_filters": bad})).status_code == 422
    assert (await client.patch("/auth/preferences", json={"column_filters": {"feedback": ["serial"]}})).status_code == 200


async def test_logs_are_limited_to_accessible_projects(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    a, b = await project(client, "EXTA"), await project(client, "EXTB")
    await new_ticket(client, a)
    foreign = await new_ticket(client, b)
    await client.delete(f"/tickets/{foreign['id']}")
    role = await custom_role("developer", ["audit:view", "audit:recover", "email_log:view", "email_route:manage"])
    user = await make_user(role.slug)
    async with TestSessionLocal() as db:
        db.add(ProjectMembership(project_id=uuid.UUID(a["id"]), user_id=user.id))
        hidden = EmailDeliveryLog(
            project_id=uuid.UUID(b["id"]), direction="outbound", event_type="t", to_emails=["a@example.com"],
            cc_emails=[], subject="s", body_text="b", status="failed",
        )
        db.add(hidden)
        await db.commit()
    await login_as(client, user.email)
    logs = (await client.get("/audit-logs?page_size=200")).json()["data"]
    assert logs and {row["project_id"] for row in logs} == {a["id"]}
    assert b["id"] not in {row["project_id"] for row in (await client.get("/notifications/email-logs")).json()["data"]}
    assert (await client.post(f"/notifications/email-logs/{hidden.id}/retry")).status_code == 404
    assert (await client.post(f"/audit-logs/recover/{foreign['id']}")).status_code == 403


async def test_email_retry_needs_a_write_permission(client):
    user = await make_user((await custom_role("developer", ["project:view_all", "email_log:view"])).slug)
    async with TestSessionLocal() as db:
        log = EmailDeliveryLog(
            direction="outbound", event_type="t", to_emails=["a@example.com"], cc_emails=[], subject="s",
            body_text="b", status="failed",
        )
        db.add(log)
        await db.commit()
    await login_as(client, user.email)
    assert (await client.get("/notifications/email-logs")).status_code == 200
    assert (await client.post(f"/notifications/email-logs/{log.id}/retry")).status_code == 403


async def test_member_removal_respects_rank(client):
    role = await custom_role("developer", ["project:view_all", "project:assign_members"], rank=30)
    actor, lead = await make_user(role.slug), await make_user("lead_dev")
    async with TestSessionLocal() as db:
        proj = (await db.execute(select(Project).where(Project.code == "EXTA"))).scalar_one()
        db.add(ProjectMembership(project_id=proj.id, user_id=lead.id))
        await db.commit()
    await login_as(client, actor.email)
    assert (await client.delete(f"/projects/{proj.id}/members/{lead.id}")).status_code == 403


async def test_archived_taxonomy_and_departed_default_assignee(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    proj, dev = await project(client, "EXTA"), await make_user("junior_dev")
    assert (await client.post(f"/projects/{proj['id']}/members", json={"user_id": str(dev.id)})).status_code < 300
    name = f"M{uuid.uuid4().hex[:6]}"
    res = await client.post(f"/projects/{proj['id']}/modules", json={"name": name, "default_assignee_id": str(dev.id)})
    assert res.status_code == 201, res.text
    mods = (await client.get(f"/projects/{proj['id']}/modules")).json()["data"]
    mod = next(m for m in mods if m["name"] == name)
    async with TestSessionLocal() as db:
        (await db.execute(select(User).where(User.id == dev.id))).scalar_one().is_active = False
        await db.commit()
    ticket = await new_ticket(client, proj, module_id=mod["id"])
    assert (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]["action_owner"] is None
    await client.patch(f"/projects/{proj['id']}/modules/{mod['id']}", json={"status": "archived"})
    res = await client.post("/tickets", json={
        "project_id": proj["id"], "module_id": mod["id"], "subject": "Archived", "original_description": "details",
    })
    assert res.status_code == 400
    async with TestSessionLocal() as db:
        assert (await db.execute(select(AuditLog.id).limit(1))).first()


async def test_inactive_team_cannot_be_attached(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    proj = await project(client, "EXTA")
    team_id = (await client.post("/rbac/teams", json={"name": uuid.uuid4().hex, "team_type": "developer"})).json()["team_id"]
    async with TestSessionLocal() as db:
        (await db.get(Team, uuid.UUID(team_id))).is_active = False
        await db.commit()
    assert (await client.post(f"/projects/{proj['id']}/teams", json={"team_id": team_id})).status_code == 404


async def test_inactive_staff_cannot_be_newly_referenced(client):
    leaver, member = await make_user("junior_dev"), await make_user("junior_dev")
    await login_as(client, "superadmin@opsdesk-test.com")
    body = {"name": uuid.uuid4().hex, "team_type": "developer", "member_user_ids": [str(leaver.id)]}
    team_id = (await client.post("/rbac/teams", json=body)).json()["team_id"]
    assert (await client.patch(f"/rbac/users/{leaver.id}", json={"is_active": False})).status_code == 200

    assert (await client.post("/rbac/teams", json={**body, "name": uuid.uuid4().hex})).status_code == 400
    assert (await client.patch(f"/rbac/users/{member.id}", json={"reports_to_id": str(leaver.id)})).status_code == 400
    # The roster can still be edited while it contains someone who has left
    roster = {"member_user_ids": [str(leaver.id), str(member.id)]}
    assert (await client.put(f"/rbac/teams/{team_id}/members", json=roster)).status_code == 200


async def test_meeting_notes_ignore_deleted_tickets(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    proj = await project(client, "EXTA")
    ticket = await new_ticket(client, proj)
    url = f"/projects/{proj['id']}/meeting-notes"
    note = {"title": uuid.uuid4().hex, "summary": "Weekly sync", "ticket_ids": [ticket["id"]]}
    assert (await client.post(url, json=note)).status_code == 201
    assert (await client.delete(f"/tickets/{ticket['id']}")).status_code == 200
    assert (await client.post(url, json=note)).status_code == 400
    saved = next(n for n in (await client.get(url)).json()["data"] if n["title"] == note["title"])
    assert saved["linked_tickets"] == []


async def test_reply_token_is_not_sent_to_clients(client):
    await login_as(client, "clienta@opsdesk-test.com")
    rows = (await client.get("/tickets")).json()["data"]
    assert rows and all(r["ticket_token"] is None for r in rows)
