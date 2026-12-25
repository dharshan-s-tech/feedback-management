"""Mailbox connections and the poller, against a real TLS IMAP conversation."""
import asyncio
import datetime
import uuid
from email.message import EmailMessage

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update

from app.core.config import settings
from app.core.crypto import decrypt_secret
from app.models import EmailDeliveryLog, SourceMailbox, Ticket, TicketComment
from app.modules.email_ingestion.mime_parser import html_to_text, parse_message
from app.services import mailbox_client, mailbox_poller
from app.services.mailbox_client import MailboxError, resolve_mail_host
from tests.conftest import TestSessionLocal, login_as
from tests.imap_server import FakeImapServer


@pytest_asyncio.fixture
async def imap(tmp_path, monkeypatch):
    server = FakeImapServer(tmp_path)
    monkeypatch.setenv("SSL_CERT_FILE", server.cert_file)
    monkeypatch.setattr(settings, "MAILBOX_CONNECT_TIMEOUT_SECONDS", 5)
    yield server
    server.stop()
    async with TestSessionLocal() as db:  # later tests must not poll this one's server
        await db.execute(update(SourceMailbox).values(is_active=False))
        await db.commit()


def _raw(subject="Printer on fire", body="It burns", sender="reporter@example.org", **headers) -> bytes:
    msg = EmailMessage()
    msg["From"] = f"Rita Reporter <{sender}>"
    msg["To"] = headers.pop("to", "help@example.com")
    msg["Subject"] = subject
    if (mid := headers.pop("message_id", f"<{uuid.uuid4()}@example.org>")) is not None:
        msg["Message-ID"] = mid
    for name, value in headers.items():
        msg[name.replace("_", "-")] = value
    msg.set_content(body)
    return msg.as_bytes()


async def _project(client, code="EXTA") -> dict:
    return next(p for p in (await client.get("/projects")).json()["data"] if p["code"] == code)


async def _connect(client, server, **over) -> dict:
    """Creates an IMAP mailbox and performs the first, empty sync."""
    await login_as(client, "superadmin@opsdesk-test.com")
    body = {
        "provider": "imap",
        "mailbox_address": f"m{uuid.uuid4().hex[:8]}@example.com",
        "project_id": (await _project(client))["id"],
        "connection": {"host": "localhost", "port": str(server.port), "username": "help", "password": server.password},
        **over,
    }
    res = await client.post("/notifications/mailboxes", json=body)
    assert res.status_code == 200, res.text
    await mailbox_poller.sync_mailbox(uuid.UUID(res.json()["mailbox"]["id"]))
    return {**body, **res.json()["mailbox"], "connection": body["connection"]}


async def _sync(client, mailbox) -> dict:
    assert (await client.post(f"/notifications/mailboxes/{mailbox['id']}/sync")).status_code == 202
    await mailbox_poller.sync_mailbox(uuid.UUID(mailbox["id"]))
    return await _state(client, mailbox)


async def _state(client, mailbox) -> dict:
    rows = (await client.get("/notifications/mailboxes")).json()["data"]
    return next(m for m in rows if m["id"] == mailbox["id"])


async def _count(model, *where) -> int:
    async with TestSessionLocal() as db:
        return (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()


async def test_new_mail_becomes_tickets_once_and_replies_are_threaded(client, imap):
    imap.add(_raw("Old mail from before"))
    box = await _connect(client, imap)
    assert (await _state(client, box))["last_sync_status"] == "ok"
    assert await _count(Ticket, Ticket.subject == "Old mail from before") == 0

    subject = f"Broken lift {uuid.uuid4().hex[:6]}"
    raw = _raw(subject, "password: hunter2hunter2")
    imap.add(raw)
    state = await _sync(client, box)
    assert state["last_sync_count"] == 1 and state["last_error"] is None and not state["sync_pending"]
    async with TestSessionLocal() as db:
        ticket = (await db.execute(select(Ticket).where(Ticket.subject == subject))).scalar_one()
    assert ticket.source == "email" and "hunter2" not in ticket.original_description

    imap.add(raw)  # delivered twice
    imap.add(_raw("Re: hello", "Thanks!", to=f"support+{ticket.ticket_token}@example.com"))
    imap.add(_raw(f"Re: #{ticket.ticket_number}", "Any news?"))
    imap.add(_raw("Out of office", Auto_Submitted="auto-replied"))
    imap.add(_raw("Undelivered", Return_Path="<>"))
    assert (await _sync(client, box))["last_sync_count"] == 2
    assert await _count(Ticket, Ticket.subject == subject) == 1
    assert await _count(TicketComment, TicketComment.ticket_id == ticket.id) == 2
    assert await _count(Ticket, Ticket.subject.in_(["Out of office", "Undelivered"])) == 0
    # Reading never changes the mailbox
    assert not any(c.startswith(("SELECT", "UID STORE", "EXPUNGE")) for c in imap.commands)


async def test_unusual_messages_do_not_block_the_mailbox(client, imap):
    box = await _connect(client, imap)
    imap.add(b"\xff\xfe garbage without any header")
    imap.add(_raw("No id", message_id=None))
    imap.add(_raw("Long id", message_id=f"<{'x' * 400}@example.org>"))
    imap.add(b"From: a@example.org\r\nSubject: Bad charset\r\nContent-Type: text/plain; charset=nope\r\n\r\nHi \xff\r\n")
    good = f"After the garbage {uuid.uuid4().hex[:6]}"
    imap.add(_raw(good))
    state = await _sync(client, box)
    assert (state["last_sync_status"], state["last_sync_count"]) == ("ok", 4)
    assert await _count(Ticket, Ticket.subject == good) == 1
    assert await _count(EmailDeliveryLog, EmailDeliveryLog.event_type == "email_unreadable") == 1


async def test_failures_are_reported_without_secrets_and_back_off(client, imap):
    box = await _connect(client, imap)
    imap.password = "changed on the server"
    state = await _sync(client, box)
    assert state["last_sync_status"] == "error" and "refused the sign-in" in state["last_error"]
    assert "banner" not in state["last_error"] and "correct horse" not in str(state)
    logins = imap.logins
    await mailbox_poller.sync_due_mailboxes()
    assert imap.logins == logins  # waits before trying again

    async with TestSessionLocal() as db:
        row = await db.get(SourceMailbox, uuid.UUID(box["id"]))
    later = row.last_sync_at + datetime.timedelta(seconds=row.polling_interval_seconds)
    assert not mailbox_poller.is_due(row, later)
    assert mailbox_poller.is_due(row, later + datetime.timedelta(hours=1))


async def test_mail_without_a_target_project_stays_in_the_mailbox(client, imap):
    box = await _connect(client, imap, project_id=None)
    subject = f"Homeless {uuid.uuid4().hex[:6]}"
    imap.add(_raw(subject))
    state = await _sync(client, box)
    assert state["last_sync_status"] == "error" and "project" in state["last_error"]
    fixed = {k: box[k] for k in ("provider", "mailbox_address")} | {"project_id": (await _project(client))["id"]}
    assert (await client.post("/notifications/mailboxes", json=fixed)).status_code == 200  # keeps the connection
    assert (await _sync(client, box))["last_sync_count"] == 1
    assert await _count(Ticket, Ticket.subject == subject) == 1


async def test_batches_renumbered_folders_and_parallel_workers(client, imap, monkeypatch):
    box = await _connect(client, imap)
    tag = uuid.uuid4().hex[:6]
    for n in range(5):
        imap.add(_raw(f"Batch {tag} {n}"))
    monkeypatch.setattr(settings, "MAILBOX_MAX_MESSAGES_PER_SYNC", 3)
    assert (await _sync(client, box))["last_sync_count"] == 3

    # The server gives every message a new number: nothing is lost, nothing is doubled
    imap.uid_validity = 2
    imap.messages = {uid + 100: raw for uid, raw in imap.messages.items()}
    monkeypatch.setattr(settings, "MAILBOX_MAX_MESSAGES_PER_SYNC", 50)
    await client.post(f"/notifications/mailboxes/{box['id']}/sync")
    await asyncio.gather(*(mailbox_poller.sync_mailbox(uuid.UUID(box["id"])) for _ in range(4)))
    assert await _count(Ticket, Ticket.subject.like(f"Batch {tag}%")) == 5


async def test_credentials_are_encrypted_hidden_and_not_sent_to_a_new_server(client, imap):
    box = await _connect(client, imap)
    listing = (await client.get("/notifications/mailboxes")).text
    assert "correct horse" not in listing and (await _state(client, box))["has_credentials"]
    async with TestSessionLocal() as db:
        row = await db.get(SourceMailbox, uuid.UUID(box["id"]))
    assert "correct horse" not in str(row.connection) + row.credentials_enc
    assert "correct horse" in decrypt_secret(row.credentials_enc)

    edit = {k: box[k] for k in ("provider", "mailbox_address", "project_id")}
    same = {k: v for k, v in box["connection"].items() if k != "password"}
    res = await client.post("/notifications/mailboxes", json={**edit, "connection": same})
    assert res.status_code == 200
    for changed in ({"host": "evil.example"}, {"username": "other"}, {"port": "1"}):
        res = await client.post("/notifications/mailboxes", json={**edit, "connection": {**same, **changed}})
        assert res.status_code == 400 and "Password" in res.json()["detail"]
    for bad in ({"host": "a b"}, {"port": "99999"}, {"username": "x\r\nA1 LOGOUT"}, {"nope": "1"}):
        res = await client.post("/notifications/mailboxes", json={**edit, "connection": {**box["connection"], **bad}})
        assert res.status_code == 400, bad
    res = await client.post("/notifications/mailboxes", json={**edit, "provider": "webhook"})
    assert not res.json()["mailbox"]["has_credentials"]
    assert (await client.post(f"/notifications/mailboxes/{box['id']}/sync")).status_code == 409


async def test_oauth_mailbox(client, imap, monkeypatch):
    requests = []

    def token(url, form):
        requests.append((url, form))
        return "token-1"

    monkeypatch.setattr(mailbox_client, "_fetch_token", token)
    monkeypatch.setattr(mailbox_client, "resolve_mail_host", lambda host, port: ["127.0.0.1"])
    original = mailbox_client._PinnedIMAP
    monkeypatch.setattr(
        mailbox_client, "_PinnedIMAP", lambda host, port, ip, timeout: original("localhost", imap.port, ip, timeout)
    )
    for provider, extra, grant in (
        ("gmail_oauth", {"refresh_token": "r"}, "refresh_token"),
        ("ms_graph", {"tenant_id": "contoso.example"}, "client_credentials"),
    ):
        box = await _connect(
            client, imap, provider=provider, connection={"client_id": "c", "client_secret": "s", **extra}
        )
        assert (await _state(client, box))["last_sync_status"] == "ok"
        assert requests[-1][1]["grant_type"] == grant
    assert "contoso.example" in requests[-1][0]
    imap.oauth_token = "revoked"
    assert "refused the sign-in" in (await _sync(client, box))["last_error"]


async def test_permissions_and_switches(client, imap, monkeypatch):
    box = await _connect(client, imap)
    providers = (await client.get("/notifications/mailbox-providers")).json()
    assert {p["key"] for p in providers["data"]} == set(settings.MAILBOX_PROVIDERS)
    monkeypatch.setattr(settings, "MAILBOX_PROVIDERS", ["webhook"])
    body = {k: box[k] for k in ("provider", "mailbox_address", "connection")}
    assert (await client.post("/notifications/mailboxes", json=body)).status_code == 400
    monkeypatch.setattr(settings, "MAILBOX_POLLING_ENABLED", False)
    assert (await client.post(f"/notifications/mailboxes/{box['id']}/sync")).status_code == 409
    await login_as(client, "junior@opsdesk-test.com")
    assert (await client.get("/notifications/mailbox-providers")).status_code == 403
    assert (await client.post(f"/notifications/mailboxes/{box['id']}/sync")).status_code == 403


async def test_untrusted_certificate_is_refused(client, imap, monkeypatch):
    monkeypatch.delenv("SSL_CERT_FILE")
    box = await _connect(client, imap)
    assert "certificate" in (await _state(client, box))["last_error"] and imap.logins == 0


@pytest.mark.parametrize("address", ["127.0.0.1", "10.1.2.3", "169.254.169.254", "::1", "::ffff:192.168.0.1", "100.64.0.1"])
def test_private_servers_are_refused_in_production(address, monkeypatch):
    monkeypatch.setattr(settings, "MAILBOX_ALLOW_PRIVATE_HOSTS", False)
    monkeypatch.setattr(mailbox_client.socket, "getaddrinfo", lambda *a, **k: [
        (0, 0, 0, "", ("93.184.216.34", 993)), (0, 0, 0, "", (address, 993)),
    ])
    with pytest.raises(MailboxError):
        resolve_mail_host("mail.example.com", 993)


def test_message_parsing():
    msg = EmailMessage()
    msg["From"] = "=?utf-8?q?J=C3=BCrgen?= <j@example.org>"
    msg["To"] = "Desk <desk@example.com>"
    msg["Delivered-To"] = "support+tk-abc@example.com"
    msg["Subject"] = "=?utf-8?b?w5xiZXI=?="
    msg.set_content("<style>x{}</style><p>Hello</p><script>bad()</script>A &amp; B<br>C", subtype="html")
    msg.add_attachment(b"%PDF", maintype="application", subtype="pdf", filename="offer.pdf")
    mail = parse_message(msg.as_bytes(), "desk@example.com")
    assert (mail.from_name, mail.subject, mail.to_email) == ("Jürgen", "Über", "support+tk-abc@example.com")
    assert mail.body_text.startswith("Hello") and "bad()" not in mail.body_text and "x{}" not in mail.body_text
    assert "Hello\nA & B\nC" in mail.body_text and [f.name for f in mail.files] == ["offer.pdf"]
    assert html_to_text("<div>a</div>\n\n\n<div>b</div>").split() == ["a", "b"]
