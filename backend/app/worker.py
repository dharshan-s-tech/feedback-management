from __future__ import annotations
import datetime
import asyncio
import logging
import os
from pathlib import Path
from typing import List

from arq.connections import RedisSettings
from arq.cron import cron
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import staff_with_access
from app.core.logging import configure_logging
from app.db.session import AsyncSessionLocal
from app.models import Attachment, Project, ProjectTeam, Team, Ticket, User, WorkflowStatus
from app.modules.evidence_vault.storage import vault_path
from app.modules.evidence_vault.scanner import ClamAVScanner, ScanVerdict
from app.services import sla_service
from app.services.audit_service import lock_audit, record_audit
from app.core.options import SCAN_VERDICTS
from app.services.email_service import email_dispatcher
from app.services.mailbox_poller import SYNC_JOB_SECONDS, sync_due_mailboxes
from app.services.ticket_service import find_next_status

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
            target_status = await find_next_status(db, src_status)
            if not target_status:
                continue

            due = (
                Ticket.status_id == src_status.id,
                Ticket.status_changed_at <= cutoff,
                Ticket.is_deleted.is_(False),
            )
            ticket_ids = (await db.execute(select(Ticket.id).where(*due))).scalars().all()
            await db.commit()

            # One transaction per ticket: other people keep working, and a ticket changed meanwhile is left alone
            for ticket_id in ticket_ids:
                await lock_audit(db)
                t = (
                    await db.execute(select(Ticket).where(Ticket.id == ticket_id, *due).with_for_update())
                ).scalar_one_or_none()
                if not t:
                    await db.rollback()
                    continue
                if target_status.client_label != src_status.client_label:
                    t.client_updated_at = now
                t.status_id = target_status.id
                t.status_changed_at = now
                sla_service.record_status_change(t, src_status.is_closed, target_status.is_closed)
                transitioned += 1
                await record_audit(
                    db,
                    actor=None,
                    actor_name_override="Automatic update",
                    actor_role_override="System",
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
                await db.commit()
    logger.info("auto_close_released_tickets completed: %s transitioned", transitioned)
    return transitioned


async def alert_late_tickets(ctx) -> int:
    """Tells the owner and the team lead once when an open ticket passes its time limit."""
    alerted = 0
    due = (
        sla_service.is_breached(),
        Ticket.sla_alerted_at.is_(None),
        Ticket.is_deleted.is_(False),
        Project.status != "archived",
    )
    async with AsyncSessionLocal() as db:
        late = select(Ticket, Project).join(WorkflowStatus, WorkflowStatus.id == Ticket.status_id).join(Project, Project.id == Ticket.project_id)
        ticket_ids = (await db.execute(late.with_only_columns(Ticket.id).where(*due).order_by(Ticket.sla_due_at).limit(100))).scalars().all()
        await db.commit()
        for ticket_id in ticket_ids:
            await lock_audit(db)
            row = (await db.execute(late.where(Ticket.id == ticket_id, *due).with_for_update(of=Ticket))).first()
            if not row:
                await db.rollback()
                continue
            ticket, project = row
            ticket.sla_alerted_at = datetime.datetime.now(datetime.timezone.utc)
            await record_audit(
                db,
                actor=None,
                actor_name_override="Automatic update",
                actor_role_override="System",
                action="ticket.overdue",
                entity_type="ticket",
                entity_id=str(ticket.id),
                project_id=ticket.project_id,
                ticket_id=ticket.id,
                ticket_serial_no=ticket.serial_no,
                what_changed=f"#{ticket.ticket_number} is past its time limit",
            )
            await email_dispatcher.notify_ticket_event(
                db,
                ticket=ticket,
                event_type="sla_late",
                headline="Ticket Past Its Time Limit",
                intro=f"#{ticket.ticket_number} is still open although its time limit has passed.",
                extra_to=await _lead_emails(db, ticket, project),
            )
            await db.commit()
            alerted += 1
    return alerted


async def _lead_emails(db: AsyncSession, ticket: Ticket, project: Project) -> List[str]:
    """The lead of the ticket's team, otherwise the leads of all teams of the project."""
    leads = select(User.email).join(Team, Team.lead_user_id == User.id).where(Team.is_active.is_(True), staff_with_access(project))
    of_team = (await db.execute(leads.where(Team.id == ticket.assigned_team_id))).scalars().all() if ticket.assigned_team_id else []
    if of_team:
        return list(of_team)
    teams = select(ProjectTeam.team_id).where(ProjectTeam.project_id == project.id)
    return list((await db.execute(leads.where(Team.id.in_(teams)).distinct())).scalars().all())


async def deliver_queued_emails(ctx) -> int:
    """Drains the email outbox."""
    async with AsyncSessionLocal() as db:
        return await email_dispatcher.deliver_queued(db)


async def poll_mailboxes(ctx) -> int:
    """Imports new mail from every connected mailbox that is due or was asked to sync."""
    return await sync_due_mailboxes()


async def rescan_quarantined_evidence(ctx) -> int:
    """Scans files that could not be scanned at upload time because ClamAV was unreachable."""
    released = 0
    async with AsyncSessionLocal() as db:
        pending = (
            await db.execute(
                select(Attachment, Ticket.project_id)
                .join(Ticket, Ticket.id == Attachment.ticket_id)
                .where(Attachment.scan_verdict.in_([ScanVerdict.UNAVAILABLE.value, ScanVerdict.NOT_SCANNED.value]))
                .order_by(func.random())  # so files that always fail cannot block the others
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
            if result.scanner_down:
                break  # try again on the next run
            if result.verdict in (ScanVerdict.UNAVAILABLE, ScanVerdict.NOT_SCANNED):
                continue
            att.scan_verdict = result.verdict.value
            released += result.verdict == ScanVerdict.CLEAN
            if result.verdict != ScanVerdict.CLEAN:
                await asyncio.to_thread(os.unlink, path)
            await record_audit(
                db,
                actor=None,
                actor_name_override="Automatic update",
                actor_role_override="System",
                action="evidence.rescanned",
                entity_type="attachment",
                entity_id=str(att.id),
                project_id=project_id,
                ticket_id=att.ticket_id,
                what_changed=f"Rescanned evidence '{att.file_name}' ({SCAN_VERDICTS.get(att.scan_verdict, att.scan_verdict)})",
            )
            await db.commit()
    return released


class WorkerSettings:
    redis_settings = RedisSettings.from_dsn(settings.REDIS_URL)
    health_check_interval = 30
    cron_jobs = [
        cron(auto_close_released_tickets, minute=set(range(0, 60, settings.AUTO_CLOSE_INTERVAL_MINUTES))),
        cron(alert_late_tickets, second=30),  # every minute
        cron(deliver_queued_emails, second=set(range(0, 60, settings.EMAIL_DELIVERY_INTERVAL_SECONDS)), timeout=900),
        cron(rescan_quarantined_evidence, minute=set(range(0, 60, 5)), timeout=900),
    ]
    if settings.MAILBOX_POLLING_ENABLED:
        cron_jobs.append(cron(poll_mailboxes, second=set(range(0, 60, 5)), timeout=SYNC_JOB_SECONDS))
