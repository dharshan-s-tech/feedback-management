"""Turns one inbound email into a ticket or a ticket reply. Used by the webhook and by the mailbox poller."""
from __future__ import annotations
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.sanitizer import redact_secrets, single_line
from app.models import EmailDeliveryLog, Project, ProjectMembership, Role, SourceMailbox, Ticket, TicketComment, User
from app.modules.email_ingestion.thread_tracker import parse_ticket_token
from app.services.audit_service import record_audit
from app.services.email_service import email_dispatcher
from app.services.ticket_service import (
    TICKET_NUMBER_RE,
    find_initial_status,
    generate_ticket_number,
    generate_ticket_token,
)

MAX_MESSAGE_ID = 240
MAX_BODY = 500_000


class IngestionRejected(Exception):
    """The email itself is fine, but this installation is not configured to file it."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class InboundEmail(BaseModel):
    message_id: str = Field(..., min_length=1, max_length=MAX_MESSAGE_ID)
    from_email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    from_name: Optional[str] = Field(None, max_length=500)
    to_email: str = Field(..., max_length=320)
    subject: str = Field("", max_length=2000)
    body_text: str = Field("", max_length=MAX_BODY)
    project_code: Optional[str] = Field(None, max_length=20)
    headers: Optional[Dict[str, Any]] = None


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


async def ingest_email(
    db: AsyncSession, mail: InboundEmail, mailbox: Optional[SourceMailbox] = None
) -> Dict[str, Any]:
    """Files the email and commits. `mailbox` is the polled mailbox it was found in, if any."""
    if email_dispatcher.is_system_email(mail.from_email, mail.headers):
        return {"status": "ignored", "reason": "loop_detected"}

    message_id = mail.message_id.strip()
    sender = mail.from_email.strip().lower()
    sender_name = single_line(mail.from_name or "", 120) or sender[:120]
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

    scrubbed = redact_secrets(mail.body_text)
    # Subjects leak credentials just as easily as bodies
    subject = single_line(redact_secrets(mail.subject).sanitized_text, 240) or "(no subject)"
    body = scrubbed.sanitized_text.replace("\x00", "").strip() or "(empty message)"

    # Check reply threading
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

    if matched_ticket:
        # Staff answer their notification emails without thinking of the client: keep that private
        by_staff = (
            await db.execute(
                select(User.id)
                .join(Role, Role.id == User.role_id)
                .where(User.email == sender, User.is_active.is_(True), Role.dashboard_archetype != "client")
            )
        ).scalar_one_or_none()
        comment = TicketComment(
            ticket_id=matched_ticket.id,
            author_name=sender_name,
            author_role_label="Email Reply",
            visibility="dev_internal" if by_staff else "client_public",
            content=body,
        )
        db.add(comment)
        db.add(
            EmailDeliveryLog(
                project_id=matched_ticket.project_id,
                ticket_id=matched_ticket.id,
                direction="inbound",
                event_type="email_reply_appended",
                message_id=message_id,
                to_emails=[mail.to_email],
                cc_emails=[],
                subject=subject,
                body_text=body,
                status="ingested",
            )
        )
        await record_audit(
            db,
            actor=None,
            actor_name_override=sender_name,
            actor_role_override="Inbound Email",
            action="ticket.email_reply",
            entity_type="ticket",
            entity_id=str(matched_ticket.id),
            project_id=matched_ticket.project_id,
            ticket_id=matched_ticket.id,
            ticket_serial_no=matched_ticket.serial_no,
            what_changed=f"Appended inbound email reply to #{matched_ticket.ticket_number}",
        )
        await db.commit()
        return {"status": "success", "action": "appended_to_thread", "ticket_number": matched_ticket.ticket_number}

    # Resolve target project: explicit project_code, source mailbox (polled or addressed), then the configured default.
    # Unmatched mail is refused rather than filed under an arbitrary client's project.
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
    if not target_project:
        raise IngestionRejected(422, "No target project configured for inbound email")

    open_status = await find_initial_status(db, target_project.id)
    if not open_status:
        raise IngestionRejected(500, "No active workflow statuses configured")

    ticket = Ticket(
        ticket_number=await generate_ticket_number(db, target_project.code),
        ticket_token=generate_ticket_token(),
        project_id=target_project.id,
        status_id=open_status.id,
        severity="medium",  # Manual triage adjusts severity explicitly
        source="email",
        raised_by_perspective="client",
        subject=subject,
        original_description=body,
        raised_by_name=sender_name,
        # Internal projects have no clients
        is_client_visible=target_project.space_type == "external",
        custom_fields={"reporter_email": sender},
    )
    db.add(ticket)
    await db.flush()

    db.add(
        EmailDeliveryLog(
            project_id=target_project.id,
            ticket_id=ticket.id,
            direction="inbound",
            event_type="email_ticket_created",
            message_id=message_id,
            to_emails=[mail.to_email],
            cc_emails=[],
            subject=subject,
            body_text=body,
            status="ingested",
        )
    )
    await record_audit(
        db,
        actor=None,
        actor_name_override=sender_name,
        actor_role_override="Inbound Email",
        action="ticket.created_from_email",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=target_project.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Logged email ticket #{ticket.ticket_number} into {target_project.name} for review",
    )
    await email_dispatcher.notify_ticket_event(
        db,
        ticket=ticket,
        event_type="new_feedback",
        headline="New Email Ticket Logged",
        intro=f"Inbound email from {mail.from_email} logged as #{ticket.ticket_number} in {target_project.name}.",
        extra_to=[sender],
    )
    await db.commit()
    return {
        "status": "success",
        "action": "ticket_created",
        "ticket_number": ticket.ticket_number,
        "redactions_applied": scrubbed.redaction_count,
    }
