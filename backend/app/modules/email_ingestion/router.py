from __future__ import annotations
import hashlib
import hmac
import time
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.rate_limit import rate_limit
from app.core.sanitizer import redact_secrets, single_line
from app.db.session import get_db
from app.models import EmailDeliveryLog, Project, ProjectMembership, SourceMailbox, Ticket, TicketComment, User
from app.modules.email_ingestion.thread_tracker import parse_ticket_token
from app.services.audit_service import record_audit
from app.services.email_service import email_dispatcher
from app.services.ticket_service import (
    TICKET_NUMBER_RE,
    find_initial_status,
    generate_ticket_number,
    generate_ticket_token,
)

router = APIRouter(prefix="/webhooks/email", tags=["Inbound Email Ingestion (Manual / Deterministic)"])


def generate_webhook_signature(timestamp: str, raw_body: bytes) -> str:
    """HMAC-SHA256 over "<timestamp>.<raw body>", so neither content nor time can be altered."""
    message = timestamp.encode("utf-8") + b"." + raw_body
    return hmac.new(settings.WEBHOOK_SECRET.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _verify_signature(raw_body: bytes, signature: Optional[str], timestamp: Optional[str]) -> None:
    if not signature:
        if settings.webhook_signature_required:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing webhook HMAC signature")
        return
    try:
        age = abs(time.time() - int(timestamp or ""))
    except ValueError:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing or invalid webhook timestamp")
    if age > settings.WEBHOOK_TOLERANCE_SECONDS:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Webhook timestamp outside tolerance")
    expected = generate_webhook_signature(timestamp or "", raw_body)
    if not hmac.compare_digest(signature.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid webhook HMAC signature")


class InboundEmailWebhook(BaseModel):
    message_id: str = Field(..., min_length=1, max_length=240)
    from_email: str = Field(..., min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    from_name: Optional[str] = Field(None, max_length=500)
    to_email: str = Field(..., max_length=320)
    subject: str = Field("", max_length=2000)
    body_text: str = Field("", max_length=500_000)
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


@router.post(
    "/inbound",
    dependencies=[Depends(rate_limit("webhook_inbound", lambda: settings.RATE_LIMIT_WEBHOOK_PER_MINUTE))],
)
async def receive_inbound_email(
    request: Request,
    payload: InboundEmailWebhook,
    x_webhook_signature: Optional[str] = Header(None),
    x_webhook_timestamp: Optional[str] = Header(None),
    db: AsyncSession = Depends(get_db),
):
    """
    100% deterministic inbound email ingestion (Zero AI):
    1. HMAC-SHA256 verification (mandatory when REQUIRE_WEBHOOK_SIGNATURE=true / in production)
    2. Anti-loop suppression
    3. Message-ID deduplication persisted in EmailDeliveryLog
    4. Credential redaction (pure regex)
    5. Reply threading via subaddress token (+tk-...) or ticket number in subject
    6. Otherwise creates a manual-triage ticket in the mapped project with default Open status
    """
    _verify_signature(await request.body(), x_webhook_signature, x_webhook_timestamp)

    if email_dispatcher.is_system_email(payload.from_email, payload.headers):
        return {"status": "ignored", "reason": "loop_detected"}

    message_id = payload.message_id.strip()
    sender = payload.from_email.strip().lower()
    sender_name = single_line(payload.from_name or "", 120) or sender[:120]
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

    scrubbed = redact_secrets(payload.body_text)
    # Subjects leak credentials just as easily as bodies
    subject = single_line(redact_secrets(payload.subject).sanitized_text, 240) or "(no subject)"
    body = scrubbed.sanitized_text.replace("\x00", "").strip() or "(empty message)"

    # Check reply threading
    token = parse_ticket_token(payload.to_email)
    matched_ticket: Optional[Ticket] = None
    if token:
        matched_ticket = (await db.execute(select(Ticket).where(Ticket.ticket_token == token, Ticket.is_deleted.is_(False)))).scalar_one_or_none()
    if not matched_ticket and payload.subject:
        m = TICKET_NUMBER_RE.search(payload.subject.upper())
        if m:
            candidate = (
                await db.execute(select(Ticket).where(Ticket.ticket_number == m.group(1), Ticket.is_deleted.is_(False)))
            ).scalar_one_or_none()
            if candidate and await _may_reply_by_subject(db, candidate, sender):
                matched_ticket = candidate

    if matched_ticket:
        comment = TicketComment(
            ticket_id=matched_ticket.id,
            author_name=sender_name,
            author_role_label="Email Reply",
            visibility="client_public",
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
                to_emails=[payload.to_email],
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

    # Resolve target project: explicit project_code, source mailbox, then the configured default.
    # Unmatched mail is refused rather than filed under an arbitrary client's project.
    target_project: Optional[Project] = None
    if payload.project_code:
        target_project = (
            await db.execute(select(Project).where(Project.code == payload.project_code.strip().upper()))
        ).scalar_one_or_none()
    if not target_project:
        mb = (
            await db.execute(
                select(SourceMailbox).where(
                    SourceMailbox.mailbox_address == payload.to_email.strip().lower(),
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
        raise HTTPException(status_code=422, detail="No target project configured for inbound email")

    open_status = await find_initial_status(db, target_project.id)
    if not open_status:
        raise HTTPException(status_code=500, detail="No active workflow statuses configured")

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
            to_emails=[payload.to_email],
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
        what_changed=f"Logged email ticket #{ticket.ticket_number} into {target_project.name} for manual triage",
    )
    await email_dispatcher.notify_ticket_event(
        db,
        ticket=ticket,
        event_type="new_feedback",
        headline="New Email Ticket Logged",
        intro=f"Inbound email from {payload.from_email} logged as #{ticket.ticket_number} in {target_project.name}.",
        extra_to=[sender],
    )
    await db.commit()
    return {
        "status": "success",
        "action": "ticket_created",
        "ticket_number": ticket.ticket_number,
        "redactions_applied": scrubbed.redaction_count,
    }
