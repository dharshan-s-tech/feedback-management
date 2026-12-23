"""Regression tests for access control, sessions and account recovery."""
import re
import uuid

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import settings
from app.core.security import get_redis, hash_password
from app.main import app
from app.models import EmailDeliveryLog, ProjectTeam, Role, Team, TeamMembership, User
from app.services.email_service import email_dispatcher
from tests.conftest import TestSessionLocal, login_as

PW = "TestPass@2026"


def _uid() -> str:
    return uuid.uuid4().hex[:8]


async def make_user(role_slug: str, **extra) -> User:
    async with TestSessionLocal() as db:
        role = (await db.execute(select(Role).where(Role.slug == role_slug))).scalar_one()
        user = User(
            name=f"U {role_slug}", email=f"{role_slug}_{_uid()}@opsdesk-test.com", initials="U",
            password_hash=hash_password(PW), role_id=role.id, **extra,
        )
        db.add(user)
        await db.commit()
        return user


@pytest_asyncio.fixture
async def other():
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver/api/v1") as ac:
        yield ac


async def project(client, code):
    return next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == code)


async def new_ticket(client, proj, **extra):
    res = await client.post(
        "/tickets",
        json={"project_id": proj["id"], "subject": "Regression", "original_description": "details", **extra},
    )
    assert res.status_code == 201, res.text
    return res.json()["ticket"]


async def role_id(client, slug):
    return next(r["id"] for r in (await client.get("/rbac/roles")).json()["data"] if r["slug"] == slug)


async def test_clients_cannot_read_staff_directories(client):
    await login_as(client, "clienta@opsdesk-test.com")
    for path in ("/rbac/users", "/rbac/roles", "/rbac/teams", "/rbac/permissions", "/notifications/provider"):
        assert (await client.get(path)).status_code == 403, path
    proj = await project(client, "EXTA")
    assert (await client.get(f"/projects/{proj['id']}/members")).status_code == 403


async def test_client_never_sees_internal_status_names(client):
    await login_as(client, "clienta@opsdesk-test.com")
    names = {s["name"] for s in (await client.get("/statuses")).json()["data"]}
    assert "Fixing in Progress" not in names and "Needs Clarification" in names


async def test_client_blocked_from_hidden_ticket_comments_and_evidence(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    t = await new_ticket(client, await project(client, "EXTA"), is_client_visible=False)
    up = await client.post("/evidence/upload", data={"ticket_id": t["id"]}, files={"file": ("a.txt", b"secret", "text/plain")})
    att = up.json()["attachment"]["id"]
    await login_as(client, "clienta@opsdesk-test.com")
    assert (await client.post(f"/tickets/{t['id']}/comments", json={"content": "x"})).status_code == 403
    assert (await client.get(f"/evidence/{att}/download-url")).status_code == 403
    again = await client.post("/evidence/upload", data={"ticket_id": t["id"]}, files={"file": ("a.txt", b"x", "text/plain")})
    assert again.status_code == 403


async def test_bulk_update_respects_project_boundaries_and_is_atomic(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    mine = await new_ticket(client, await project(client, "EXTA"))
    foreign = await new_ticket(client, await project(client, "EXTB"))
    await login_as(client, "junior@opsdesk-test.com")
    res = await client.post("/tickets/bulk-update", json={"ticket_ids": [mine["id"], foreign["id"]], "remarks": "pwned"})
    assert res.status_code == 403
    await login_as(client, "superadmin@opsdesk-test.com")
    for t in (mine, foreign):
        assert (await client.get(f"/tickets/{t['id']}")).json()["ticket"]["remarks"] is None


async def test_field_level_ticket_permissions(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    t = await new_ticket(client, await project(client, "EXTA"))
    detail = (await client.get(f"/tickets/{t['id']}")).json()["ticket"]
    await login_as(client, "junior@opsdesk-test.com")
    url = f"/tickets/{t['id']}"
    assert (await client.patch(url, json={"severity": "critical"})).status_code == 403
    assert (await client.patch(url, json={"client_status_note": "hi client"})).status_code == 403
    assert (await client.patch(url, json={"bs_translated_brief": "x"})).status_code == 403
    # The UI sends the full form: unchanged protected values must not block a permitted change
    ok = await client.patch(url, json={
        "severity": detail["severity"], "bs_translated_brief": "", "client_status_note": "",
        "is_blocked": True, "blocker_reason": "waiting for logs",
    })
    assert ok.status_code == 200, ok.text
    assert (await client.get("/tickets/export.xlsx")).status_code == 403


async def test_status_of_another_project_and_client_owner_are_rejected(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    a, b = await project(client, "EXTA"), await project(client, "EXTB")
    st = await client.post("/statuses", json={"name": "Beta only", "project_id": b["id"]})
    t = await new_ticket(client, a)
    res = await client.patch(f"/tickets/{t['id']}", json={"status_id": st.json()["workflow_status"]["id"]})
    assert res.status_code == 404
    customer = next(u for u in (await client.get("/rbac/users")).json()["data"] if u["email"].startswith("clienta@"))
    assert (await client.patch(f"/tickets/{t['id']}", json={"action_owner_id": customer["id"]})).status_code == 400


async def test_explicit_null_clears_a_deadline(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    t = await new_ticket(client, await project(client, "EXTA"), deadline_date="2030-01-01")
    assert (await client.patch(f"/tickets/{t['id']}", json={"deadline_date": None})).status_code == 200
    assert (await client.get(f"/tickets/{t['id']}")).json()["ticket"]["deadline_date"] is None


async def test_member_of_two_teams_on_one_project(client):
    dev = await make_user("junior_dev")
    async with TestSessionLocal() as db:
        from app.models import Project

        proj = (await db.execute(select(Project).where(Project.code == "EXTB"))).scalar_one()
        for _ in range(2):
            team = Team(name=f"T {_uid()}", team_type="developer")
            db.add(team)
            await db.flush()
            db.add_all([TeamMembership(team_id=team.id, user_id=dev.id), ProjectTeam(project_id=proj.id, team_id=team.id)])
        await db.commit()
    await login_as(client, dev.email)
    assert (await client.get(f"/projects/{proj.id}")).status_code == 200


async def test_admin_cannot_escalate(client):
    admin = await make_user("admin")
    async with TestSessionLocal() as db:
        boss = (await db.execute(select(User).where(User.email == "superadmin@opsdesk-test.com"))).scalar_one()
        role = (await db.execute(select(Role).where(Role.slug == "super_admin"))).scalar_one()
        # A super admin who happens to "report to" the admin must stay out of reach
        victim = User(name="SA2", email=f"sa2_{_uid()}@opsdesk-test.com", initials="S", password_hash=boss.password_hash,
                      role_id=role.id, reports_to_id=admin.id, is_active=True)
        db.add(victim)
        await db.commit()
    await login_as(client, admin.email)
    assert (await client.patch(f"/rbac/users/{victim.id}", json={"is_active": False})).status_code == 403
    assert (await client.post(f"/rbac/users/{victim.id}/reset-password")).status_code == 403
    sa_role, client_role = await role_id(client, "super_admin"), await role_id(client, "client")
    dev = await make_user("junior_dev")
    proj = await project(client, "EXTA")
    for bad, code in ((sa_role, 403), (client_role, 400)):
        res = await client.post(f"/projects/{proj['id']}/members", json={"user_id": str(dev.id), "project_role_id": bad})
        assert res.status_code == code, res.text


async def test_last_super_admin_is_protected(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    users = (await client.get("/rbac/users")).json()["data"]
    me = next(u for u in users if u["email"] == "superadmin@opsdesk-test.com")
    for u in users:
        if u["role"]["slug"] == "super_admin" and u["id"] != me["id"]:
            assert (await client.patch(f"/rbac/users/{u['id']}", json={"is_active": False})).status_code == 200
    assert (await client.patch(f"/rbac/users/{me['id']}", json={"is_active": False})).status_code == 400
    assert (await client.patch(f"/rbac/users/{me['id']}", json={"role_id": await role_id(client, "client")})).status_code == 400


async def test_created_user_gets_one_time_password(client, other):
    await login_as(client, "superadmin@opsdesk-test.com")
    email = f"tmp_{_uid()}@opsdesk-test.com"
    res = await client.post("/rbac/users", json={"name": "Temp User", "email": email, "role_id": await role_id(client, "junior_dev")})
    first = res.json()["temporary_password"]
    await login_as(other, email, first)
    second = (await client.post(f"/rbac/users/{res.json()['user_id']}/reset-password")).json()["temporary_password"]
    assert (await other.get("/auth/me")).status_code == 401  # old session ended
    await login_as(other, email, second)


async def test_password_change_signs_out_other_devices(client, other):
    user = await make_user("junior_dev")
    await login_as(client, user.email)
    await login_as(other, user.email)
    res = await client.post("/auth/change-password", json={"current_password": PW, "new_password": "Another#Pass77"})
    assert res.status_code == 200
    assert (await client.get("/auth/me")).status_code == 200
    assert (await other.get("/auth/me")).status_code == 401
    assert (await other.post("/auth/refresh")).status_code == 401


async def test_refresh_rotation_and_replay_detection(client):
    user = await make_user("junior_dev")
    await login_as(client, user.email)
    stolen = client.cookies["refresh_token"]
    assert (await client.post("/auth/refresh")).status_code == 200
    assert client.cookies["refresh_token"] != stolen
    # Pretend the grace window for parallel tabs has passed
    import jwt

    jti = jwt.decode(stolen, options={"verify_signature": False})["jti"]
    await get_redis().set(f"rotated_jti:{jti}", 1)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver/api/v1") as thief:
        res = await thief.post("/auth/refresh", headers={"Cookie": f"refresh_token={stolen}"})
    assert res.status_code == 401
    assert (await client.get("/auth/me")).status_code == 401


async def test_password_reset_flow_is_single_use_and_scrubbed(client, monkeypatch):
    user = await make_user("client")
    sent = {}
    original = email_dispatcher.dispatch_and_log

    async def capture(db, **kw):
        sent.update(kw)
        return await original(db, **kw)

    monkeypatch.setattr(email_dispatcher, "dispatch_and_log", capture)
    known = await client.post("/auth/forgot-password", json={"email": user.email})
    unknown = await client.post("/auth/forgot-password", json={"email": "nobody@opsdesk-test.com"})
    assert known.json() == unknown.json()
    token = re.search(r"#token=(\S+)", sent["body_text"]).group(1)

    async with TestSessionLocal() as db:
        logs = (await db.execute(select(EmailDeliveryLog).where(EmailDeliveryLog.event_type == "password_reset"))).scalars().all()
        assert logs and all(token not in log.body_text for log in logs)

    # A reset token is not an access token
    assert (await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401
    body = {"token": token, "new_password": "Fresh#Password9"}
    assert (await client.post("/auth/reset-password", json=body)).status_code == 200
    assert (await client.post("/auth/reset-password", json=body)).status_code == 400
    await login_as(client, user.email, "Fresh#Password9")


async def test_login_is_throttled_per_account_across_ips(client, monkeypatch):
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MINUTE", 0)
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_ACCOUNT", 3)
    user = await make_user("client")
    codes = [
        (await client.post("/auth/login", json={"identifier": user.email, "password": "wrong-one"})).status_code
        for _ in range(4)
    ]
    assert codes == [401, 401, 401, 429]


async def test_weak_password_is_rejected(client):
    res = await client.post("/auth/register", json={"name": "Weak", "email": f"w{_uid()}@opsdesk-test.com", "password": "short"})
    assert res.status_code == 422


async def test_setup_requires_token_when_configured(client, monkeypatch):
    body = {"name": "Intruder", "email": "x@opsdesk-test.com", "password": "Intruder#Pass1"}
    monkeypatch.setattr(settings, "SETUP_TOKEN", "correct-horse-battery")
    assert (await client.post("/auth/setup-admin", json=body)).status_code == 403
    assert (await client.post("/auth/setup-admin", json={**body, "setup_token": "correct-horse-battery"})).status_code == 409
