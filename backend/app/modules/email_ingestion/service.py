"""Turns one inbound email into a ticket or a ticket reply. Used by the webhook and by the mailbox poller."""
from __future__ import annotations
import logging
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from pydantic import BaseModel, Field, PrivateAttr
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.sanitizer import redact_secrets, single_line
from app.models import Attachment, EmailDeliveryLog, Project, ProjectMembership, Role, SourceMailbox, Ticket, TicketComment, User
from app.modules.email_ingestion.reply_text import strip_reply, strip_signature
from app.modules.email_ingestion.sender_checks import emails_in_last_hour, is_known_sender, looks_forged
from app.modules.email_ingestion.thread_tracker import parse_ticket_token
from app.modules.evidence_vault.scanner import ClamAVScanner, ScanVerdict
from app.modules.evidence_vault.storage import discard_attachment, store_attachment
from app.services.audit_service import record_audit
from app.services.email_service import email_dispatcher
from app.services.ticket_service import (
    TICKET_NUMBER_RE,
    find_initial_status,
    generate_ticket_number,
    generate_ticket_token,
)

logger = logging.getLogger("opsdesk.inbound")

WAITING = "waiting_for_review"  # status of a held email in the log
DISCARDED = "discarded"
MAX_MESSAGE_ID = 240
MAX_BODY = 500_000


class IngestionRejected(Exception):
    """The email itself is fine, but this installation is not configured to file it."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class InboundFile(NamedTuple):
    name: str
    content: bytes


class InboundEmail(BaseModel):
    message_id: str = Field(..., min_length=1, max_length=MAX_MESSAGE_ID)
    from_email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    from_name: Optional[str] = Field(None, max_length=500)
    to_email: str = Field(..., max_length=320)
    subject: str = Field("", max_length=2000)
    body_text: str = Field("", max_length=MAX_BODY)
    project_code: Optional[str] = Field(None, max_length=20)
    headers: Optional[Dict[str, Any]] = None
    # Set by the mailbox poller only: a gateway cannot send files this way
    _files: List[InboundFile] = PrivateAttr(default_factory=list)

    def attach(self, files: List[InboundFile]) -> None:
        self._files = files

    @property
    def files(self) -> List[InboundFile]:
        return self._files


async def _may_reply_by_subject(db: AsyncSession, ticket: Ticket, sender: str) -> bool:
    """
    Ticket numbers are guessable, so quoting one in a subject only threads the mail when the sender
    is already involved: the reporter, a member of the project, or active staff. Everybody else
    becomes a new ticket. The secret reply token in the To address needs no such check.
    """
    if str((ticket.custom_fields or {}).get("reporter_email", "")).lower() == sender:
        return True
    user = (await db.execute(select(User).where(User.email == sender, User.is_active.is_(True)))).scalar_one_or_none()
    if not user:
        return False
    if user.role.dashboard_archetype != "client" or user.id == ticket.raised_by_id:
        return True
    member = await db.execute(
        select(ProjectMembership.id).where(
            ProjectMembership.project_id == ticket.project_id, ProjectMembership.user_id == user.id
        )
    )
    return ticket.is_client_visible and member.scalar_one_or_none() is not None


async def _find_ticket(db: AsyncSession, mail: InboundEmail, sender: str) -> Optional[Ticket]:
    """The ticket this email answers, if any."""
    token = parse_ticket_token(mail.to_email)
    matched_ticket: Optional[Ticket] = None
    if token:
        matched_ticket = (await db.execute(select(Ticket).where(Ticket.ticket_token == token, Ticket.is_deleted.is_(False)))).scalar_one_or_none()
    if not matched_ticket and mail.subject:
        m = TICKET_NUMBER_RE.search(mail.subject.upper())
        if m:
            candidate = (
                await db.execute(select(Ticket).where(Ticket.ticket_number == m.group(1), Ticket.is_deleted.is_(False)))
            ).scalar_one_or_none()
            if candidate and await _may_reply_by_subject(db, candidate, sender):
                matched_ticket = candidate
    return matched_ticket


async def _find_project(
    db: AsyncSession, mail: InboundEmail, mailbox: Optional[SourceMailbox]
) -> Optional[Project]:
    """
    Explicit project_code, source mailbox (polled or addressed), then the configured default.
    Unmatched mail is refused rather than filed under an arbitrary client's project.
    """
    target_project: Optional[Project] = None
    if mail.project_code:
        target_project = (
            await db.execute(select(Project).where(Project.code == mail.project_code.strip().upper()))
        ).scalar_one_or_none()
    if not target_project and mailbox and mailbox.project_id:
        target_project = await db.get(Project, mailbox.project_id)
    if not target_project:
        mb = (
            await db.execute(
                select(SourceMailbox).where(
                    SourceMailbox.mailbox_address == mail.to_email.strip().lower(),
                    SourceMailbox.is_active.is_(True),
                )
            )
        ).scalar_one_or_none()
        if mb and mb.project_id:
            target_project = (await db.execute(select(Project).where(Project.id == mb.project_id))).scalar_one_or_none()
    if not target_project and settings.INBOUND_DEFAULT_PROJECT_CODE:
        target_project = (
            await db.execute(
                select(Project).where(func.upper(Project.code) == settings.INBOUND_DEFAULT_PROJECT_CODE.strip().upper())
            )
        ).scalar_one_or_none()
    return target_project


async def _is_staff(db: AsyncSession, sender: str) -> bool:
    row = await db.execute(
        select(User.id)
        .join(Role, Role.id == User.role_id)
        .where(User.email == sender, User.is_active.is_(True), Role.dashboard_archetype != "client")
    )
    return row.first() is not None


async def _import_files(ticket_id: Any, files: List[InboundFile]) -> Tuple[List[Attachment], List[str]]:
    """The same checks as for uploads. Returns the stored files and, in words, why others were left out."""
    stored: List[Attachment] = []
    refused: List[str] = []
    limit = settings.MAX_UPLOAD_SIZE_BYTES
    scanner = ClamAVScanner()
    try:
        for index, file in enumerate(files):
            name = single_line(file.name, 120)
            if index >= settings.INBOUND_MAX_FILES_PER_EMAIL:
                refused.append(f"{name} (only {settings.INBOUND_MAX_FILES_PER_EMAIL} files per email)")
            elif len(file.content) > limit:
                refused.append(f"{name} (larger than {limit / 1024 / 1024:g} MB)")
            else:
                scan = await scanner.scan_bytes(file.content, file.name)
                if scan.verdict in (ScanVerdict.INFECTED, ScanVerdict.REJECTED_MIME):
                    refused.append(f"{name} ({scan.reason or scan.virus_name})")
                else:
                    stored.append(
                        await store_attachment(
                            ticket_id=ticket_id, uploaded_by_id=None, file_name=file.name, content=file.content, scan=scan
                        )
                    )
    except Exception:
        await _discard_files(stored)
        raise
    return stored, refused


async def _discard_files(files: List[Attachment]) -> None:
    for att in files:
        await discard_attachment(att)


def _with_note(body: str, text: str, names: List[str]) -> str:
    return f"{body}\n\n[{text}: {', '.join(names)}]" if names else body


async def _hold_reason(db: AsyncSession, mail: InboundEmail, sender: str, is_reply: bool, received: int) -> Optional[str]:
    if looks_forged(mail.headers):
        return "The mail server could not confirm the sender. The address may be forged."
    limit = settings.INBOUND_MAX_EMAILS_PER_SENDER_PER_HOUR
    if limit and received >= limit:
        return f"More than {limit} emails from this address within an hour"
    # An answer to a ticket proves enough: it carries the secret address or comes from somebody involved
    if not is_reply and settings.INBOUND_UNKNOWN_SENDERS == "review" and not await is_known_sender(db, sender):
        return "Nobody with this email address is known here"
    return None


async def ingest_email(
    db: AsyncSession, mail: InboundEmail, mailbox: Optional[SourceMailbox] = None
) -> Dict[str, Any]:
    """Files the email, or keeps it for review, and commits. `mailbox` is the polled one it was found in, if any."""
    if email_dispatcher.is_system_email(mail.from_email, mail.headers):
        return {"status": "ignored", "reason": "loop_detected"}

    message_id = mail.message_id.strip()
    sender = mail.from_email.strip().lower()
    # Gateways redeliver in parallel; the lock makes the duplicate check below race-free
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:mid, 0))"), {"mid": message_id})

    # Deduplication by RFC 2822 Message-ID
    dup = (
        await db.execute(
            select(EmailDeliveryLog.id).where(
                EmailDeliveryLog.direction == "inbound",
                EmailDeliveryLog.message_id == message_id,
            )
        )
    ).scalars().first()
    if dup:
        return {"status": "success", "duplicate": True}

    received = await emails_in_last_hour(db, sender)
    limit = settings.INBOUND_MAX_EMAILS_PER_SENDER_PER_HOUR
    if limit and received >= 2 * limit:
        # The first ones above the limit wait for review. A flood must not fill the database.
        logger.warning("Too many emails from one address, message ignored")
        return {"status": "ignored", "reason": "too_many_emails"}

    ticket = await _find_ticket(db, mail, sender)
    if ticket:
        project = await db.get(Project, ticket.project_id)
    else:
        project = await _find_project(db, mail, mailbox)
    if not project:
        raise IngestionRejected(422, "No target project configured for inbound email")

    log = EmailDeliveryLog(
        project_id=project.id,
        direction="inbound",
        event_type="email_received",
        message_id=message_id,
        sender_email=sender,
        sender_name=single_line(mail.from_name or "", 120) or sender[:120],
        to_emails=[mail.to_email],
        cc_emails=[],
        # Subjects leak credentials just as easily as bodies
        subject=single_line(redact_secrets(mail.subject).sanitized_text, 240) or "(no subject)",
        body_text=redact_secrets(mail.body_text).sanitized_text.replace("\x00", "").strip() or "(empty message)",
    )
    reason = await _hold_reason(db, mail, sender, ticket is not None, received)
    if reason:
        first = (
            await db.execute(
                select(EmailDeliveryLog.id)
                .where(EmailDeliveryLog.project_id == project.id, EmailDeliveryLog.status == WAITING)
                .limit(1)
            )
        ).first() is None
        log.status = WAITING
        log.error_message = reason
        # Files of strangers are not stored, they stay in the mailbox
        log.body_text = _with_note(
            strip_reply(log.body_text) if ticket else strip_signature(log.body_text), "Files that were not imported", [single_line(f.name, 120) for f in mail.files[:50]]
        )
        db.add(log)
        if first:  # one message for the whole queue, not one per email
            await email_dispatcher.notify_email_waiting(db, project)
        await db.commit()
        return {"status": WAITING, "reason": reason}

    db.add(log)
    result = await _file_email(db, log, project, ticket, mail.files)
    return {**result, "redactions_applied": redact_secrets(mail.body_text).redaction_count}


async def accept_held_email(db: AsyncSession, log: EmailDeliveryLog) -> Dict[str, Any]:
    """Files an email that was waiting for review, and commits."""
    mail = InboundEmail(
        message_id=log.message_id or str(log.id),
        from_email=log.sender_email or "",
        to_email=log.to_emails[0],
        subject=log.subject,
    )
    project = await db.get(Project, log.project_id) if log.project_id else None
    if not project:
        raise IngestionRejected(409, "The project of this email no longer exists")
    ticket = await _find_ticket(db, mail, mail.from_email)
    if ticket and ticket.project_id != project.id:
        ticket = None
    return await _file_email(db, log, project, ticket, [])


async def _file_email(
    db: AsyncSession, log: EmailDeliveryLog, project: Project, ticket: Optional[Ticket], files: List[InboundFile]
) -> Dict[str, Any]:
    """Turns the logged email into a reply or a new ticket."""
    sender = log.sender_email or ""
    sender_name = log.sender_name or sender
    log.status = "ingested"
    log.error_message = None
    is_reply = ticket is not None
    by_staff = is_reply and await _is_staff(db, sender)
    body = strip_reply(log.body_text) if is_reply else strip_signature(log.body_text)
    body = body or log.body_text

    if not ticket:
        open_status = await find_initial_status(db, project.id)
        if not open_status:
            raise IngestionRejected(500, "No active workflow statuses configured")
        ticket = Ticket(
            ticket_number=await generate_ticket_number(db, project.code),
            ticket_token=generate_ticket_token(),
            project_id=project.id,
            status_id=open_status.id,
            severity="medium",  # Manual triage adjusts severity explicitly
            source="email",
            raised_by_perspective="client",
            subject=log.subject[:240],
            original_description=body,
            raised_by_name=sender_name,
            # Internal projects have no clients
            is_client_visible=project.space_type == "external",
            custom_fields={"reporter_email": sender},
        )
        db.add(ticket)
        await db.flush()

    stored: List[Attachment] = []
    if by_staff:
        # Clients see the files of a ticket, and staff answer without thinking of that
        body = _with_note(
            body, "Files that were not added, please upload them in the ticket", [single_line(f.name, 120) for f in files]
        )
    else:
        stored, refused = await _import_files(ticket.id, files)
        body = _with_note(body, "Files that were not accepted", refused)

    try:
        db.add_all(stored)
        log.ticket_id = ticket.id
        if is_reply:
            log.event_type = "email_reply_appended"
            action, what = "ticket.email_reply", f"Appended inbound email reply to #{ticket.ticket_number}"
            db.add(
                TicketComment(
                    ticket_id=ticket.id,
                    author_name=sender_name,
                    author_role_label="Email Reply",
                    # Staff answer their notification emails without thinking of the client: keep that private
                    visibility="dev_internal" if by_staff else "client_public",
                    content=body,
                )
            )
        else:
            log.event_type = "email_ticket_created"
            action = "ticket.created_from_email"
            what = f"Logged email ticket #{ticket.ticket_number} into {project.name} for review"
            ticket.original_description = body
        await record_audit(
            db,
            actor=None,
            actor_name_override=sender_name,
            actor_role_override="Inbound Email",
            action=action,
            entity_type="ticket",
            entity_id=str(ticket.id),
            project_id=project.id,
            ticket_id=ticket.id,
            ticket_serial_no=ticket.serial_no,
            what_changed=what + (f" with {len(stored)} file(s)" if stored else ""),
        )
        if not is_reply:
            await email_dispatcher.notify_ticket_event(
                db,
                ticket=ticket,
                event_type="new_feedback",
                headline="New Email Ticket Logged",
                intro=f"Inbound email from {sender} logged as #{ticket.ticket_number} in {project.name}.",
                extra_to=[sender],
                extra_intro=(
                    f"Thank you, we received your email and created ticket #{ticket.ticket_number}. "
                    "Answer this email to add more details. Please never send passwords or other secrets by email, "
                    "and upload private files after signing in."
                ),
            )
        await db.commit()
    except Exception:
        await _discard_files(stored)
        raise
    return {
        "status": "success",
        "action": "appended_to_thread" if is_reply else "ticket_created",
        "ticket_number": ticket.ticket_number,
    }
