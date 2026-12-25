"""Broken or hostile input gets a clear answer, never a server error."""
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.main import handle_database_error
from tests.conftest import login_as

ADMIN = "superadmin@opsdesk-test.com"


@pytest.mark.asyncio
async def test_null_characters_are_refused(client: AsyncClient):
    await login_as(client, ADMIN)
    for path in ("/tickets", "/tickets/sla-alerts", "/tickets/survey-charts", "/audit-logs", "/notifications/email-logs"):
        assert (await client.get(f"{path}?search=%00")).status_code == 400, path
    assert (await client.post("/rbac/teams", json={"name": "a\x00b", "team_type": "qa"})).status_code == 400
    assert (await client.patch("/auth/profile", json={"name": "a\x00b"})).status_code == 400


@pytest.mark.asyncio
async def test_unreadable_body_is_a_clear_error_and_input_is_not_sent_back(client: AsyncClient):
    for path in ("/webhooks/email/inbound", "/auth/login"):
        assert (await client.post(path, content=b"\xff{")).status_code == 422, path
    res = await client.post("/auth/login", json={"password": {"secret": "hunter2hunter2"}})
    assert res.status_code == 422 and "hunter2" not in res.text
    assert all(problem["msg"] and problem["loc"] for problem in res.json()["detail"])


@pytest.mark.asyncio
async def test_export_limit_counts_per_account(client: AsyncClient, monkeypatch):
    await login_as(client, ADMIN)
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_EXPORT_PER_MINUTE", 1)
    first = await client.get("/tickets/export.xlsx")
    assert first.status_code in (200, 429)  # another test may have used this minute
    assert (await client.get("/tickets/export.xlsx")).status_code == 429
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", False)
    name = f"exp_{uuid.uuid4().hex[:6]}"
    role = next(r for r in (await client.get("/rbac/roles")).json()["data"] if r["slug"] == "business_support")
    user = {"name": name, "email": f"{name}@opsdesk-test.com", "role_id": role["id"], "password": "Another#Pass123", "seniority": "junior"}
    assert (await client.post("/rbac/users", json=user)).status_code == 201
    await login_as(client, user["email"], "Another#Pass123")
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    assert (await client.get("/tickets/export.xlsx")).status_code == 200
    client.cookies.clear()
    assert (await client.get("/tickets/export.xlsx")).status_code == 401


@pytest.mark.asyncio
async def test_other_database_errors_are_not_blamed_on_the_caller():
    lost = OperationalError("SELECT 1", {}, Exception("connection lost"))
    with pytest.raises(OperationalError):
        await handle_database_error(None, lost)
