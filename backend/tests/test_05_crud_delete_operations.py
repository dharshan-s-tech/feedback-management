import uuid
import pytest
from httpx import AsyncClient
from tests.conftest import login_as


@pytest.mark.asyncio
async def test_crud_delete_endpoints_across_domains(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    suffix = uuid.uuid4().hex[:6]

    # 1. Create & delete custom role (while protecting system defaults)
    roles = (await client.get("/rbac/roles")).json()["data"]
    admin_role = next(r for r in roles if r["slug"] == "admin")
    sys_del = await client.delete(f"/rbac/roles/{admin_role['id']}")
    assert sys_del.status_code == 400

    custom_role = (
        await client.post(
            "/rbac/roles",
            json={
                "slug": f"temp_role_{suffix}",
                "name": f"Temp Role {suffix}",
                "dashboard_archetype": "developer",
                "ticket_form_mode": "developer",
                "hierarchy_rank": 25,
                "permission_keys": ["ticket:create_internal"],
            },
        )
    ).json()["role"]
    del_role = await client.delete(f"/rbac/roles/{custom_role['id']}")
    assert del_role.status_code == 200

    # 2. Create & delete temporary user
    junior_role = next(r for r in roles if r["slug"] == "junior_dev")
    created_user = (
        await client.post(
            "/rbac/users",
            json={
                "name": f"Temp User {suffix}",
                "email": f"temp_{suffix}@opsdesk-test.com",
                "role_id": junior_role["id"],
                "seniority": "junior",
            },
        )
    ).json()
    assert (await client.delete(f"/rbac/users/{created_user['user_id']}")).status_code == 200

    # 3. Create & delete temporary team
    team_res = (
        await client.post("/rbac/teams", json={"name": f"Temp Team {suffix}", "team_type": "developer"})
    ).json()
    assert (await client.delete(f"/rbac/teams/{team_res['team_id']}")).status_code == 200

    # 4. Create & delete workflow status
    ws_res = (
        await client.post(
            "/statuses",
            json={"name": f"Temp Status {suffix}", "client_label": "In Progress", "is_closed": False, "is_aging": True},
        )
    ).json()["workflow_status"]
    assert (await client.delete(f"/statuses/{ws_res['id']}")).status_code == 200

    # 5. Create & delete source mailbox
    mb_addr = f"temp-{suffix}@opsdesk-test.com"
    assert (
        await client.post("/notifications/mailboxes", json={"provider": "gmail_oauth", "mailbox_address": mb_addr})
    ).status_code == 200
    mbs = (await client.get("/notifications/mailboxes")).json()["data"]
    mb_id = next(m["id"] for m in mbs if m["mailbox_address"] == mb_addr)
    assert (await client.delete(f"/notifications/mailboxes/{mb_id}")).status_code == 200

    # 6. Project + module + category + email route + meeting note + comment + project cascade delete
    proj = (
        await client.post(
            "/projects",
            json={
                "code": f"DEL{suffix[:4].upper()}",
                "name": f"Delete Test {suffix}",
                "space_type": "external",
                "initial_modules": ["Temp Mod"],
                "initial_categories": ["Temp Cat"],
            },
        )
    ).json()["project"]
    pid = proj["id"]

    mods = (await client.get(f"/projects/{pid}/modules")).json()["data"]
    cats = (await client.get(f"/projects/{pid}/categories")).json()["data"]

    route = (
        await client.put(
            f"/projects/{pid}/email-routes",
            json={
                "module_id": mods[0]["id"],
                "leader_name": "Temp Lead",
                "to_emails": ["lead@opsdesk-test.com"],
                "cc_emails": [],
            },
        )
    ).json()
    assert (await client.delete(f"/projects/{pid}/email-routes/{route['id']}")).status_code == 200

    mn = (
        await client.post(
            f"/projects/{pid}/meeting-notes",
            json={"title": "Sync Note", "attendees": ["A"], "summary": "Discussed scope", "ticket_ids": []},
        )
    ).json()
    assert (await client.delete(f"/projects/{pid}/meeting-notes/{mn['meeting_note_id']}")).status_code == 200

    # Ticket + comment deletion
    t_res = (
        await client.post(
            "/tickets",
            json={
                "project_id": pid,
                "module_id": mods[0]["id"],
                "category_id": cats[0]["id"],
                "subject": "Delete comment check",
                "original_description": "Testing delete endpoints",
                "severity": "low",
            },
        )
    ).json()["ticket"]
    c_res = (
        await client.post(
            f"/tickets/{t_res['id']}/comments",
            json={"content": "Temporary comment", "visibility": "client_public"},
        )
    ).json()
    assert (await client.delete(f"/tickets/{t_res['id']}/comments/{c_res['comment_id']}")).status_code == 200

    # Delete module & category
    assert (await client.delete(f"/projects/{pid}/modules/{mods[0]['id']}")).status_code == 200
    assert (await client.delete(f"/projects/{pid}/categories/{cats[0]['id']}")).status_code == 200

    # Delete project cleanly
    assert (await client.delete(f"/projects/{pid}")).status_code == 200
