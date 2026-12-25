"""Incoming email: unknown and forged senders, files, quoted text, secrets and floods."""
import os
import uuid
from email.message import EmailMessage

import pytest
from sqlalchemy import select, update

from app.core.config import Settings, settings
from app.core.sanitizer import redact_secrets
from app.models import Attachment, EmailDeliveryLog, Ticket, TicketComment
from app.modules.email_ingestion.mime_parser import parse_message
from app.modules.email_ingestion.reply_text import strip_reply, strip_signature
from app.modules.email_ingestion.sender_checks import looks_forged
from app.modules.email_ingestion.service import ingest_email
from app.modules.evidence_vault.storage import vault_path
from tests.conftest import TestSessionLocal, login_as

ADMIN = "superadmin@opsdesk-test.com"
CLIENT = "clienta@opsdesk-test.com"
STAFF = "bs@opsdesk-test.com"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20_000


@pytest.fixture(autouse=True)
def review(monkeypatch):
    monkeypatch.setattr(settings, "INBOUND_UNKNOWN_SENDERS", "review")


def _mail(sender=None, **extra) -> dict:
    return {
        "message_id": f"<{uuid.uuid4().hex}@example.org>", "from_email": sender or f"u{uuid.uuid4().hex[:8]}@example.org",
        "to_email": "support@example.com", "subject": f"Mail {uuid.uuid4().hex[:8]}", "body_text": "Body",
        "project_code": "EXTA", **extra,
    }


async def _post(client, mail) -> dict:
    res = await client.post("/webhooks/email/inbound", json=mail)
    assert res.status_code == 200, res.text
    return res.json()


async def _log(mail) -> EmailDeliveryLog:
    async with TestSessionLocal() as db:
        stmt = select(EmailDeliveryLog).where(EmailDeliveryLog.message_id == mail["message_id"])
        return (await db.execute(stmt)).scalar_one()


def test_unknown_senders_wait_by_default():
    assert Settings.model_fields["INBOUND_UNKNOWN_SENDERS"].default == "review"


async def test_unknown_sender_waits_until_accepted_and_is_known_afterwards(client):
    async with TestSessionLocal() as db:
        await db.execute(update(EmailDeliveryLog).where(EmailDeliveryLog.status == "waiting_for_review").values(status="discarded"))
        await db.commit()
    mail = _mail(body_text="The lift is broken\n-- \nRita")
    assert (await _post(client, mail))["status"] == "waiting_for_review"
    assert (await _post(client, mail)).get("duplicate")
    log = await _log(mail)
    assert log.ticket_id is None

    await login_as(client, ADMIN)
    listing = (await client.get("/notifications/email-logs?status_filter=waiting_for_review")).json()
    row = next(r for r in listing["data"] if r["id"] == str(log.id))
    assert listing["waiting"] == 1 and row["preview"] == "The lift is broken" and row["sender_email"] == mail["from_email"]

    await login_as(client, CLIENT)
    assert (await client.post(f"/notifications/email-logs/{log.id}/accept")).status_code == 403
    await login_as(client, ADMIN)
    res = await client.post(f"/notifications/email-logs/{log.id}/accept")
    assert res.json()["action"] == "ticket_created", res.text
    assert (await client.post(f"/notifications/email-logs/{log.id}/accept")).status_code == 409
    assert (await client.post(f"/notifications/email-logs/{log.id}/discard")).status_code == 409
    async with TestSessionLocal() as db:
        ticket = (await db.execute(select(Ticket).where(Ticket.subject == mail["subject"]))).scalar_one()
    assert ticket.original_description == "The lift is broken" and (await _log(mail)).ticket_id == ticket.id

    assert (await _post(client, _mail(mail["from_email"])))["action"] == "ticket_created"


async def test_discarded_email_never_becomes_a_ticket(client):
    mail = _mail()
    await _post(client, mail)
    log = await _log(mail)
    await login_as(client, ADMIN)
    assert (await client.post(f"/notifications/email-logs/{log.id}/discard")).status_code == 200
    assert (await client.post(f"/notifications/email-logs/{log.id}/accept")).status_code == 409
    assert (await _log(mail)).status == "discarded"


async def test_accounts_and_approved_domains_are_known(client, monkeypatch):
    assert (await _post(client, _mail(CLIENT)))["action"] == "ticket_created"
    monkeypatch.setattr(settings, "INBOUND_APPROVED_DOMAINS", ["@Partner.example"])
    assert (await _post(client, _mail("a@partner.example")))["action"] == "ticket_created"
    assert (await _post(client, _mail("a@notpartner.example")))["status"] == "waiting_for_review"


async def test_forged_mail_waits_even_for_known_senders_and_replies(client):
    forged = {"Authentication-Results": "mx.example; spf=pass; dkim=none; dmarc=fail (p=NONE)"}
    created = await _post(client, _mail(CLIENT))
    assert (await _post(client, _mail(CLIENT, headers=forged)))["status"] == "waiting_for_review"
    reply = _mail(CLIENT, subject=f"Re: #{created['ticket_number']}", headers=forged)
    assert (await _post(client, reply))["status"] == "waiting_for_review"
    await login_as(client, ADMIN)
    res = await client.post(f"/notifications/email-logs/{(await _log(reply)).id}/accept")
    assert (res.json()["action"], res.json()["ticket_number"]) == ("appended_to_thread", created["ticket_number"])


def test_verdict_of_the_mail_server():
    def verdict(text):
        return looks_forged({"Authentication-Results": text})

    assert verdict("mx; dkim=pass; spf=fail; dmarc=fail") and verdict("mx; spf=softfail") and verdict("mx; spf=fail; dkim=none")
    assert not verdict("mx; dkim=pass; spf=fail") and not verdict("mx; spf=fail; dmarc=pass") and not looks_forged(None)


async def test_a_flood_from_one_address_is_stopped(client, monkeypatch):
    monkeypatch.setattr(settings, "INBOUND_UNKNOWN_SENDERS", "accept")
    monkeypatch.setattr(settings, "INBOUND_MAX_EMAILS_PER_SENDER_PER_HOUR", 2)
    sender = f"flood{uuid.uuid4().hex[:6]}@example.org"
    results = [await _post(client, _mail(sender)) for _ in range(5)]
    assert [r.get("action") or r["status"] for r in results] == [
        "ticket_created", "ticket_created", "waiting_for_review", "waiting_for_review", "ignored"
    ]


async def test_robots_are_ignored(client):
    assert (await _post(client, _mail("MAILER-DAEMON@example.org")))["status"] == "ignored"
    assert (await _post(client, _mail(CLIENT, headers={"Precedence": "bulk"})))["status"] == "ignored"


async def test_sender_gets_a_confirmation_with_the_link(client):
    created = await _post(client, _mail(CLIENT))
    async with TestSessionLocal() as db:
        logs = (await db.execute(select(EmailDeliveryLog).where(
            EmailDeliveryLog.direction == "outbound", EmailDeliveryLog.subject.contains(created["ticket_number"])
        ))).scalars().all()
    text = next(m.body_text for m in logs if m.to_emails == [CLIENT])
    assert "never send passwords" in text and f"/tickets/{created['ticket_number']}" in text


def _with_files(sender, to="support@example.com", subject="Files") -> bytes:
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, f"{subject} {uuid.uuid4().hex[:8]}"
    msg["Message-ID"] = f"<{uuid.uuid4().hex}@example.org>"
    msg.set_content("See the files")
    msg.add_alternative("<p>See the files <img src='cid:a'><img src='cid:b'></p>", subtype="html")
    html = msg.get_payload()[1]
    html.add_related(PNG, "image", "png", cid="<a>", filename="pasted.png")
    html.add_related(PNG[:300], "image", "png", cid="<b>", filename="logo.png")
    msg.add_attachment(b"%PDF-1.7 report", maintype="application", subtype="pdf", filename="../../report.pdf")
    msg.add_attachment(b"MZ evil", maintype="application", subtype="pdf", filename="invoice.pdf")
    return msg.as_bytes()


async def _ingest(raw, project_code="EXTA") -> dict:
    mail = parse_message(raw, "support@example.com")
    mail.project_code = project_code
    async with TestSessionLocal() as db:
        return await ingest_email(db, mail)


async def test_files_of_an_email_are_checked_and_attached(client):
    result = await _ingest(_with_files(CLIENT))
    async with TestSessionLocal() as db:
        ticket = (await db.execute(select(Ticket).where(Ticket.ticket_number == result["ticket_number"]))).scalar_one()
        files = (await db.execute(select(Attachment).where(Attachment.ticket_id == ticket.id))).scalars().all()
    assert {(f.file_name, f.mime_type) for f in files} == {("report.pdf", "application/pdf"), ("pasted.png", "image/png")}
    for f in files:
        assert os.path.getsize(vault_path(f.storage_key)) == f.size_bytes
    assert "invoice.pdf (Programs and scripts are not allowed)" in ticket.original_description
    assert "logo.png" not in ticket.original_description

    # Staff may forget that the client sees the files of a ticket
    await _ingest(_with_files(STAFF, to=f"support+{ticket.ticket_token}@example.com"))
    async with TestSessionLocal() as db:
        count = len((await db.execute(select(Attachment).where(Attachment.ticket_id == ticket.id))).all())
        comment = (await db.execute(select(TicketComment).where(TicketComment.ticket_id == ticket.id))).scalar_one()
    assert count == 2 and comment.visibility == "dev_internal" and "report.pdf" in comment.content


async def test_files_of_unknown_senders_are_not_stored(client):
    raw = _with_files("stranger@example.org")
    assert (await _ingest(raw))["status"] == "waiting_for_review"
    log = await _log({"message_id": parse_message(raw, "x@example.com").message_id})
    assert "Files that were not imported: " in log.body_text and "report.pdf" in log.body_text


def test_only_the_new_text_of_a_reply_is_kept():
    assert strip_reply("Thanks!\r\n\r\nOn Mon, 1 Dec 2026 at 10:00, Opsdesk\r\n<a@b.c> wrote:\r\n> Old\r\n> text") == "Thanks!"
    assert strip_reply("Yes\n\n-----Original Message-----\nFrom: x\nOld") == "Yes"
    assert strip_reply("Yes\n\n________________________________\nFrom: Ops <a@b.c>\nSent: today\nOld") == "Yes"
    assert strip_reply("On 1 Dec, Ops wrote:\n> Which browser?\nChrome\n> Since when?\nMonday") == "Chrome\nMonday"
    assert strip_reply("Done\n\nSent from my iPhone") == "Done"
    assert strip_reply("> only a quote") == "> only a quote"
    assert strip_reply("On Monday it broke. My boss wrote: fix it") == "On Monday it broke. My boss wrote: fix it"
    assert strip_signature("Hello\n--\nRita\nACME") == "Hello"
    long_text = "Part one\n--\n" + "line\n" * 40
    assert strip_signature(long_text) == long_text.strip()


@pytest.mark.parametrize("text,secret", [
    ("client_secret=abcdef123", "abcdef123"),
    ('{"password": "two words"}', "two words"),
    ("Authorization: Basic dXNlcjpwYXNz", "dXNlcjpwYXNz"),
    ("Authorization: Bearer abc.def", "abc.def"),
    ("my card 4111 1111 1111 1111 thanks", "1111 1111"),
    ("card 4111-1111-1111-1111", "1111-1111"),
])
def test_secrets_are_masked(text, secret):
    result = redact_secrets(text)
    assert secret not in result.sanitized_text and result.redaction_count == 1


def test_other_long_numbers_stay():
    text = "Order 4111 1111 1111 1112, phone 3465 123 456, ticket OPS-39618"
    assert redact_secrets(text).sanitized_text == text
