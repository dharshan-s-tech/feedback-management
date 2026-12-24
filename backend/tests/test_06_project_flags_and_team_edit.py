import uuid
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.models import Project, Team, User
from tests.conftest import TestSessionLocal, login_as


@pytest.mark.asyncio
async def test_project_flags_sync_and_edit_team(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    suffix = uuid.uuid4().hex[:6]

    # 1. Existing projects from fixture have sequential integer project_flag values
    projects = (await client.get("/projects")).json()["data"]
    assert len(projects) >= 3
    flags = [p["project_flag"] for p in projects]
    assert flags == sorted(flags)
    assert all(isinstance(f, int) and f >= 1 for f in flags)

    # 2. Create two users and a team, verify auto project_flag and editing
    roles = (await client.get("/rbac/roles")).json()["data"]
    junior_role = next(r for r in roles if r["slug"] == "junior_dev")
    lead_role = next(r for r in roles if r["slug"] == "lead_dev")

    u1_id = (
        await client.post(
            "/rbac/users",
            json={
                "name": f"Flag User One {suffix}",
                "email": f"flag1_{suffix}@opsdesk-test.com",
                "role_id": junior_role["id"],
                "seniority": "junior",
            },
        )
    ).json()["user_id"]
    u2_id = (
        await client.post(
            "/rbac/users",
            json={
                "name": f"Flag User Two {suffix}",
                "email": f"flag2_{suffix}@opsdesk-test.com",
                "role_id": lead_role["id"],
                "seniority": "lead",
            },
        )
    ).json()["user_id"]

    new_proj = (
        await client.post(
            "/projects",
            json={
                "code": f"FLG{suffix[:3].upper()}",
                "name": f"Flagged Project {suffix}",
                "space_type": "internal",
            },
        )
    ).json()["project"]
    pid = new_proj["id"]
    pflag = new_proj["project_flag"]
    assert pflag > max(flags)

    # Create team with User One only
    team_id = (
        await client.post(
            "/rbac/teams",
            json={
                "name": f"Flag Squad {suffix}",
                "team_type": "developer",
                "description": "Initial scope",
                "member_user_ids": [u1_id],
            },
        )
    ).json()["team_id"]

    # Assign team to project -> Team and User One both receive [pflag] in DB
    assert (await client.post(f"/projects/{pid}/teams", json={"team_id": team_id})).status_code == 200

    teams_for_flag = (await client.get(f"/rbac/teams?project_flag={pflag}")).json()["data"]
    assert any(t["id"] == team_id and pflag in t["project_flags"] for t in teams_for_flag)

    users_for_flag = (await client.get(f"/rbac/users?project_flag={pflag}")).json()["data"]
    assert [u["id"] for u in users_for_flag] == [u1_id]
    assert users_for_flag[0]["project_flags"] == [pflag]

    # 3. Edit team: rename, switch type/description/lead, replace members ([u1] -> [u2])
    edit_res = await client.patch(
        f"/rbac/teams/{team_id}",
        json={
            "name": f"Edited Squad {suffix}",
            "team_type": "qa",
            "description": "Updated QA coverage",
            "lead_user_id": u2_id,
            "member_user_ids": [u2_id],
        },
    )
    assert edit_res.status_code == 200, edit_res.text

    teams_after = (await client.get("/rbac/teams")).json()["data"]
    edited_team = next(t for t in teams_after if t["id"] == team_id)
    assert edited_team["name"] == f"Edited Squad {suffix}"
    assert edited_team["team_type"] == "qa"
    assert edited_team["description"] == "Updated QA coverage"
    assert edited_team["lead_user_id"] == u2_id
    assert edited_team["project_flags"] == [pflag]
    assert len(edited_team["members"]) == 1
    assert edited_team["members"][0]["user_id"] == u2_id
    assert edited_team["members"][0]["team_role"] == "lead"

    # After swapping team membership, User One loses pflag and User Two gains pflag in PostgreSQL
    async with TestSessionLocal() as db:
        db_proj = (await db.execute(select(Project).where(Project.id == uuid.UUID(pid)))).scalar_one()
        db_team = (await db.execute(select(Team).where(Team.id == uuid.UUID(team_id)))).scalar_one()
        db_u1 = (await db.execute(select(User).where(User.id == uuid.UUID(u1_id)))).scalar_one()
        db_u2 = (await db.execute(select(User).where(User.id == uuid.UUID(u2_id)))).scalar_one()
        assert db_proj.project_flag == pflag
        assert db_team.project_flags == [pflag]
        assert db_u1.project_flags == []
        assert db_u2.project_flags == [pflag]

    # 4. Updating project_flag updates Team & User DB flags automatically; duplicate flag rejected
    assert (await client.patch(f"/projects/{pid}", json={"project_flag": 999})).status_code == 200
    assert (await client.patch(f"/projects/{projects[0]['id']}", json={"project_flag": 999})).status_code == 400

    # Assign User One directly -> both User One and User Two show flag 999
    assert (await client.post(f"/projects/{pid}/members", json={"user_id": u1_id})).status_code == 200
    users_999 = (await client.get("/rbac/users?project_flag=999")).json()["data"]
    assert {u["id"] for u in users_999} == {u1_id, u2_id}

    # Deleting the team removes team-derived flag 999 from User Two while User One keeps direct assignment
    assert (await client.delete(f"/rbac/teams/{team_id}")).status_code == 200
    users_999_after = (await client.get("/rbac/users?project_flag=999")).json()["data"]
    assert [u["id"] for u in users_999_after] == [u1_id]

    # Cleanup
    assert (await client.delete(f"/projects/{pid}")).status_code == 200
    assert (await client.delete(f"/rbac/users/{u1_id}")).status_code == 200
    assert (await client.delete(f"/rbac/users/{u2_id}")).status_code == 200


@pytest.mark.asyncio
async def test_team_edit_checks_people_and_keeps_what_is_left_out(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")
    users = (await client.get("/rbac/users")).json()["data"]
    staff = next(u["id"] for u in users if u["role"]["slug"] == "junior_dev")
    outsider = next(u["id"] for u in users if u["role"]["dashboard_archetype"] == "client")
    name = f"Squad {uuid.uuid4().hex[:6]}"
    created = await client.post("/rbac/teams", json={"name": name, "team_type": "qa", "member_user_ids": [staff]})
    url = f"/rbac/teams/{created.json()['team_id']}"

    assert (await client.patch(url, json={"member_user_ids": [outsider]})).status_code == 400
    assert (await client.patch(url, json={"member_user_ids": [str(uuid.uuid4())]})).status_code in (400, 404)
    assert (await client.post("/rbac/teams", json={"name": name.upper(), "team_type": "qa"})).status_code == 400
    assert (await client.patch(url, json={"description": "Nights"})).status_code == 200
    team = next(t for t in (await client.get("/rbac/teams")).json()["data"] if t["name"] == name)
    assert [m["user_id"] for m in team["members"]] == [staff] and team["description"] == "Nights"

    await login_as(client, "junior@opsdesk-test.com")
    assert (await client.patch(url, json={"name": "Mine"})).status_code == 403


@pytest.mark.asyncio
async def test_flag_numbers_continue_after_a_chosen_one_and_stay_internal(client: AsyncClient):
    await login_as(client, "superadmin@opsdesk-test.com")

    async def create(**extra):
        code = uuid.uuid4().hex[:8]
        return await client.post("/projects", json={"code": code, "name": code, "space_type": "internal", **extra})

    chosen = max(p["project_flag"] for p in (await client.get("/projects")).json()["data"]) + 50
    assert (await create(project_flag=chosen)).status_code == 201
    assert (await create(project_flag=chosen)).status_code == 400
    assert (await create(project_flag=0)).status_code == 422
    assert (await create()).json()["project"]["project_flag"] == chosen + 1

    await login_as(client, "clienta@opsdesk-test.com")
    assert all(p["project_flag"] is None for p in (await client.get("/projects")).json()["data"])
    assert (await client.get("/auth/me")).json()["user"]["project_flags"] == []
