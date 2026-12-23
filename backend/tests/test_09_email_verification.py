"""Self-registered accounts and changed addresses must be confirmed by email."""
import re
import uuid

import pytest_asyncio

from app.core.config import settings
from app.services.email_service import email_dispatcher
from tests.conftest import login_as
from tests.test_06_authorization_and_sessions import PW, make_user


@pytest_asyncio.fixture
async def mails(monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_EMAIL_VERIFICATION", True)
    sent = []
    original = email_dispatcher.dispatch_and_log

    async def capture(db, **kw):
        sent.append(kw)
        return await original(db, **kw)

    monkeypatch.setattr(email_dispatcher, "dispatch_and_log", capture)
    return sent


def _token(mail) -> str:
    return re.search(r"/verify-email#token=(\S+)", mail["body_text"]).group(1)


async def test_signup_is_locked_until_the_address_is_confirmed(client, mails):
    email = f"v{uuid.uuid4().hex[:8]}@opsdesk-test.com"
    res = await client.post("/auth/register", json={"name": "New Client", "email": email, "password": PW})
    assert res.status_code == 201 and res.json()["status"] == "pending_verification"
    assert "access_token" not in res.json() and "access_token" not in client.cookies
    assert (await client.post("/auth/login", json={"identifier": email, "password": "wrong"})).status_code == 401
    assert len(mails) == 1
    assert (await client.post("/auth/login", json={"identifier": email, "password": PW})).status_code == 403
    assert len(mails) == 2  # a correct password sends a fresh link

    token = _token(mails[-1])
    assert (await client.get("/auth/me", headers={"Authorization": f"Bearer {token}"})).status_code == 401
    assert (await client.post("/auth/reset-password", json={"token": token, "new_password": PW})).status_code == 400
    assert (await client.post("/auth/verify-email", json={"token": token + "x"})).status_code == 400
    assert (await client.post("/auth/verify-email", json={"token": token})).status_code == 200
    await login_as(client, email, PW)


async def test_staff_signup_still_needs_approval_after_confirmation(client, mails):
    email = f"s{uuid.uuid4().hex[:8]}@opsdesk-test.com"
    body = {"name": "New Dev", "email": email, "password": PW, "account_type": "developer"}
    await client.post("/auth/register", json=body)
    res = await client.post("/auth/verify-email", json={"token": _token(mails[-1])})
    assert res.json()["pending_approval"] is True
    assert (await client.post("/auth/login", json={"identifier": email, "password": PW})).status_code == 403


async def test_email_change_applies_only_after_confirmation(client, mails):
    user = await make_user("junior_dev")
    await login_as(client, user.email)
    new = f"n{uuid.uuid4().hex[:8]}@opsdesk-test.com"
    res = await client.patch("/auth/profile", json={"email": new, "current_password": PW})
    assert res.json()["email_pending"] == new and res.json()["user"]["email"] == user.email
    assert mails[-1]["to_emails"] == [new]
    token = _token(mails[-1])
    assert (await client.post("/auth/verify-email", json={"token": token})).status_code == 200
    assert mails[-1]["to_emails"] == [user.email]  # the old address is told
    assert (await client.get("/auth/me")).status_code == 401
    assert (await client.post("/auth/verify-email", json={"token": token})).status_code == 400
    await login_as(client, new, PW)
