"""Regression tests for webhook, uploads, email outbox, audit chain, configuration and migrations."""
import asyncio
import datetime
import io
import json
import os
import smtplib
import subprocess
import sys
import time
import uuid

import asyncpg
import openpyxl
import pytest
from pydantic import ValidationError
from sqlalchemy import select, update
from starlette.requests import Request

from app.core.config import Settings, settings
from app.core.rate_limit import client_ip
from app.core.sanitizer import spreadsheet_safe
from app.core.security import get_redis
from app.models import AuditLog, EmailDeliveryLog, Ticket
from app.modules.email_ingestion.router import generate_webhook_signature
from app.modules.evidence_vault import scanner as scanner_module
from app.modules.evidence_vault.scanner import ClamAVScanner, ScanVerdict, sniff_mime_type
from app.services.audit_service import record_audit
from app.services.email_service import REDACTED_BODY, email_dispatcher
from tests.conftest import TestSessionLocal, _test_url, login_as

GOOD = {
    "ENVIRONMENT": "production",
    "SECRET_KEY": "0123456789abcdef" * 4,
    "WEBHOOK_SECRET": "fedcba9876543210" * 4,
    "DATABASE_URL": "postgresql+asyncpg://u:Zk39fjQ82mLx7P@db/opsdesk",
    "EMAIL_PROVIDER": "smtp",
}


@pytest.mark.parametrize("override", [
    {"SECRET_KEY": "replace-with-a-secure-random-secret-key-in-production"},
    {"WEBHOOK_SECRET": "whsec_replace_with_your_inbound_hmac_sha256_webhook_signing_secret"},
    {"SECRET_KEY": "a" * 64},
    {"DATABASE_URL": "postgresql+asyncpg://opsdesk:opsdesk_dev_pass@db/opsdesk"},
    {"CORS_ORIGINS": ["*"]},
    {"WEBHOOK_SECRET": GOOD["SECRET_KEY"]},
    {"ENVIRONMENT": "prod"},
    {"EMAIL_PROVIDER": "mock"},  # open sign-up without a way to verify addresses
])
def test_unsafe_production_settings_refuse_to_start(override):
    with pytest.raises(ValidationError) as err:
        Settings(**{**GOOD, **override})
    assert GOOD["SECRET_KEY"] not in str(err.value)


def test_antivirus_is_required_by_default_in_production():
    assert Settings(**GOOD, _env_file=None, CLAMAV_POLICY=None).CLAMAV_POLICY == "required"


def test_database_url_is_built_from_parts_with_special_characters():
    s = Settings(DATABASE_URL="", POSTGRES_PASSWORD="p@ss/w:rd%#", POSTGRES_HOST="db", POSTGRES_PORT=5432)
    assert s.DATABASE_URL == "postgresql+asyncpg://opsdesk:p%40ss%2Fw%3Ard%25%23@db:5432/opsdesk"


def _request(forwarded: str) -> Request:
    return Request({"type": "http", "headers": [(b"x-forwarded-for", forwarded.encode())], "client": ("10.0.0.9", 1)})


def test_forwarded_header_cannot_be_spoofed(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 0)
    assert client_ip(_request("1.2.3.4")) == "10.0.0.9"
    monkeypatch.setattr(settings, "TRUSTED_PROXY_COUNT", 1)
    assert client_ip(_request("1.2.3.4, 203.0.113.7")) == "203.0.113.7"


def _mail(**extra) -> dict:
    return {
        "message_id": f"<{uuid.uuid4().hex}@example.org>", "from_email": "someone@example.org",
        "to_email": "support@example.com", "subject": "Hello", "body_text": "Body", "project_code": "EXTA", **extra,
    }


async def _send(client, payload, *, ts=None, sign_as=None):
    raw = json.dumps(payload).encode()
    ts = str(int(time.time()) if ts is None else ts)
    signature = generate_webhook_signature(ts, json.dumps(sign_as).encode() if sign_as else raw)
    return await client.post("/webhooks/email/inbound", content=raw, headers={
        "Content-Type": "application/json", "X-Webhook-Timestamp": ts, "X-Webhook-Signature": signature,
    })


async def test_webhook_signature_covers_body_and_time(client, monkeypatch):
    monkeypatch.setattr(settings, "REQUIRE_WEBHOOK_SIGNATURE", True)
    mail = _mail()
    assert (await _send(client, {**mail, "body_text": "tampered"}, sign_as=mail)).status_code == 401
    assert (await _send(client, mail, ts=int(time.time()) - 4000)).status_code == 401
    assert (await _send(client, mail)).status_code == 200


async def test_parallel_redelivery_creates_one_ticket(client):
    mail = _mail()
    results = await asyncio.gather(*(client.post("/webhooks/email/inbound", json=mail) for _ in range(4)))
    assert sum(r.json().get("action") == "ticket_created" for r in results) == 1


async def test_unmatched_mail_is_not_filed_under_a_random_client(client, monkeypatch):
    mail = _mail(project_code=None, to_email="unknown@example.com")
    assert (await client.post("/webhooks/email/inbound", json=mail)).status_code == 422
    monkeypatch.setattr(settings, "INBOUND_DEFAULT_PROJECT_CODE", "extb")
    res = await client.post("/webhooks/email/inbound", json=mail)
    assert res.json()["ticket_number"].startswith("EXTB-")


async def test_subject_threading_only_for_involved_senders(client):
    first = (await client.post("/webhooks/email/inbound", json=_mail(from_email="owner@example.org"))).json()
    subject = f"Re: {first['ticket_number']}"
    stranger = await client.post("/webhooks/email/inbound", json=_mail(from_email="evil@example.net", subject=subject))
    assert stranger.json()["action"] == "ticket_created"
    owner = await client.post("/webhooks/email/inbound", json=_mail(from_email="Owner@example.org", subject=subject))
    assert owner.json()["action"] == "appended_to_thread"


async def test_long_and_empty_mail_fields_do_not_crash(client):
    res = await client.post("/webhooks/email/inbound", json=_mail(subject="x" * 1500 + "\r\nBcc: a@b.c", body_text="", from_name="n" * 400))
    assert res.status_code == 200, res.text


@pytest.mark.parametrize("data,name,allowed", [
    (b"\x00\x01\x02\x03binary", "photo.png", False),
    (b"text with \x00 nul", "a.log", False),
    (("a" * 2047 + "é").encode(), "utf8-boundary.log", True),
    (b"MZ\x90", "x.png", False),
    (b"\x89PNG\r\n\x1a\n....", "x.png", True),
])
def test_upload_type_comes_from_content(data, name, allowed):
    assert sniff_mime_type(data, name)[0] is allowed


@pytest.mark.parametrize("reply,verdict", [
    ("stream: OK", ScanVerdict.CLEAN),
    ("stream: Win.Trojan.BOOKOK-1 FOUND", ScanVerdict.INFECTED),
    ("INSTREAM size limit exceeded. ERROR", ScanVerdict.UNAVAILABLE),
])
async def test_clamav_replies(monkeypatch, reply, verdict):
    async def fake(self, data):
        return reply

    monkeypatch.setattr(ClamAVScanner, "_instream", fake)
    assert (await ClamAVScanner().scan_bytes(b"hello", "a.txt")).verdict == verdict


async def test_quarantine_then_rescan(client, monkeypatch):
    from app import worker

    monkeypatch.setattr(worker, "AsyncSessionLocal", TestSessionLocal)
    monkeypatch.setattr(settings, "CLAMAV_POLICY", "required")
    await login_as(client, "superadmin@opsdesk-test.com")
    tid = (await client.get("/tickets")).json()["data"][0]["id"]
    up = await client.post("/evidence/upload", data={"ticket_id": tid}, files={"file": ("../../etc/x.log", b"log", "text/plain")})
    att = up.json()["attachment"]
    assert att["scan_verdict"] == "unavailable" and att["file_name"] == "x.log"
    assert (await client.get(f"/evidence/{att['id']}/download-url")).status_code == 403

    async def clean(self, data):
        return "stream: OK"

    monkeypatch.setattr(scanner_module.ClamAVScanner, "_instream", clean)
    await worker.rescan_quarantined_evidence({})
    assert (await client.get(f"/evidence/{att['id']}/download-url")).status_code == 200
    async with TestSessionLocal() as db:
        log = (await db.execute(select(AuditLog).where(AuditLog.action == "evidence.rescanned", AuditLog.entity_id == att["id"]))).scalar_one()
        assert log.project_id  # without it the entry is hidden from project-scoped viewers


async def test_oversized_bodies_are_rejected(client, monkeypatch):
    await login_as(client, "superadmin@opsdesk-test.com")
    huge = b'{"x":"' + b"a" * (settings.MAX_JSON_BODY_BYTES + 10) + b'"}'
    assert (await client.post("/tickets", content=huge)).status_code == 413
    tid = (await client.get("/tickets")).json()["data"][0]["id"]
    monkeypatch.setattr(settings, "MAX_UPLOAD_SIZE_BYTES", 1024)
    up = await client.post("/evidence/upload", data={"ticket_id": tid}, files={"file": ("a.txt", b"a" * 2000, "text/plain")})
    assert up.status_code == 413


async def test_live_email_is_queued_then_delivered_with_reply_to(client, monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")
    monkeypatch.setattr(settings, "SMTP_HOST", "smtp.test")
    messages = []
    monkeypatch.setattr(email_dispatcher, "_send_smtp", messages.append)
    await login_as(client, "clienta@opsdesk-test.com")
    proj = (await client.get("/projects")).json()["data"][0]
    subject = f"<img src=x> {uuid.uuid4().hex}"
    res = await client.post("/tickets", json={"project_id": proj["id"], "subject": subject, "original_description": "abc"})
    tid = uuid.UUID(res.json()["ticket"]["id"])
    assert not messages  # nothing is sent inside the request
    async with TestSessionLocal() as db:
        await email_dispatcher.deliver_queued(db)
    async with TestSessionLocal() as db:
        logs = (await db.execute(select(EmailDeliveryLog).where(EmailDeliveryLog.ticket_id == tid))).scalars().all()
        token = (await db.execute(select(Ticket.ticket_token).where(Ticket.id == tid))).scalar_one()
    assert [log.status for log in logs] == ["sent"]
    msg = next(m for m in messages if subject in m["Subject"])
    assert token in msg["Reply-To"]
    assert "<img" not in msg.get_body(("html",)).get_content()


async def test_failed_email_retries_then_gives_up(monkeypatch):
    monkeypatch.setattr(settings, "EMAIL_PROVIDER", "smtp")

    def boom(_msg):
        raise OSError("connection refused")

    monkeypatch.setattr(email_dispatcher, "_send_smtp", boom)
    async with TestSessionLocal() as db:
        log = await email_dispatcher.dispatch_and_log(
            db, project_id=None, ticket_id=None, event_type="password_reset", to_emails=["a@example.org"],
            cc_emails=[], subject="s", body_text="secret link", skip_dedup=True,
        )
        assert log.status == "queued"
        for _ in range(settings.EMAIL_RETRY_ATTEMPTS):
            await email_dispatcher.deliver(db, log)
        assert log.status == "failed" and log.body_text == REDACTED_BODY
        await db.rollback()


async def test_audit_chain_survives_concurrency_and_detects_tampering(client):
    async def append(n):
        async with TestSessionLocal() as db:
            for i in range(3):
                await record_audit(db, actor=None, action="test.event", entity_type="t", entity_id=f"{n}-{i}", what_changed="x", details={"n": n})
            await db.commit()

    await asyncio.gather(*(append(n) for n in range(8)))
    await login_as(client, "superadmin@opsdesk-test.com")
    assert (await client.get("/audit-logs/verify")).json()["verified"] is True

    async with TestSessionLocal() as db:
        row = (await db.execute(select(AuditLog).where(AuditLog.action == "test.event").limit(1))).scalar_one()
        await db.execute(update(AuditLog).where(AuditLog.id == row.id).values(actor_role="Forged"))
        await db.commit()
        bad = (await client.get("/audit-logs/verify")).json()
        assert bad["tamper_detected"] is True and bad["first_invalid_seq"] == row.seq
        await db.execute(update(AuditLog).where(AuditLog.id == row.id).values(actor_role="System"))
        await db.commit()


async def test_excel_export_neutralises_formulas_and_control_characters(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    proj = next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == "EXTB")
    await client.post("/tickets", json={"project_id": proj["id"], "subject": "xls", "original_description": "=HYPERLINK(\"http://e\")\x0b"})
    res = await client.get(f"/tickets/export.xlsx?project_id={proj['id']}")
    assert res.status_code == 200
    cells = [c for row in openpyxl.load_workbook(io.BytesIO(res.content)).active.iter_rows(values_only=True) for c in row]
    assert any(isinstance(c, str) and c.startswith("'=HYPERLINK") for c in cells)
    assert spreadsheet_safe(" =1+1").startswith("'")


async def test_dangling_reference_is_never_a_500(client):
    await login_as(client, "superadmin@opsdesk-test.com")
    res = await client.post("/rbac/teams", json={"name": f"T{uuid.uuid4().hex[:6]}", "member_user_ids": [str(uuid.uuid4())]})
    assert res.status_code == 400
    res = await client.post("/notifications/mailboxes", json={
        "provider": "webhook", "mailbox_address": "x@example.com", "project_id": str(uuid.uuid4()),
    })
    assert res.status_code == 404


async def test_security_headers_and_request_id(client):
    res = await client.get("/health", headers={"X-Request-ID": "bad id\twith junk"})
    assert res.headers["x-frame-options"] == "DENY" and "default-src 'none'" in res.headers["content-security-policy"]
    assert "junk" not in res.headers["x-request-id"]


async def test_migrations_upgrade_existing_data_and_match_models():
    """Runs Alembic on a scratch DB, including data written before the hardening migration."""
    name = f"opsdesk_mig_{uuid.uuid4().hex[:8]}_test"
    conn_args = dict(host=_test_url.host, port=_test_url.port, user=_test_url.username, password=_test_url.password)
    admin = await asyncpg.connect(database="postgres", **conn_args)
    await admin.execute(f'CREATE DATABASE "{name}"')
    env = {**os.environ, "DATABASE_URL": _test_url.set(database=name).render_as_string(hide_password=False)}
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    async def alembic(*args):
        res = await asyncio.to_thread(
            subprocess.run, [sys.executable, "-m", "alembic", *args], cwd=root, env=env, capture_output=True, text=True
        )
        assert res.returncode == 0, res.stdout + res.stderr

    try:
        await alembic("upgrade", "a8d3c9f12b40")
        db = await asyncpg.connect(database=name, **conn_args)
        for i in range(3):
            await db.execute(
                "INSERT INTO audit_logs (id, actor_name, actor_role, action, entity_type, entity_id, what_changed, details_json, chain_hash, created_at)"
                " VALUES ($1,'A','R','a','t','1','w','{}','h',$2)",
                uuid.uuid4(), datetime.datetime(2026, 1, 3 - i, tzinfo=datetime.timezone.utc),
            )
        await alembic("upgrade", "head")
        rows = await db.fetch("SELECT seq, hash_version FROM audit_logs ORDER BY created_at")
        assert [(r["seq"], r["hash_version"]) for r in rows] == [(1, 1), (2, 1), (3, 1)]
        assert await db.fetchval("SELECT nextval(pg_get_serial_sequence('audit_logs','seq'))") == 4
        await alembic("check")  # models and migrations agree
        await alembic("downgrade", "a8d3c9f12b40")
        await db.close()
    finally:
        await admin.execute(f'DROP DATABASE "{name}" WITH (FORCE)')
        await admin.close()


@pytest.mark.asyncio
async def test_refused_addresses_are_not_tried_again(client, monkeypatch):
    def refuse(_msg):
        raise smtplib.SMTPRecipientsRefused({"nobody@example.org": (550, b"No such user")})

    log = EmailDeliveryLog(event_type="general", to_emails=["nobody@example.org"], cc_emails=[], subject="Hi", body_text="Hi", attempts=0)
    monkeypatch.setattr(email_dispatcher, "_send_smtp", refuse)
    async with TestSessionLocal() as db:
        await email_dispatcher.deliver(db, log)
        assert log.status == "failed" and log.attempts == 1
        # Somebody got it: sent, and the log names who did not
        log.attempts, log.to_emails = 0, ["nobody@example.org", "ann@example.org"]
        monkeypatch.setattr(email_dispatcher, "_send_smtp", lambda _msg: {"nobody@example.org": (550, b"No such user")})
        await email_dispatcher.deliver(db, log)
        assert log.status == "sent" and "nobody@example.org" in log.error_message


@pytest.mark.asyncio
async def test_health_reports_a_stopped_worker(client):
    key = "arq:queue:health-check"
    await get_redis().delete(key)
    res = await client.get("/health")
    assert res.status_code == 200 and res.json()["worker"] is False
    await get_redis().set(key, "ok", ex=5)
    assert (await client.get("/health")).json()["worker"] is True
    await get_redis().delete(key)
