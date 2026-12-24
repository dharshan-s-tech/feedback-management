"""Two-factor sign-in: enrolment, both sign-in steps, replay, recovery codes, policy and administrator reset."""
import asyncio
import datetime
import time
import uuid

import pyotp
import pytest
from pydantic import ValidationError
from sqlalchemy import select, update

from app.core.config import Settings, settings
from app.core.crypto import decrypt_secret
from app.core.security import create_token
from app.models import AuditLog, EmailDeliveryLog, User
from tests.conftest import TestSessionLocal, login_as
from tests.test_06_authorization_and_sessions import PW, make_user


async def _user(email: str) -> User:
    async with TestSessionLocal() as db:
        return (await db.execute(select(User).where(User.email == email))).scalar_one()


async def _forget_used_step(email: str) -> None:
    """Lets a test use the current code again instead of waiting 30 seconds."""
    async with TestSessionLocal() as db:
        await db.execute(update(User).where(User.email == email).values(totp_last_step=None))
        await db.commit()


async def _enrol(client, email: str) -> tuple[pyotp.TOTP, list[str]]:
    await login_as(client, email, PW)
    setup = (await client.post("/auth/2fa/setup", json={"password": PW})).json()
    totp = pyotp.TOTP(setup["secret"])
    res = await client.post("/auth/2fa/enable", json={"code": totp.now()})
    assert res.status_code == 200, res.text
    await _forget_used_step(email)
    return totp, res.json()["recovery_codes"]


async def _challenge(client, email: str) -> str:
    client.cookies.clear()
    res = await client.post("/auth/login", json={"identifier": email, "password": PW})
    assert res.json()["status"] == "two_factor_required"
    assert set(res.json()) == {"status", "challenge_token"} and not client.cookies
    return res.json()["challenge_token"]


async def _second(client, challenge: str, code: str):
    return await client.post("/auth/login/2fa", json={"challenge_token": challenge, "code": code})


async def test_enrolment_needs_password_and_code_and_keeps_the_secret_encrypted(client):
    email = (await make_user("junior_dev")).email
    await login_as(client, email, PW)
    old_session = dict(client.cookies)
    assert (await client.post("/auth/2fa/setup", json={"password": "wrong"})).status_code == 400
    assert (await client.post("/auth/2fa/enable", json={"code": "123456"})).status_code == 400  # not started
    setup = (await client.post("/auth/2fa/setup", json={"password": PW})).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/") and settings.TWO_FACTOR_ISSUER in setup["otpauth_uri"]
    stored = await _user(email)
    assert setup["secret"] not in stored.totp_secret_enc and decrypt_secret(stored.totp_secret_enc) == setup["secret"]
    # A started but unconfirmed setup must not lock anybody out
    await login_as(client, email, PW)

    totp = pyotp.TOTP(setup["secret"])
    wrong = f"{(int(totp.now()) + 1) % 1_000_000:06d}"
    assert (await client.post("/auth/2fa/enable", json={"code": wrong})).status_code == 400
    res = await client.post("/auth/2fa/enable", json={"code": totp.now()})
    codes = res.json()["recovery_codes"]
    assert len(set(codes)) == settings.TWO_FACTOR_RECOVERY_CODES
    me = (await client.get("/auth/me")).json()["user"]
    assert me["two_factor"]["enabled"] and me["two_factor"]["recovery_codes_left"] == len(codes)
    assert setup["secret"] not in str(me)
    # Sessions from before are over
    client.cookies.clear()
    assert (await client.get("/auth/me", cookies=old_session)).status_code == 401
    async with TestSessionLocal() as db:
        assert (await db.execute(select(AuditLog).where(
            AuditLog.action == "user.two_factor_enabled", AuditLog.entity_id == str(stored.id)))).scalar_one()
        assert (await db.execute(select(EmailDeliveryLog).where(
            EmailDeliveryLog.event_type == "two_factor_changed", EmailDeliveryLog.to_emails.contains([email])
        ))).scalar_one()


async def test_sign_in_needs_the_second_step(client):
    email = (await make_user("junior_dev")).email
    totp, _ = await _enrol(client, email)
    challenge = await _challenge(client, email)
    # The challenge is not a session of any kind
    for use in ({"headers": {"Authorization": f"Bearer {challenge}"}}, {"cookies": {"access_token": challenge}}):
        assert (await client.get("/auth/me", **use)).status_code == 401
    client.cookies.clear()
    assert (await client.post("/auth/refresh", cookies={"refresh_token": challenge})).status_code == 401
    client.cookies.clear()
    assert (await _second(client, challenge, "000000")).status_code == 401
    access, _ = create_token(str((await _user(email)).id), "access", datetime.timedelta(minutes=5), {"ver": 1})
    assert (await _second(client, access, totp.now())).status_code == 401  # other tokens open nothing here

    code = totp.now()
    assert (await _second(client, challenge, f"{code[:3]} {code[3:]}")).status_code == 200
    assert (await client.get("/auth/me")).status_code == 200
    replay = await _second(client, await _challenge(client, email), code)
    assert replay.status_code == 401 and "access_token" not in client.cookies


async def test_one_code_cannot_be_spent_twice_in_parallel(client):
    email = (await make_user("junior_dev")).email
    totp, recovery = await _enrol(client, email)
    challenge = await _challenge(client, email)
    for code in (totp.now(), recovery[0]):
        results = await asyncio.gather(*(_second(client, challenge, code) for _ in range(5)))
        assert sorted(r.status_code for r in results) == [200, 401, 401, 401, 401]


async def test_recovery_codes_work_once_and_can_be_renewed(client):
    email = (await make_user("junior_dev")).email
    totp, codes = await _enrol(client, email)
    assert (await _second(client, await _challenge(client, email), codes[0].lower())).status_code == 200
    left = (await client.get("/auth/me")).json()["user"]["two_factor"]["recovery_codes_left"]
    assert left == len(codes) - 1
    renewed = await client.post("/auth/2fa/recovery-codes", json={"password": PW, "code": totp.now()})
    assert renewed.status_code == 200
    challenge = await _challenge(client, email)
    assert (await _second(client, challenge, codes[1])).status_code == 401
    assert (await _second(client, challenge, renewed.json()["recovery_codes"][0])).status_code == 200


async def test_disable_needs_password_and_code(client):
    email = (await make_user("junior_dev")).email
    totp, _ = await _enrol(client, email)
    for body in ({"password": "wrong", "code": totp.now()}, {"password": PW, "code": "000000"}):
        assert (await client.post("/auth/2fa/disable", json=body)).status_code == 400
    assert (await client.post("/auth/2fa/disable", json={"password": PW, "code": totp.now()})).status_code == 200
    stored = await _user(email)
    assert stored.totp_secret_enc is None and stored.recovery_code_hashes == []
    client.cookies.clear()
    await login_as(client, email, PW)


async def test_password_change_ends_an_open_challenge(client):
    email = (await make_user("junior_dev")).email
    totp, _ = await _enrol(client, email)
    challenge = await _challenge(client, email)
    async with TestSessionLocal() as db:
        await db.execute(update(User).where(User.email == email).values(token_version=User.token_version + 1))
        await db.commit()
    assert (await _second(client, challenge, totp.now())).status_code == 401


async def test_guessing_is_limited_per_account(client, monkeypatch):
    email = (await make_user("junior_dev")).email
    totp, _ = await _enrol(client, email)
    monkeypatch.setattr(settings, "RATE_LIMIT_ENABLED", True)
    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_PER_ACCOUNT", 3)
    monkeypatch.setattr(settings, "RATE_LIMIT_AUTH_PER_MINUTE", 100)
    challenge = await _challenge(client, email)
    assert [(await _second(client, challenge, "000000")).status_code for _ in range(4)] == [401, 401, 401, 429]
    # Neither a new challenge nor the right code resets the count
    assert (await _second(client, await _challenge(client, email), totp.now())).status_code == 429


async def test_policy_blocks_everything_but_the_setup(client, monkeypatch):
    email = (await make_user("junior_dev")).email
    monkeypatch.setattr(settings, "TWO_FACTOR_REQUIRED_FOR", "staff")
    await login_as(client, email, PW)
    assert (await client.get("/tickets")).status_code == 403
    assert (await client.get("/auth/me")).json()["user"]["two_factor"]["setup_required"] is True
    setup = (await client.post("/auth/2fa/setup", json={"password": PW})).json()
    totp = pyotp.TOTP(setup["secret"])
    assert (await client.post("/auth/2fa/enable", json={"code": totp.now()})).status_code == 200
    assert (await client.get("/tickets")).status_code == 200
    await _forget_used_step(email)
    assert (await client.post("/auth/2fa/disable", json={"password": PW, "code": totp.now()})).status_code == 403
    client.cookies.clear()
    await login_as(client, "clienta@opsdesk-test.com")  # clients are not covered by "staff"
    assert (await client.get("/tickets")).status_code == 200


async def test_policy_needs_the_feature():
    with pytest.raises(ValidationError):
        Settings(TWO_FACTOR_ENABLED=False, TWO_FACTOR_REQUIRED_FOR="all", _env_file=None)


async def test_admin_reset_follows_the_hierarchy(client):
    target = await make_user("junior_dev")
    await _enrol(client, target.email)
    url = f"/rbac/users/{(await _user(target.email)).id}/reset-2fa"
    client.cookies.clear()
    await login_as(client, "bs@opsdesk-test.com")
    assert (await client.post(url)).status_code == 403
    await login_as(client, "superadmin@opsdesk-test.com")
    own = (await client.get("/auth/me")).json()["user"]["id"]
    assert (await client.post(f"/rbac/users/{own}/reset-2fa")).status_code == 400
    assert (await client.post(url)).status_code == 200
    assert (await client.post(url)).status_code == 400
    client.cookies.clear()
    await login_as(client, target.email, PW)


def test_neighbouring_time_steps_are_accepted_but_never_older_ones():
    from app.services import two_factor

    user = User(id=uuid.uuid4(), email="a@example.com", totp_enabled=True, recovery_code_hashes=[])
    totp = pyotp.TOTP(two_factor.begin_enrolment(user)["secret"])
    now = time.time()
    assert two_factor.use_code(user, totp.at(now - 90)) is None
    assert two_factor.use_code(user, totp.at(now + 30)) == "totp"
    assert two_factor.use_code(user, totp.at(now)) is None  # older than the last accepted step
