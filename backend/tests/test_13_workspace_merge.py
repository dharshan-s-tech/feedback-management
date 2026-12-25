"""Rules around deleting records, personal permissions and project addresses."""
import os
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models import Attachment, SourceMailbox, User
from app.modules.evidence_vault.storage import vault_path
from tests.conftest import TestSessionLocal, login_as

ADMIN = "superadmin@opsdesk-test.com"
BS = "bs@opsdesk-test.com"
JUNIOR = "junior@opsdesk-test.com"
CLIENT = "clienta@opsdesk-test.com"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


async def _roles(client: AsyncClient):
    return {r["slug"]: r for r in (await client.get("/rbac/roles")).json()["data"]}


async def _user(client: AsyncClient, email: str):
    users = (await client.get("/rbac/users?include_inactive=true")).json()["data"]
    return next(u for u in users if u["email"] == email)


async def _new_user(client: AsyncClient, role: dict, password: str = "TestPass@2026"):
    email = f"u{uuid.uuid4().hex[:8]}@opsdesk-test.com"
    res = await client.post(
        "/rbac/users",
        json={"name": "Temp Person", "email": email, "password": password, "role_id": role["id"], "seniority": "junior"},
    )
    assert res.status_code == 201, res.text
    return res.json()["user_id"], email


async def _new_project(client: AsyncClient, name: str = "Throwaway"):
    res = await client.post(
        "/projects",
        json={"code": f"T{uuid.uuid4().hex[:6]}", "name": name, "space_type": "external", "initial_modules": ["Mod"]},
    )
    assert res.status_code == 201, res.text
    return res.json()["project"]


async def _new_ticket(client: AsyncClient, project_id: str):
    res = await client.post(
        "/tickets", json={"project_id": project_id, "subject": "Something broke", "original_description": "Details here"}
    )
    assert res.status_code == 201, res.text
    return res.json()["ticket"]


@pytest.mark.asyncio
async def test_project_delete_removes_tickets_and_files_and_pauses_mailbox(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _new_project(client)
    ticket = await _new_ticket(client, project["id"])
    upload = await client.post(
        "/evidence/upload", data={"ticket_id": ticket["id"]}, files={"file": ("shot.png", PNG, "image/png")}
    )
    assert upload.status_code in (200, 201), upload.text
    async with TestSessionLocal() as db:
        key = (await db.execute(select(Attachment.storage_key).where(Attachment.ticket_id == uuid.UUID(ticket["id"])))).scalar_one()
        address = f"m{uuid.uuid4().hex[:6]}@opsdesk-test.com"
        db.add(SourceMailbox(mailbox_address=address, provider="webhook", project_id=uuid.UUID(project["id"]), connection={}))
        await db.commit()
    assert os.path.exists(vault_path(key))

    # Business Support configures projects, but does not get to destroy them
    await login_as(client, BS)
    assert (await client.delete(f"/projects/{project['id']}")).status_code == 403

    await login_as(client, ADMIN)
    deleted = await client.delete(f"/projects/{project['id']}")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted_tickets"] == 1
    assert not os.path.exists(vault_path(key))
    assert (await client.get(f"/tickets/{ticket['id']}")).status_code == 404
    async with TestSessionLocal() as db:
        mailbox = (await db.execute(select(SourceMailbox).where(SourceMailbox.mailbox_address == address))).scalar_one()
        assert mailbox.is_active is False and mailbox.project_id is None
    assert (await client.get("/audit-logs/verify")).json()["verified"] is True


@pytest.mark.asyncio
async def test_statuses_in_use_cannot_be_deleted(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _new_project(client)
    ticket = await _new_ticket(client, project["id"])
    status_id = (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]["status"]["id"]
    assert (await client.delete(f"/statuses/{status_id}")).status_code == 400
    # A status that another one moves its tickets to
    name = f"Target {uuid.uuid4().hex[:6]}"
    source = {"name": f"Source {name}", "client_label": "x", "auto_close_hours": 5, "auto_target_status_name": name}
    for body in ({"name": name, "client_label": "x"}, source):
        assert (await client.post("/statuses", json=body)).status_code == 201
    closed = next(s for s in (await client.get("/statuses")).json()["data"] if s["name"] == name)
    refused = await client.delete(f"/statuses/{closed['id']}")
    assert refused.status_code == 400 and "automatically" in refused.json()["detail"]
    await login_as(client, JUNIOR)
    assert (await client.delete(f"/statuses/{closed['id']}")).status_code == 403


@pytest.mark.asyncio
async def test_roles_in_use_cannot_be_deleted(client: AsyncClient):
    await login_as(client, ADMIN)
    slug = f"tmp_{uuid.uuid4().hex[:6]}"
    created = await client.post(
        "/rbac/roles",
        json={"slug": slug, "name": slug, "dashboard_archetype": "developer", "hierarchy_rank": 15, "permission_keys": []},
    )
    role = (await _roles(client))[slug]
    assert created.status_code == 201
    user_id, _ = await _new_user(client, role)
    assert (await client.delete(f"/rbac/roles/{role['id']}")).status_code == 400
    # The same when it is only a role inside a project
    junior = (await _roles(client))["junior_dev"]
    assert (await client.patch(f"/rbac/users/{user_id}", json={"role_id": junior["id"]})).status_code == 200
    project = await _new_project(client)
    assigned = await client.post(
        f"/projects/{project['id']}/members", json={"user_id": user_id, "project_role_id": role["id"]}
    )
    assert assigned.status_code in (200, 201), assigned.text
    assert (await client.delete(f"/rbac/roles/{role['id']}")).status_code == 400
    assert (await client.delete(f"/projects/{project['id']}")).status_code == 200
    assert (await client.delete(f"/rbac/roles/{role['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_user_delete_rules(client: AsyncClient):
    await login_as(client, ADMIN)
    me = await _user(client, ADMIN)
    assert (await client.delete(f"/rbac/users/{me['id']}")).status_code == 400
    roles = await _roles(client)
    admin_id, admin_email = await _new_user(client, roles["admin"])
    victim_id, victim_email = await _new_user(client, roles["junior_dev"])
    project = await _new_project(client)

    await login_as(client, admin_email)
    assert (await client.delete(f"/rbac/users/{me['id']}")).status_code == 403  # outranks the actor

    # A deleted person's session stops working and their tickets keep the name
    await login_as(client, ADMIN)
    assert (await client.post(f"/projects/{project['id']}/members", json={"user_id": victim_id})).status_code in (200, 201)
    await login_as(client, victim_email)
    ticket = await _new_ticket(client, project["id"])
    victim_cookies = dict(client.cookies)
    await login_as(client, admin_email)
    assert (await client.delete(f"/rbac/users/{victim_id}")).status_code == 200
    detail = (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]
    assert detail["raised_by_name"] == "Temp Person"
    client.cookies.clear()
    client.cookies.update(victim_cookies)
    assert (await client.get("/auth/me")).status_code == 401
    await login_as(client, ADMIN)
    assert (await client.delete(f"/rbac/users/{admin_id}")).status_code == 200


@pytest.mark.asyncio
async def test_personal_permissions_cannot_escalate(client: AsyncClient):
    await login_as(client, ADMIN)
    roles = await _roles(client)
    _, admin_email = await _new_user(client, roles["admin"])
    junior_id, junior_email = await _new_user(client, roles["junior_dev"])
    client_user = await _user(client, CLIENT)

    unknown = await client.patch(f"/rbac/users/{junior_id}", json={"granted_permissions": ["no:such"]})
    assert unknown.status_code == 400
    # Client accounts stay inside the client portal, whoever asks
    for_client = await client.patch(
        f"/rbac/users/{client_user['id']}", json={"granted_permissions": ["project:view_internal"]}
    )
    assert for_client.status_code == 400

    # An Admin holds no role:manage, so cannot hand it out
    await login_as(client, admin_email)
    refused = await client.patch(f"/rbac/users/{junior_id}", json={"granted_permissions": ["role:manage"]})
    assert refused.status_code == 403
    granted = await client.patch(f"/rbac/users/{junior_id}", json={"granted_permissions": ["team:manage"]})
    assert granted.status_code == 200, granted.text

    await login_as(client, junior_email)
    assert "team:manage" in (await client.get("/auth/me")).json()["user"]["permissions"]
    # Not through the self-service routes
    await client.patch("/auth/preferences", json={"granted_permissions": ["user:manage"]})
    await client.patch("/auth/profile", json={"granted_permissions": ["user:manage"]})
    assert "user:manage" not in (await client.get("/auth/me")).json()["user"]["permissions"]

    # Forced into the database, staff permissions still have no effect on a client
    async with TestSessionLocal() as db:
        person = (await db.execute(select(User).where(User.email == CLIENT))).scalar_one()
        person.granted_permissions = ["project:view_internal", "user:manage"]
        await db.commit()
    await login_as(client, CLIENT)
    assert {p["code"] for p in (await client.get("/projects")).json()["data"]} == {"EXTA"}
    assert (await client.get("/rbac/users")).status_code == 403
    async with TestSessionLocal() as db:
        person = (await db.execute(select(User).where(User.email == CLIENT))).scalar_one()
        person.granted_permissions = []
        await db.commit()


@pytest.mark.asyncio
async def test_project_address_details_and_client_view(client: AsyncClient):
    await login_as(client, ADMIN)
    project = await _new_project(client, "Harbour Works")
    twin = await _new_project(client, "Harbour works!")
    assert (project["slug"], twin["slug"]) == ("harbour-works", "harbour-works-2")
    renamed = await client.patch(f"/projects/{twin['id']}", json={"name": "Harbour Yard"})
    assert renamed.json()["project"]["slug"] == "harbour-yard"
    assert (await client.get("/projects/harbour-works-2")).status_code == 404
    await _new_ticket(client, twin["id"])
    detail = (await client.get("/projects/harbour-yard")).json()["project"]
    assert detail["stats"]["open"] == 1 and detail["health_summary"] is None

    await login_as(client, JUNIOR)
    assert (await client.get("/projects/harbour-yard")).status_code == 403
    await login_as(client, CLIENT)
    own = (await client.get("/projects/external-alpha")).json()["project"]
    assert own["space_type"] is None and own["recent_meetings"] == [] and own["stats"]["blocked"] == 0
    schema = (await client.get(f"/projects/{own['id']}/ticket-schema")).json()
    assert schema["project"]["space_type"] is None
    await login_as(client, ADMIN)
    for p in (project, twin):
        assert (await client.delete(f"/projects/{p['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_comment_and_note_delete_rules(client: AsyncClient):
    await login_as(client, ADMIN)
    project_id = (await client.get("/projects/external-alpha")).json()["project"]["id"]
    ticket = await _new_ticket(client, project_id)
    path = f"/tickets/{ticket['id']}/comments"
    public = (await client.post(path, json={"content": "Hello", "visibility": "client_public"})).json()["comment_id"]
    internal = (await client.post(path, json={"content": "Hidden", "visibility": "dev_internal"})).json()["comment_id"]

    await login_as(client, CLIENT)
    assert (await client.delete(f"{path}/{internal}")).status_code == 404  # not even its existence is revealed
    assert (await client.delete(f"{path}/{public}")).status_code == 403
    mine = (await client.post(path, json={"content": "Mine"})).json()["comment_id"]
    shown = {c["id"]: c["can_delete"] for c in (await client.get(f"/tickets/{ticket['id']}")).json()["ticket"]["comments"]}
    assert shown == {public: False, mine: True}
    assert (await client.delete(f"{path}/{mine}")).status_code == 200

    await login_as(client, JUNIOR)
    assert (await client.delete(f"{path}/{public}")).status_code == 403
    notes = f"/projects/{project_id}/meeting-notes"
    assert (await client.delete(f"{notes}/{uuid.uuid4()}")).status_code == 403
    await login_as(client, BS)
    assert (await client.delete(f"{path}/{public}")).status_code == 200
    assert (await client.delete(f"{notes}/{uuid.uuid4()}")).status_code == 404


@pytest.mark.asyncio
async def test_list_filters(client: AsyncClient):
    await login_as(client, ADMIN)
    staff = (await client.get("/rbac/users?exclude_archetype=client")).json()["data"]
    assert staff and all(u["role"]["dashboard_archetype"] != "client" for u in staff)
    projects = {p["code"]: p for p in (await client.get("/projects")).json()["data"]}
    free = {u["email"] for u in (await client.get(f"/rbac/users?eligible_for_project_id={projects['EXTA']['id']}")).json()["data"]}
    assert CLIENT not in free and JUNIOR in free
    internal = {u["email"] for u in (await client.get(f"/rbac/users?eligible_for_project_id={projects['INT']['id']}")).json()["data"]}
    assert CLIENT not in internal and JUNIOR in internal
    teams = (await client.get(f"/rbac/teams?exclude_project_id={projects['EXTA']['id']}")).json()["data"]
    assert "Test Squad" not in {t["name"] for t in teams}
    hub = (await client.get("/dashboards/business-support?space_type=internal")).json()["projects"]
    assert hub and {p["space_type"] for p in hub} == {"internal"}
