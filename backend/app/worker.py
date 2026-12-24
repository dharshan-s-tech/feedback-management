from __future__ import annotations
import datetime
import asyncio
import logging
import os
from pathlib import Path

from arq.connections import RedisSettings
from arq.cron import cron
from sqlalchemy import or_, select

from app.core.config import settings
from app.core.logging import configure_logging
from app.db.session import AsyncSessionLocal
from app.models import Attachment, Ticket, WorkflowStatus
from app.modules.evidence_vault.router import vault_path
from app.modules.evidence_vault.scanner import ClamAVScanner, ScanVerdict
from app.services import sla_service
from app.services.audit_service import record_audit
from app.services.email_service import email_dispatcher
from app.services.mailbox_poller import SYNC_JOB_SECONDS, sync_due_mailboxes

configure_logging()
logger = logging.getLogger("opsdesk.worker")


async def auto_close_released_tickets(ctx) -> int:
    """
    Evaluates WorkflowStatus.auto_close_hours (e.g., Released -> Closed @ 72h)
    and automatically transitions eligible tickets in the background.
    """
    transitioned = 0
    now = datetime.datetime.now(datetime.timezone.utc)
    async with AsyncSessionLocal() as db:
        auto_statuses = (
            await db.execute(
                select(WorkflowStatus).where(
                    WorkflowStatus.auto_close_hours.is_not(None),
                    WorkflowStatus.auto_target_status_name.is_not(None),
                    WorkflowStatus.status == "active",
                )
            )
        ).scalars().all()

        for src_status in auto_statuses:
            cutoff = now - datetime.timedelta(hours=src_status.auto_close_hours or 72)
            target_status = (
                await db.execute(
                    select(WorkflowStatus)
                    .where(
                        WorkflowStatus.name == src_status.auto_target_status_name,
                        WorkflowStatus.status == "active",
                        or_(WorkflowStatus.project_id == src_status.project_id, WorkflowStatus.project_id.is_(None)),
                    )
                    .order_by(WorkflowStatus.project_id.desc().nullslast())
                )
            ).scalars().first()
            if not target_status:
                continue

            tickets = (
                await db.execute(
                    select(Ticket).where(
                        Ticket.status_id == src_status.id,
                        Ticket.status_changed_at <= cutoff,
                        Ticket.is_deleted.is_(False),
                    )
                )
            ).scalars().all()

            for t in tickets:
                t.status_id = target_status.id
                t.status_changed_at = now
                sla_service.record_status_change(t, src_status.is_closed, target_status.is_closed)
                transitioned += 1
                await record_audit(
                    db,
                    actor=None,
                    actor_name_override="ARQ Automation",
                    actor_role_override="Background Worker",
                    action="ticket.auto_closed",
                    entity_type="ticket",
                    entity_id=str(t.id),
                    project_id=t.project_id,
                    ticket_id=t.id,
                    ticket_serial_no=t.serial_no,
                    what_changed=f"Auto-updated #{t.ticket_number}: {src_status.name} -> {target_status.name} after {src_status.auto_close_hours}h",
                )
                await email_dispatcher.notify_ticket_event(
                    db,
                    ticket=t,
                    event_type="status_change",
                    headline=f"Ticket Auto-Closed ({target_status.name})",
                    intro=f"#{t.ticket_number} automatically moved from '{src_status.name}' to '{target_status.name}' after {src_status.auto_close_hours} hours.",
                )

        if transitioned > 0:
            await db.commit()
    logger.info("auto_close_released_tickets completed: %s transitioned", transitioned)
    return transitioned


async def deliver_queued_emails(ctx) -> int:
    """Drains the email outbox."""
    async with AsyncSessionLocal() as db:
        return await email_dispatcher.deliver_queued(db)


async def poll_mailboxes(ctx) -> int:
    """Imports new mail from every connected mailbox that is due or was asked to sync."""
    return await sync_due_mailboxes()


async def rescan_quarantined_evidence(ctx) -> int:
    """Scans files that were quarantined because ClamAV was unreachable at upload time."""
    released = 0
    async with AsyncSessionLocal() as db:
        pending = (
            await db.execute(
                select(Attachment, Ticket.project_id)
                .join(Ticket, Ticket.id == Attachment.ticket_id)
                .where(Attachment.scan_verdict == ScanVerdict.UNAVAILABLE.value)
                .order_by(Attachment.created_at.asc())
                .limit(20)
            )
        ).all()
        for att, project_id in pending:
            path = vault_path(att.storage_key)
            try:
                data = await asyncio.to_thread(Path(path).read_bytes)
            except FileNotFoundError:
                continue
            result = await ClamAVScanner().scan_bytes(data, att.file_name)
            if result.verdict == ScanVerdict.UNAVAILABLE:
                break  # still down, try again on the next run
            att.scan_verdict = result.verdict.value
            released += result.verdict == ScanVerdict.CLEAN
            if result.verdict != ScanVerdict.CLEAN:
                await asyncio.to_thread(os.unlink, path)
            await record_audit(
                db,
                actor=None,
                actor_name_override="ARQ Automation",
                actor_role_override="Background Worker",
                action="evidence.rescanned",
                entity_type="attachment",
                entity_id=str(att.id),
                project_id=project_id,
                ticket_id=att.ticket_id,
                what_changed=f"Rescanned evidence '{att.file_name}' (verdict={att.scan_verdict})",
            )
            await db.commit()
    return released


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    health_check_interval = 30
    cron_jobs = [
        cron(auto_close_released_tickets, minute=set(range(0, 60, settings.AUTO_CLOSE_INTERVAL_MINUTES))),
        cron(deliver_queued_emails, second=set(range(0, 60, settings.EMAIL_DELIVERY_INTERVAL_SECONDS)), timeout=900),
        cron(rescan_quarantined_evidence, minute=set(range(0, 60, 5)), timeout=900),
    ]
    if settings.MAILBOX_POLLING_ENABLED:
        cron_jobs.append(cron(poll_mailboxes, second=set(range(0, 60, 5)), timeout=SYNC_JOB_SECONDS))
