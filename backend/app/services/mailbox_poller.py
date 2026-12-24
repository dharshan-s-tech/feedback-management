"""
Imports new mail from connected mailboxes.

The position in the folder (last UID) moves only after a message was filed. If the worker stops in
between, the message is read again and recognised by its Message-ID, so mail is neither lost nor doubled.
"""
from __future__ import annotations
import asyncio
import datetime
import json
import logging
import time
import uuid
from typing import Any, Optional

from sqlalchemy import or_, select, update

from app.core.config import settings
from app.core.crypto import DecryptionError, decrypt_secret
from app.db.session import AsyncSessionLocal
from app.models import EmailDeliveryLog, SourceMailbox
from app.modules.email_ingestion.mime_parser import fallback_message_id, parse_message
from app.modules.email_ingestion.service import IngestionRejected, ingest_email
from app.services.mailbox_client import ImapMailbox, MailboxError, MailboxLogin
from app.services.mailbox_providers import available_providers

logger = logging.getLogger("opsdesk.mailbox")

SYNC_JOB_SECONDS = 600
_RUN_SECONDS = 240  # stop taking new messages after this, the next run continues
_LEASE = datetime.timedelta(seconds=SYNC_JOB_SECONDS)  # after a crash, another run may take over
_PARALLEL = 5
_MAX_BACKOFF_SECONDS = 3600


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def is_due(mailbox: SourceMailbox, now: datetime.datetime) -> bool:
    if mailbox.sync_requested_at or not mailbox.last_sync_at:
        return True
    # A mailbox that keeps failing is tried less and less often, so accounts are not locked out
    wait = min(mailbox.polling_interval_seconds * 2 ** min(mailbox.failure_count, 10), _MAX_BACKOFF_SECONDS)
    wait = max(wait, mailbox.polling_interval_seconds)
    return now - mailbox.last_sync_at >= datetime.timedelta(seconds=wait)


class _Superseded(Exception):
    """The mailbox was reconfigured, or another run took over."""


async def _save(mailbox_id: uuid.UUID, lease: datetime.datetime, **values: Any) -> None:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            update(SourceMailbox)
            .where(SourceMailbox.id == mailbox_id, SourceMailbox.sync_started_at == lease)
            .values(**values)
            .returning(SourceMailbox.id)
        )
        saved = result.scalar_one_or_none()
        await db.commit()
    if saved is None:
        raise _Superseded


async def _claim(mailbox_id: uuid.UUID) -> Optional[SourceMailbox]:
    now = _now()
    async with AsyncSessionLocal() as db:
        mailbox = (
            await db.execute(
                select(SourceMailbox).where(SourceMailbox.id == mailbox_id).with_for_update(skip_locked=True)
            )
        ).scalar_one_or_none()
        if not mailbox or not mailbox.is_active or not is_due(mailbox, now):
            return None
        if mailbox.sync_started_at and mailbox.sync_started_at > now - _LEASE:
            return None
        mailbox.sync_started_at = now
        mailbox.sync_requested_at = None
        await db.commit()
        return mailbox


async def _file_message(mailbox: SourceMailbox, raw: bytes) -> bool:
    """Files one message. Unreadable mail is logged and passed over, so it cannot block the mailbox."""
    async with AsyncSessionLocal() as db:
        try:
            mail = await asyncio.to_thread(parse_message, raw, mailbox.mailbox_address)
        except Exception as exc:  # the parser meets arbitrary input
            logger.warning("Unreadable message in mailbox %s: %s", mailbox.id, type(exc).__name__)
            message_id = fallback_message_id(raw)
            known = await db.execute(select(EmailDeliveryLog.id).where(EmailDeliveryLog.message_id == message_id))
            if known.first() is None:
                db.add(
                    EmailDeliveryLog(
                        project_id=mailbox.project_id,
                        direction="inbound",
                        event_type="email_unreadable",
                        message_id=message_id,
                        to_emails=[mailbox.mailbox_address],
                        cc_emails=[],
                        subject="(unreadable message)",
                        body_text="This message could not be read. Please open it in the mailbox.",
                        status="failed",
                    )
                )
                await db.commit()
            return False
        result = await ingest_email(db, mail, mailbox)
        return "action" in result


async def _import_new_mail(mailbox: SourceMailbox, lease: datetime.datetime) -> int:
    try:
        secrets = json.loads(decrypt_secret(mailbox.credentials_enc or ""))
    except DecryptionError as exc:
        raise MailboxError("The stored credentials cannot be read. Please enter them again") from exc

    client = ImapMailbox(
        MailboxLogin(mailbox.provider, mailbox.mailbox_address, dict(mailbox.connection), secrets)
    )
    imported = 0
    deadline = time.monotonic() + _RUN_SECONDS
    try:
        await asyncio.to_thread(client.open)
        last_uid = mailbox.last_uid
        if last_uid is None:
            # First connection: old mail stays where it is, only mail from now on becomes tickets
            last_uid = client.uid_next - 1
        elif mailbox.uid_validity != client.uid_validity:
            # The server renumbered the folder. Look again at recent mail; known messages are recognised.
            since = (mailbox.last_success_at or _now()) - datetime.timedelta(days=1)
            recent = await asyncio.to_thread(client.uids_since, since)
            last_uid = (recent[0] if recent else client.uid_next) - 1
        await _save(mailbox.id, lease, uid_validity=client.uid_validity, last_uid=last_uid)

        uids = await asyncio.to_thread(client.uids_after, last_uid)
        for uid in uids[: settings.MAILBOX_MAX_MESSAGES_PER_SYNC]:
            if time.monotonic() > deadline:
                break
            raw = await asyncio.to_thread(client.fetch, uid)
            if raw:
                imported += await _file_message(mailbox, raw)
            await _save(mailbox.id, lease, last_uid=uid)
        return imported
    finally:
        await asyncio.to_thread(client.close)


async def sync_mailbox(mailbox_id: uuid.UUID) -> Optional[int]:
    """Runs one import. Returns the number of filed messages, or None if the mailbox was not due or failed."""
    mailbox = await _claim(mailbox_id)
    if not mailbox or not mailbox.sync_started_at:
        return None
    lease = mailbox.sync_started_at
    error: Optional[str] = None
    imported = 0
    try:
        imported = await _import_new_mail(mailbox, lease)
    except _Superseded:
        return None
    except MailboxError as exc:
        error = str(exc)
    except IngestionRejected as exc:
        error = exc.detail
    except OSError:
        error = "The connection to the mail server was lost"
    except Exception:
        logger.exception("Mailbox %s could not be synchronised", mailbox_id)
        error = "Unexpected problem. The worker log has the details"

    now = _now()
    outcome: dict[str, Any] = {"last_sync_at": now, "last_error": error, "sync_started_at": None}
    if error:
        logger.warning("Mailbox %s failed: %s", mailbox_id, error)
        outcome |= {"last_sync_status": "error", "failure_count": SourceMailbox.failure_count + 1}
    else:
        outcome |= {
            "last_sync_status": "ok", "failure_count": 0, "last_success_at": now, "last_sync_count": imported,
        }
    try:
        await _save(mailbox_id, lease, **outcome)
    except _Superseded:
        return None
    return None if error else imported


async def sync_due_mailboxes() -> int:
    """Total number of messages filed."""
    polled = [p.key for p in available_providers() if p.polled]
    now = _now()
    async with AsyncSessionLocal() as db:
        mailboxes = (
            await db.execute(
                select(SourceMailbox).where(
                    SourceMailbox.is_active.is_(True),
                    SourceMailbox.credentials_enc.is_not(None),
                    SourceMailbox.provider.in_(polled),
                    or_(SourceMailbox.sync_started_at.is_(None), SourceMailbox.sync_started_at < now - _LEASE),
                )
            )
        ).scalars().all()
    gate = asyncio.Semaphore(_PARALLEL)

    async def run(mailbox_id: uuid.UUID) -> int:
        async with gate:
            return await sync_mailbox(mailbox_id) or 0

    return sum(await asyncio.gather(*(run(m.id) for m in mailboxes if is_due(m, now))))
