import pytest
from pydantic import ValidationError

from app.core.config import Settings, settings


def test_production_rejects_default_secrets():
    with pytest.raises(ValidationError):
        Settings(ENVIRONMENT="production")

    s = Settings(
        ENVIRONMENT="production",
        SECRET_KEY="0123456789abcdef" * 4,
        WEBHOOK_SECRET="fedcba9876543210" * 4,
        DATABASE_URL="postgresql+asyncpg://u:Zk39fjQ82mLx7P@db/opsdesk",
        EMAIL_PROVIDER="smtp",
    )
    assert s.is_production is True
    assert s.effective_cookie_secure is True
    assert s.webhook_signature_required is True
    assert s.docs_enabled is False


@pytest.mark.asyncio
async def test_webhook_requires_signature_when_enforced(client, monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_WEBHOOK_SIGNATURE", True)
    res = await client.post(
        "/webhooks/email/inbound",
        json={
            "message_id": "<unsigned-test@example.com>",
            "from_email": "attacker@example.com",
            "to_email": "support@opsdesk.internal",
            "subject": "Unsigned test",
            "body_text": "Should be rejected",
        },
    )
    assert res.status_code == 401


@pytest.mark.asyncio
async def test_signup_respects_public_toggle(client, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_PUBLIC_CLIENT_SIGNUP", False)
    res = await client.post(
        "/auth/register",
        json={
            "name": "Blocked Client",
            "email": "blockedclient@example.com",
            "password": "Password123!",
            "account_type": "client",
        },
    )
    assert res.status_code == 403


@pytest.mark.asyncio
async def test_rate_limit_blocks_excessive_requests(client, monkeypatch):
    import uuid
    from fastapi import Depends, FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.core.rate_limit import rate_limit

    scope = f"test_scope_{uuid.uuid4().hex[:8]}"
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)

    test_app = FastAPI()

    @test_app.get("/ping", dependencies=[Depends(rate_limit(scope, 2, 60))])
    async def ping():
        return {"ok": True}

    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as ac:
        assert (await ac.get("/ping")).status_code == 200
        assert (await ac.get("/ping")).status_code == 200
        assert (await ac.get("/ping")).status_code == 429
