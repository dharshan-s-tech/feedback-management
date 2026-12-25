from __future__ import annotations
import datetime
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import String, cast, delete, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    check_project_permission,
    get_accessible_projects_query,
    get_current_user,
    require_permission,
    require_staff,
    scope_to_projects,
    user_rate_limit,
)
from app.core.config import settings
from app.core.options import MAILBOX_SYNC_STATUSES
from app.core.sanitizer import Trimmed
from app.db.session import get_db
from app.models import EmailDeliveryLog, EmailRoutingRule, Project, ProjectModule, SourceMailbox, User
from app.modules.email_ingestion.service import DISCARDED, WAITING, IngestionRejected, accept_held_email
from app.services.audit_service import record_audit
from app.services.email_service import SENSITIVE_EVENTS, email_dispatcher
from app.services.mailbox_providers import CATALOGUE, available_providers, build_connection

PREVIEW_LENGTH = 600

router = APIRouter(tags=["Email Management & Delivery Log"])


class EmailRouteUpsert(BaseModel):
    module_id: Optional[uuid.UUID] = None
    leader_user_id: Optional[uuid.UUID] = None
    leader_name: Trimmed = Field(..., min_length=1, max_length=120)
    to_emails: List[EmailStr] = Field(default_factory=list, max_length=50)
    cc_emails: List[EmailStr] = Field(default_factory=list, max_length=50)
    notify_on_new_feedback: bool = True
    notify_on_status_change: bool = True
    notify_on_assignment: bool = True
    is_active: bool = True


class MailboxSetupPayload(BaseModel):
    project_id: Optional[uuid.UUID] = None
    provider: str = Field("webhook", max_length=32)
    mailbox_address: EmailStr
    polling_interval_seconds: Optional[int] = Field(None, ge=15, le=3600)
    is_active: bool = True
    # Provider-specific, see GET /notifications/mailbox-providers. Leaving it out keeps the stored connection.
    connection: Optional[Dict[str, str]] = Field(None, max_length=20)


class TestEmailPayload(BaseModel):
    to_email: EmailStr
    subject: Optional[str] = Field(None, max_length=200)
    body: Optional[str] = Field(None, max_length=5000)


@router.get("/projects/{project_id}/email-routes")
async def list_project_email_routes(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    await check_project_permission(db, user, proj, "email_route:manage")

    rows = (
        await db.execute(
            select(EmailRoutingRule, ProjectModule)
            .outerjoin(ProjectModule, EmailRoutingRule.module_id == ProjectModule.id)
            .where(EmailRoutingRule.project_id == proj.id)
            .order_by(ProjectModule.name.asc())
        )
    ).all()

    return {
        "data": [
            {
                "id": str(r.id),
                "project_id": str(r.project_id),
                "module_id": str(r.module_id) if r.module_id else None,
                "module_name": m.name if m else "Project Default",
                "leader_user_id": str(r.leader_user_id) if r.leader_user_id else None,
                "leader_name": r.leader_name,
                "to_emails": r.to_emails,
                "cc_emails": r.cc_emails,
                "notify_on_new_feedback": r.notify_on_new_feedback,
                "notify_on_status_change": r.notify_on_status_change,
                "notify_on_assignment": r.notify_on_assignment,
                "is_active": r.is_active,
            }
            for r, m in rows
        ]
    }


@router.put("/projects/{project_id}/email-routes")
async def upsert_project_email_route(
    project_id: uuid.UUID,
    payload: EmailRouteUpsert,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    await check_project_permission(db, user, proj, "email_route:manage")

    if payload.module_id:
        owned = await db.execute(
            select(ProjectModule.id).where(ProjectModule.id == payload.module_id, ProjectModule.project_id == proj.id)
        )
        if owned.scalar_one_or_none() is None:
            raise HTTPException(status_code=400, detail="Module does not belong to selected project")

    stmt = select(EmailRoutingRule).where(EmailRoutingRule.project_id == proj.id)
    if payload.module_id:
        stmt = stmt.where(EmailRoutingRule.module_id == payload.module_id)
    else:
        stmt = stmt.where(EmailRoutingRule.module_id.is_(None))
    existing = (await db.execute(stmt)).scalar_one_or_none()

    clean_to = [e.strip() for e in payload.to_emails if e.strip()]
    clean_cc = [e.strip() for e in payload.cc_emails if e.strip()]

    if existing:
        existing.leader_user_id = payload.leader_user_id
        existing.leader_name = payload.leader_name.strip()
        existing.to_emails = clean_to
        existing.cc_emails = clean_cc
        existing.notify_on_new_feedback = payload.notify_on_new_feedback
        existing.notify_on_status_change = payload.notify_on_status_change
        existing.notify_on_assignment = payload.notify_on_assignment
        existing.is_active = payload.is_active
        rule_id = existing.id
    else:
        rule = EmailRoutingRule(
            project_id=proj.id,
            module_id=payload.module_id,
            leader_user_id=payload.leader_user_id,
            leader_name=payload.leader_name.strip(),
            to_emails=clean_to,
            cc_emails=clean_cc,
            notify_on_new_feedback=payload.notify_on_new_feedback,
            notify_on_status_change=payload.notify_on_status_change,
            notify_on_assignment=payload.notify_on_assignment,
            is_active=payload.is_active,
        )
        db.add(rule)
        await db.flush()
        rule_id = rule.id

    await record_audit(
        db,
        actor=user,
        action="email_route.saved",
        entity_type="email_routing_rule",
        entity_id=str(rule_id),
        project_id=proj.id,
        what_changed=f"Saved email route for leader '{payload.leader_name}' ({len(clean_to)} To, {len(clean_cc)} CC)",
    )
    await db.commit()
    return {"status": "success", "id": str(rule_id)}


@router.delete("/projects/{project_id}/email-routes/{route_id}")
async def delete_project_email_route(
    project_id: uuid.UUID,
    route_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    await check_project_permission(db, user, proj, "email_route:manage")
    rule = (
        await db.execute(
            select(EmailRoutingRule).where(EmailRoutingRule.id == route_id, EmailRoutingRule.project_id == proj.id)
        )
    ).scalar_one_or_none()
    if not rule:
        raise HTTPException(status_code=404, detail="Email rule not found")
    await record_audit(
        db,
        actor=user,
        action="email_route.deleted",
        entity_type="email_routing_rule",
        entity_id=str(rule.id),
        project_id=proj.id,
        what_changed=f"Deleted the email rule of '{rule.leader_name}'",
    )
    await db.execute(delete(EmailRoutingRule).where(EmailRoutingRule.id == rule.id))
    await db.commit()
    return {"status": "success"}


@router.get("/notifications/provider")
async def get_provider_status(_: User = Depends(require_staff)):
    return {"status": "success", "provider": email_dispatcher.get_provider_details()}


@router.get("/notifications/mailbox-providers")
async def list_mailbox_providers(_: User = Depends(require_permission("email_route:manage"))):
    return {
        "polling_enabled": settings.MAILBOX_POLLING_ENABLED,
        "default_interval_seconds": settings.MAILBOX_POLL_INTERVAL_SECONDS,
        "data": [p.as_dict() for p in available_providers()],
    }


def _serialize_mailbox(m: SourceMailbox) -> Dict[str, Any]:
    def iso(moment: Optional[datetime.datetime]) -> Optional[str]:
        return moment.isoformat() if moment else None

    provider = CATALOGUE.get(m.provider)
    return {
        "id": str(m.id),
        "project_id": str(m.project_id) if m.project_id else None,
        "provider": m.provider,
        "provider_label": provider.label if provider else m.provider,
        "is_polled": bool(provider and provider.polled),
        "mailbox_address": m.mailbox_address,
        "polling_interval_seconds": m.polling_interval_seconds,
        "is_active": m.is_active,
        "connection": m.connection,
        "has_credentials": m.credentials_enc is not None,  # the credentials themselves are never returned
        "last_sync_at": iso(m.last_sync_at),
        "last_success_at": iso(m.last_success_at),
        "last_sync_status": m.last_sync_status,
        "sync_status_label": MAILBOX_SYNC_STATUSES.get(m.last_sync_status, m.last_sync_status),
        "last_sync_count": m.last_sync_count,
        "last_error": m.last_error,
        "sync_pending": bool(m.sync_requested_at or m.sync_started_at),
    }


async def _assert_mailbox_access(db: AsyncSession, user: User, mailbox: SourceMailbox) -> None:
    """A mailbox of a project is only for people who may manage the email of that project."""
    if mailbox.project_id:
        project = await db.get(Project, mailbox.project_id)
        await check_project_permission(db, user, project, "email_route:manage")


@router.get("/notifications/mailboxes")
async def list_source_mailboxes(
    user: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    projects = (await get_accessible_projects_query(db, user)).with_only_columns(Project.id)
    stmt = select(SourceMailbox).where(or_(SourceMailbox.project_id.is_(None), SourceMailbox.project_id.in_(projects)))
    rows = (await db.execute(stmt.order_by(SourceMailbox.mailbox_address.asc()))).scalars().all()
    return {"data": [_serialize_mailbox(m) for m in rows]}


@router.post("/notifications/mailboxes")
async def upsert_source_mailbox(
    payload: MailboxSetupPayload,
    actor: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    provider = next((p for p in available_providers() if p.key == payload.provider), None)
    if not provider:
        raise HTTPException(status_code=400, detail="This mailbox provider is not available")
    if payload.project_id:
        project = await db.get(Project, payload.project_id)
        if not project:
            raise HTTPException(status_code=404, detail="Project not found")
        await check_project_permission(db, actor, project, "email_route:manage")

    addr = payload.mailbox_address.strip().lower()
    mailbox = (
        await db.execute(select(SourceMailbox).where(SourceMailbox.mailbox_address == addr).with_for_update())
    ).scalar_one_or_none()
    if mailbox:
        await _assert_mailbox_access(db, actor, mailbox)
    else:
        mailbox = SourceMailbox(
            mailbox_address=addr,
            provider=provider.key,
            polling_interval_seconds=settings.MAILBOX_POLL_INTERVAL_SECONDS,
            connection={},
        )
        db.add(mailbox)

    same_provider = mailbox.provider == provider.key
    if payload.connection is not None or not same_provider:
        try:
            connection, credentials = build_connection(
                provider,
                payload.connection or {},
                mailbox.connection if same_provider else None,
                mailbox.credentials_enc if same_provider else None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if connection != mailbox.connection or credentials != mailbox.credentials_enc:
            if connection != mailbox.connection or not same_provider:
                # Another server or folder: positions from the old one mean nothing there
                mailbox.uid_validity = None
                mailbox.last_uid = None
            mailbox.connection = connection
            mailbox.credentials_enc = credentials
            mailbox.sync_started_at = None  # a run that still uses the old connection stops
            mailbox.last_sync_status = "not_synced"
            mailbox.last_sync_at = None
            mailbox.last_error = None
            mailbox.failure_count = 0

    mailbox.project_id = payload.project_id
    mailbox.provider = provider.key
    mailbox.is_active = payload.is_active
    if payload.polling_interval_seconds is not None:
        mailbox.polling_interval_seconds = payload.polling_interval_seconds
    await record_audit(
        db,
        actor=actor,
        action="mailbox.configured",
        entity_type="source_mailbox",
        entity_id=addr,
        project_id=payload.project_id,
        what_changed=f"Configured source mailbox {addr} ({provider.label})",
    )
    await db.commit()
    return {"status": "success", "mailbox": _serialize_mailbox(mailbox)}


@router.delete("/notifications/mailboxes/{mailbox_id}")
async def delete_source_mailbox(
    mailbox_id: uuid.UUID,
    actor: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Disconnects a mailbox and forgets its password. Tickets created from its emails stay."""
    mailbox = await db.get(SourceMailbox, mailbox_id)
    if not mailbox:
        raise HTTPException(status_code=404, detail="Mailbox not found")
    await _assert_mailbox_access(db, actor, mailbox)
    await record_audit(
        db,
        actor=actor,
        action="mailbox.deleted",
        entity_type="source_mailbox",
        entity_id=mailbox.mailbox_address,
        project_id=mailbox.project_id,
        what_changed=f"Deleted source mailbox {mailbox.mailbox_address}",
    )
    await db.execute(delete(SourceMailbox).where(SourceMailbox.id == mailbox.id))
    await db.commit()
    return {"status": "success"}


@router.post(
    "/notifications/mailboxes/{mailbox_id}/sync",
    status_code=202,
    dependencies=[Depends(user_rate_limit("mailbox_sync", lambda: settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
async def sync_mailbox_now(
    mailbox_id: uuid.UUID,
    user: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Asks the background worker to look at this mailbox within a few seconds."""
    mailbox = await db.get(SourceMailbox, mailbox_id)
    if not mailbox:
        raise HTTPException(status_code=404, detail="Mailbox not found")
    await _assert_mailbox_access(db, user, mailbox)
    if not settings.MAILBOX_POLLING_ENABLED:
        raise HTTPException(status_code=409, detail="Checking email inboxes is switched off on this server")
    if not mailbox.is_active or not mailbox.credentials_enc:
        raise HTTPException(status_code=409, detail="This mailbox is not active or not connected")
    mailbox.sync_requested_at = datetime.datetime.now(datetime.timezone.utc)
    await db.commit()
    return {"status": "accepted"}


@router.post(
    "/notifications/test-email",
    dependencies=[Depends(user_rate_limit("test_email", lambda: settings.RATE_LIMIT_AUTH_PER_MINUTE))],
)
async def send_test_email(
    payload: TestEmailPayload,
    actor: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    log = await email_dispatcher.dispatch_and_log(
        db,
        project_id=None,
        ticket_id=None,
        event_type="test_verification",
        to_emails=[payload.to_email],
        cc_emails=[],
        subject=payload.subject or "[Opsdesk] Outbound Email Test",
        body_text=payload.body or "Outbound email delivery verification from Opsdesk.",
        skip_dedup=True,
    )
    if log.status == "queued":
        # An operator is waiting for the verdict, so deliver now instead of leaving it to the worker
        await email_dispatcher.deliver(db, log)
    await db.commit()
    return {"status": "success", "error": log.error_message, "delivery_status": log.status, "log_id": str(log.id)}


def _is_resendable(log: EmailDeliveryLog) -> bool:
    return (
        log.direction == "outbound"
        and log.status != "queued"
        and log.event_type.removeprefix("retry:") not in SENSITIVE_EVENTS
    )


@router.get("/notifications/email-logs")
async def list_email_logs(
    project_id: Optional[uuid.UUID] = Query(None),
    status_filter: Optional[str] = Query(None),
    search: Optional[str] = Query(None, max_length=200),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(require_permission("email_log:view")),
    db: AsyncSession = Depends(get_db),
):
    stmt = await scope_to_projects(db, user, select(EmailDeliveryLog), EmailDeliveryLog.project_id)
    waiting = (
        await db.execute(select(func.count()).select_from(stmt.where(EmailDeliveryLog.status == WAITING).subquery()))
    ).scalar_one()
    if project_id:
        stmt = stmt.where(EmailDeliveryLog.project_id == project_id)
    if status_filter:
        stmt = stmt.where(EmailDeliveryLog.status == status_filter)
    if search and search.strip():
        q = search.strip()
        stmt = stmt.where(
            or_(
                EmailDeliveryLog.subject.icontains(q, autoescape=True),
                EmailDeliveryLog.event_type.icontains(q, autoescape=True),
                cast(EmailDeliveryLog.to_emails, String).icontains(q, autoescape=True),
                EmailDeliveryLog.sender_email.icontains(q, autoescape=True),
            )
        )
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    stmt = stmt.order_by(desc(EmailDeliveryLog.created_at), EmailDeliveryLog.id).offset((page - 1) * limit).limit(limit)
    rows = (await db.execute(stmt)).scalars().all()
    return {
        "total": total,
        "statuses": [WAITING, "queued", "sent", "simulated", "failed", "ingested", DISCARDED],
        "waiting": waiting,
        "data": [
            {
                "id": str(r.id),
                "project_id": str(r.project_id) if r.project_id else None,
                "ticket_id": str(r.ticket_id) if r.ticket_id else None,
                "direction": r.direction,
                "event_type": r.event_type,
                "sender_email": r.sender_email,
                "to_emails": r.to_emails,
                "cc_emails": r.cc_emails,
                "subject": r.subject,
                # Enough to decide about an email that waits for review
                "preview": r.body_text[:PREVIEW_LENGTH] if r.status == WAITING else None,
                "status": r.status,
                "error_message": r.error_message,
                "attempts": r.attempts,
                "can_retry": _is_resendable(r),
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ]
    }


@router.post("/notifications/email-logs/{log_id}/retry")
async def retry_email_log(
    log_id: uuid.UUID,
    actor: User = Depends(require_permission("email_log:view")),
    _: User = Depends(require_permission("email_route:manage")),  # resending is a write, viewing is not enough
    db: AsyncSession = Depends(get_db),
):
    stmt = await scope_to_projects(db, actor, select(EmailDeliveryLog), EmailDeliveryLog.project_id)
    orig = (await db.execute(stmt.where(EmailDeliveryLog.id == log_id))).scalar_one_or_none()
    if not orig:
        raise HTTPException(status_code=404, detail="Email log not found")
    if orig.direction != "outbound":
        raise HTTPException(status_code=400, detail="Only outbound emails can be retried")
    if orig.event_type.removeprefix("retry:") in SENSITIVE_EVENTS:
        raise HTTPException(status_code=400, detail="This email contained a one-time link and cannot be resent")
    if orig.status == "queued":
        raise HTTPException(status_code=409, detail="This email is still waiting for delivery")

    retried = await email_dispatcher.dispatch_and_log(
        db,
        project_id=orig.project_id,
        ticket_id=orig.ticket_id,
        event_type=f"retry:{orig.event_type.removeprefix('retry:')}",
        to_emails=orig.to_emails,
        cc_emails=orig.cc_emails,
        subject=orig.subject,
        body_text=orig.body_text,
        html_content=orig.body_html,
        skip_dedup=True,
    )
    await record_audit(
        db,
        actor=actor,
        action="email.retried",
        entity_type="email_delivery_log",
        entity_id=str(orig.id),
        project_id=orig.project_id,
        what_changed=f"Retried email '{orig.subject}' -> {retried.status}",
    )
    await db.commit()
    return {"status": "success", "delivery_status": retried.status, "new_log_id": str(retried.id)}


async def _waiting_email(db: AsyncSession, actor: User, log_id: uuid.UUID) -> EmailDeliveryLog:
    """Locks the email, so that two people cannot decide about it at the same time."""
    stmt = await scope_to_projects(db, actor, select(EmailDeliveryLog), EmailDeliveryLog.project_id)
    log = (
        await db.execute(stmt.where(EmailDeliveryLog.id == log_id).with_for_update(of=EmailDeliveryLog))
    ).scalar_one_or_none()
    if not log:
        raise HTTPException(status_code=404, detail="Email not found")
    if log.project_id:
        project = await db.get(Project, log.project_id)
        await check_project_permission(db, actor, project, "email_route:manage")
    if log.status != WAITING:
        raise HTTPException(status_code=409, detail="Somebody already decided about this email")
    return log


@router.post("/notifications/email-logs/{log_id}/accept")
async def accept_waiting_email(
    log_id: uuid.UUID,
    actor: User = Depends(require_permission("email_log:view")),
    _: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Turns an email that waited for review into a ticket or a reply. Its sender is known from then on."""
    log = await _waiting_email(db, actor, log_id)
    await record_audit(
        db,
        actor=actor,
        action="email.accepted",
        entity_type="email_delivery_log",
        entity_id=str(log.id),
        project_id=log.project_id,
        what_changed=f"Accepted the email '{log.subject}' from {log.sender_email}",
    )
    try:
        return await accept_held_email(db, log)
    except IngestionRejected as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


@router.post("/notifications/email-logs/{log_id}/discard")
async def discard_waiting_email(
    log_id: uuid.UUID,
    actor: User = Depends(require_permission("email_log:view")),
    _: User = Depends(require_permission("email_route:manage")),
    db: AsyncSession = Depends(get_db),
):
    log = await _waiting_email(db, actor, log_id)
    log.status = DISCARDED
    await record_audit(
        db,
        actor=actor,
        action="email.discarded",
        entity_type="email_delivery_log",
        entity_id=str(log.id),
        project_id=log.project_id,
        what_changed=f"Discarded the email '{log.subject}' from {log.sender_email}",
    )
    await db.commit()
    return {"status": "success"}
