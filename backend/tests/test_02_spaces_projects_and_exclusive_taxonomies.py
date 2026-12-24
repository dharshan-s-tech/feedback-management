import uuid
import pytest
from httpx import AsyncClient
from tests.conftest import login_as


@pytest.mark.asyncio
async def test_client_space_and_project_isolation(client: AsyncClient):
    await login_as(client, "clienta@opsdesk-test.com")
    proj_res = await client.get("/projects")
    assert proj_res.status_code == 200
    codes = {p["code"] for p in proj_res.json()["data"]}
    assert codes == {"EXTA"}

    await login_as(client, "superadmin@opsdesk-test.com")
    all_projects = (await client.get("/projects")).json()["data"]
    p_int = next(p for p in all_projects if p["code"] == "INT")
    p_ext_b = next(p for p in all_projects if p["code"] == "EXTB")
    p_ext_a = next(p for p in all_projects if p["code"] == "EXTA")

    await login_as(client, "clienta@opsdesk-test.com")
    assert (await client.get(f"/projects/{p_int['id']}")).status_code == 403
    assert (await client.get(f"/projects/{p_ext_b['id']}")).status_code == 403
    assert (await client.get(f"/projects/{p_ext_a['id']}")).status_code == 200


@pytest.mark.asyncio
async def test_client_cannot_be_assigned_to_internal_project(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    all_projects = (await client.get("/projects")).json()["data"]
    p_int = next(p for p in all_projects if p["code"] == "INT")
    users = (await client.get("/rbac/users")).json()["data"]
    client_a = next(u for u in users if u["email"] == "clienta@opsdesk-test.com")

    res = await client.post(f"/projects/{p_int['id']}/members", json={"user_id": client_a["id"]})
    assert res.status_code == 400


@pytest.mark.asyncio
async def test_project_exclusive_modules_and_client_schema_filtering(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    all_projects = (await client.get("/projects")).json()["data"]
    p_ext_a = next(p for p in all_projects if p["code"] == "EXTA")
    p_ext_b = next(p for p in all_projects if p["code"] == "EXTB")

    admin_schema = (await client.get(f"/projects/{p_ext_a['id']}/ticket-schema")).json()
    assert any(m["name"] == "Internal Infra A" for m in admin_schema["modules"])

    b_mods = (await client.get(f"/projects/{p_ext_b['id']}/modules")).json()["data"]
    b_mod_id = b_mods[0]["id"]

    await login_as(client, "clienta@opsdesk-test.com")
    client_schema = (await client.get(f"/projects/{p_ext_a['id']}/ticket-schema")).json()
    assert client_schema["form_mode"] == "client"
    assert not any(m["name"] == "Internal Infra A" for m in client_schema["modules"])

    bad_ticket = await client.post(
        "/tickets",
        json={
            "project_id": p_ext_a["id"],
            "module_id": b_mod_id,
            "severity": "high",
            "subject": f"Cross-project module test {uuid.uuid4().hex[:4]}",
            "original_description": "Should be rejected",
        },
    )
    assert bad_ticket.status_code == 400


@pytest.mark.asyncio
async def test_super_admin_dynamic_space_permissions_and_client_space_hiding(client: AsyncClient):
    # Client responses never reveal space_type (internal/external)
    await login_as(client, "clienta@opsdesk-test.com")
    c_projects = (await client.get("/projects")).json()["data"]
    assert len(c_projects) == 1
    assert c_projects[0]["space_type"] is None

    # Junior dev initially sees only EXTA (assigned via Test Squad team)
    await login_as(client, "junior@opsdesk-test.com")
    dev_codes_before = {p["code"] for p in (await client.get("/projects")).json()["data"]}
    assert dev_codes_before == {"EXTA"}

    # Super Admin grants Junior Dev direct space permission to see Internal Space projects
    await login_as(client, "superadmin@opsdesk-test.com")
    users = (await client.get("/rbac/users")).json()["data"]
    dev_user = next(u for u in users if u["email"] == "junior@opsdesk-test.com")

    grant_int = await client.patch(
        f"/rbac/users/{dev_user['id']}",
        json={"granted_permissions": ["project:view_internal"]},
    )
    assert grant_int.status_code == 200, grant_int.text

    await login_as(client, "junior@opsdesk-test.com")
    dev_codes_internal = {p["code"] for p in (await client.get("/projects")).json()["data"]}
    assert dev_codes_internal == {"INT", "EXTA"}

    # Super Admin grants Junior Dev role-level project:view_external too
    await login_as(client, "superadmin@opsdesk-test.com")
    roles = (await client.get("/rbac/roles")).json()["data"]
    junior_role = next(r for r in roles if r["slug"] == "junior_dev")
    orig_perms = list(junior_role["permissions"])
    role_patch = await client.patch(
        f"/rbac/roles/{junior_role['id']}",
        json={"permission_keys": orig_perms + ["project:view_external"]},
    )
    assert role_patch.status_code == 200, role_patch.text

    await login_as(client, "junior@opsdesk-test.com")
    dev_codes_all = {p["code"] for p in (await client.get("/projects")).json()["data"]}
    assert dev_codes_all == {"INT", "EXTA", "EXTB"}

    # Restore original dev permissions
    await login_as(client, "superadmin@opsdesk-test.com")
    await client.patch(f"/rbac/users/{dev_user['id']}", json={"granted_permissions": []})
    await client.patch(f"/rbac/roles/{junior_role['id']}", json={"permission_keys": orig_perms})


@pytest.mark.asyncio
async def test_project_slug_lookup_and_uniqueness(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    res = await client.get("/projects/external-alpha")
    assert res.status_code == 200, res.text
    proj = res.json()["project"]
    assert proj["code"] == "EXTA"
    assert proj["slug"] == "external-alpha"

    # Lookup by UUID still works seamlessly too
    res_uuid = await client.get(f"/projects/{proj['id']}")
    assert res_uuid.status_code == 200
    assert res_uuid.json()["project"]["slug"] == "external-alpha"

    # Creating projects with matching slugified names auto-deduplicates cleanly
    p1 = await client.post("/projects", json={"code": "SLG1", "name": "Fortress Portal", "space_type": "external"})
    p2 = await client.post("/projects", json={"code": "SLG2", "name": "Fortress! Portal", "space_type": "external"})
    assert p1.status_code == 201 and p2.status_code == 201
    assert p1.json()["project"]["slug"] == "fortress-portal"
    assert p2.json()["project"]["slug"] == "fortress-portal-2"

    await client.delete(f"/projects/{p1.json()['project']['id']}")
    await client.delete(f"/projects/{p2.json()['project']['id']}")
