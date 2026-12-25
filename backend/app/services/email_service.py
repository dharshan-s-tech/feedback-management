from __future__ import annotations
import asyncio
import datetime
import hashlib
import html
import logging
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from typing import Any, Dict, List, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.options import SEVERITIES
from app.core.sanitizer import single_line
from app.core.security import get_redis
from app.models import EmailDeliveryLog, EmailRoutingRule, Project, ProjectMembership, Role, Ticket, User

logger = logging.getLogger("opsdesk.email")

MAX_RETRY_PAUSE_SECONDS = 3600

PROVIDER_HOSTS = {
    "gmail": "smtp.gmail.com",
    "office365": "smtp.office365.com",
    "m365": "smtp.office365.com",
    "outlook": "smtp.office365.com",
    "sendgrid": "smtp.sendgrid.net",
}
OFFLINE_PROVIDERS = {"mock", "console"}
# Bodies of these events carry a credential and are erased once delivery is finished
SENSITIVE_EVENTS = {"password_reset", "email_verification"}
REDACTED_BODY = "[content removed after delivery]"


def _utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


class EmailDispatcher:
    """
    Transactional outbox: request handlers only write an EmailDeliveryLog row (status "queued") in
    their own transaction, and the worker performs SMTP delivery with retries. A slow or broken mail
    server can therefore never block or fail an API request.
    """

    def get_provider_details(self) -> Dict[str, Any]:
        provider = settings.EMAIL_PROVIDER.strip().lower()
        offline = provider in OFFLINE_PROVIDERS
        return {
            "provider": provider,
            "mode": "mock_simulation" if offline else "live_smtp",
            "enabled": settings.EMAIL_NOTIFICATIONS_ENABLED,
            "smtp_host": settings.SMTP_HOST or PROVIDER_HOSTS.get(provider, ""),
            "smtp_port": settings.SMTP_PORT,
            "use_tls": settings.SMTP_USE_TLS,
            "from_address": settings.EMAIL_FROM_ADDRESS,
            "from_name": settings.EMAIL_FROM_NAME,
            "has_credentials": bool(settings.SMTP_USERNAME and settings.SMTP_PASSWORD),
            "frontend_base_url": settings.FRONTEND_BASE_URL,
        }

    def is_system_email(self, from_email: str, headers: Optional[Dict[str, Any]] = None) -> bool:
        if not from_email:
            return False
        clean_from = from_email.strip().lower()
        sys_from = (settings.EMAIL_FROM_ADDRESS or "").strip().lower()
        if sys_from and sys_from in clean_from:
            return True
        if clean_from.partition("@")[0] in ("mailer-daemon", "postmaster"):
            return True
        for k, v in (headers or {}).items():
            kl = k.lower()
            if kl == "auto-submitted" and str(v).strip().lower() != "no":
                return True
            if kl == "return-path" and str(v).strip() == "<>":
                return True  # bounce message
            if kl == "precedence" and str(v).strip().lower() in ("bulk", "junk", "auto_reply"):
                return True
            if kl in ("x-opsdesk-application", "x-auto-response-suppress", "x-autoreply", "x-autorespond"):
                return True
        return False

    async def _is_duplicate(self, seed: str) -> bool:
        """Shared across API processes through Redis. Sends rather than drops when Redis is down."""
        key = f"email_dedup:{hashlib.sha256(seed.encode('utf-8')).hexdigest()}"
        try:
            return not await get_redis().set(key, "1", ex=settings.EMAIL_DEDUPLICATION_WINDOW_SECONDS, nx=True)
        except Exception as exc:
            logger.warning("Email deduplication skipped: %s", exc)
            return False

    def _build_message(self, log: EmailDeliveryLog, reply_to: Optional[str]) -> EmailMessage:
        msg = EmailMessage()
        msg["From"] = formataddr((single_line(settings.EMAIL_FROM_NAME, 120), settings.EMAIL_FROM_ADDRESS))
        msg["To"] = ", ".join(log.to_emails)
        if log.cc_emails:
            msg["Cc"] = ", ".join(log.cc_emails)
        if reply_to:
            msg["Reply-To"] = reply_to
        msg["Subject"] = single_line(log.subject, 300)
        msg["Date"] = formatdate()
        msg["Message-ID"] = make_msgid(domain=settings.SUPPORT_DOMAIN)
        msg["X-Opsdesk-Application"] = "Opsdesk Dynamic Platform"
        msg["X-Auto-Response-Suppress"] = "All"
        msg["Auto-Submitted"] = "auto-generated"
        msg.set_content(log.body_text)
        if log.body_html:
            msg.add_alternative(log.body_html, subtype="html")
        return msg

    def _render_html(self, headline: str, badge: str, ticket: Ticket, intro: str, cta_url: str) -> str:
        # Subjects, names and intros come from users and inbound mail: escape every value
        e = html.escape
        reply_address = f"{settings.SUPPORT_EMAIL_LOCAL}+{ticket.ticket_token}@{settings.SUPPORT_DOMAIN}"
        return f"""<!DOCTYPE html>
<html><body style="font-family:Inter,Arial,sans-serif;background:#F8FAFC;color:#0F172A;padding:24px;">
  <div style="max-width:580px;margin:0 auto;background:#FFFFFF;border:1px solid #E2E8F0;border-radius:10px;overflow:hidden;">
    <div style="padding:18px 24px;background:#0F172A;border-bottom:3px solid #2563EB;">
      <strong style="color:#FFFFFF;font-size:16px;">Opsdesk</strong>
      <span style="float:right;background:#2563EB;color:#FFFFFF;font-size:11px;padding:2px 8px;border-radius:999px;">{e(badge)}</span>
    </div>
    <div style="padding:24px;">
      <h2 style="margin:0 0 10px 0;color:#0F172A;font-size:18px;">{e(headline)}</h2>
      <p style="margin:0 0 18px 0;color:#475569;font-size:14px;line-height:1.5;">{e(intro)}</p>
      <div style="background:#F1F5F9;border:1px solid #E2E8F0;border-radius:8px;padding:12px 16px;margin-bottom:20px;font-size:13px;color:#0F172A;">
        <div><strong>Ticket:</strong> #{e(ticket.ticket_number)}</div>
        <div><strong>Subject:</strong> {e(ticket.subject)}</div>
        <div><strong>Severity:</strong> {e(SEVERITIES.get(ticket.severity, ticket.severity))}</div>
      </div>
      <a href="{e(cta_url)}" style="display:inline-block;background:#2563EB;color:#FFFFFF;text-decoration:none;padding:10px 18px;border-radius:6px;font-size:13px;font-weight:600;">Open in Opsdesk</a>
      <p style="margin:18px 0 0 0;font-size:11px;color:#5B6A80;">
        You can answer this email. Your reply is added to the ticket.<br>Reply address: <code>{e(reply_address)}</code>
      </p>
    </div>
  </div>
</body></html>"""

    def _send_smtp(self, msg: EmailMessage) -> dict:
        """One blocking SMTP attempt; always called through asyncio.to_thread. Returns the refused addresses."""
        host = self.get_provider_details()["smtp_host"]
        if not host:
            raise RuntimeError("SMTP_HOST is not configured")
        context = ssl.create_default_context()
        timeout = settings.SMTP_TIMEOUT_SECONDS
        if settings.SMTP_USE_SSL:
            server: smtplib.SMTP = smtplib.SMTP_SSL(host, settings.SMTP_PORT, timeout=timeout, context=context)
        else:
            server = smtplib.SMTP(host, settings.SMTP_PORT, timeout=timeout)
        with server:
            if settings.SMTP_USE_TLS and not settings.SMTP_USE_SSL:
                server.starttls(context=context)
            if settings.SMTP_USERNAME and settings.SMTP_PASSWORD:
                server.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            return server.send_message(msg)

    @staticmethod
    def _finish(log: EmailDeliveryLog, status: str) -> None:
        log.status = status
        log.next_attempt_at = None
        if log.event_type in SENSITIVE_EVENTS:
            log.body_text = REDACTED_BODY
            log.body_html = None

    async def deliver(self, db: AsyncSession, log: EmailDeliveryLog) -> None:
        """Attempts one delivery and records the outcome on the row. The caller commits."""
        reply_to = None
        if log.ticket_id:
            token = (await db.execute(select(Ticket.ticket_token).where(Ticket.id == log.ticket_id))).scalar_one_or_none()
            if token:
                reply_to = f"{settings.SUPPORT_EMAIL_LOCAL}+{token}@{settings.SUPPORT_DOMAIN}"
        log.attempts += 1
        try:
            refused = await asyncio.to_thread(self._send_smtp, self._build_message(log, reply_to))
        except Exception as exc:
            log.error_message = str(exc)[:1000]
            # Nobody exists at these addresses: trying again only hurts the reputation of the sender
            hopeless = isinstance(exc, smtplib.SMTPRecipientsRefused) and all(
                code >= 500 for code, _ in exc.recipients.values()
            )
            if hopeless or log.attempts >= settings.EMAIL_RETRY_ATTEMPTS:
                self._finish(log, "failed")
            else:
                log.status = "queued"
                log.next_attempt_at = _utcnow() + datetime.timedelta(
                    seconds=min(MAX_RETRY_PAUSE_SECONDS, 30 * 2 ** (log.attempts - 1))
                )
            logger.warning("Email %s attempt %s failed: %s", log.id, log.attempts, exc)
            return
        log.error_message = f"Refused by the mail server: {', '.join(refused)}"[:1000] if refused else None
        self._finish(log, "sent")

    async def deliver_queued(self, db: AsyncSession, batch_size: int = 50) -> int:
        """Worker entry point. SKIP LOCKED lets several workers drain the outbox safely."""
        handled = 0
        while handled < batch_size:
            log = (
                await db.execute(
                    select(EmailDeliveryLog)
                    .where(
                        EmailDeliveryLog.status == "queued",
                        or_(EmailDeliveryLog.next_attempt_at.is_(None), EmailDeliveryLog.next_attempt_at <= _utcnow()),
                    )
                    .order_by(EmailDeliveryLog.created_at.asc())
                    .limit(1)
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if log is None:
                break
            await self.deliver(db, log)
            await db.commit()
            handled += 1
        return handled

    async def dispatch_and_log(
        self,
        db: AsyncSession,
        *,
        project_id: Optional[uuid.UUID],
        ticket_id: Optional[uuid.UUID],
        event_type: str,
        to_emails: List[str],
        cc_emails: List[str],
        subject: str,
        body_text: str,
        html_content: Optional[str] = None,
        skip_dedup: bool = False,
    ) -> EmailDeliveryLog:
        clean_to = sorted({single_line(a, 254) for a in to_emails if a and "@" in a})
        clean_cc = sorted({single_line(a, 254) for a in cc_emails if a and "@" in a} - set(clean_to))
        if not clean_to and clean_cc:
            clean_to, clean_cc = clean_cc, []

        provider = self.get_provider_details()
        log = EmailDeliveryLog(
            id=uuid.uuid4(),
            project_id=project_id,
            ticket_id=ticket_id,
            direction="outbound",
            event_type=event_type[:64],
            to_emails=clean_to,
            cc_emails=clean_cc,
            subject=single_line(subject, 300),
            body_text=body_text,
            body_html=html_content,
            attempts=0,
        )
        db.add(log)

        seed = f"{event_type}:{ticket_id}:{','.join(clean_to)}:{subject}:{body_text}"
        if not clean_to:
            log.error_message = "No valid recipient address"
            self._finish(log, "failed")
        elif not settings.EMAIL_NOTIFICATIONS_ENABLED:
            self._finish(log, "disabled")
        elif not skip_dedup and await self._is_duplicate(seed):
            self._finish(log, "deduplicated")
        elif provider["mode"] == "mock_simulation":
            if provider["provider"] == "console":
                logger.info("[console email] to=%s subject=%s\n%s", ", ".join(clean_to), log.subject, body_text)
            log.attempts = 1
            self._finish(log, "simulated")
        else:
            log.status = "queued"
            log.next_attempt_at = _utcnow()
        return log

    async def notify_client_message(self, db: AsyncSession, *, ticket: Ticket, author: User, message: str) -> None:
        """Sends a message of the staff to the client who reported the ticket, also when that was by email."""
        if not ticket.is_client_visible:
            return
        address: Optional[str] = None
        if ticket.raised_by_id:
            client = (
                await db.execute(
                    select(User)
                    .join(Role, Role.id == User.role_id)
                    .join(ProjectMembership, ProjectMembership.user_id == User.id)
                    .where(
                        User.id == ticket.raised_by_id,
                        User.is_active.is_(True),
                        Role.dashboard_archetype == "client",
                        ProjectMembership.project_id == ticket.project_id,
                    )
                )
            ).scalars().first()
            if client and (client.preferences or {}).get("notify_on_status_change", True):
                address = client.email
        elif ticket.source == "email":
            address = (ticket.custom_fields or {}).get("reporter_email")
        if not address:
            return
        project = await db.get(Project, ticket.project_id)
        if not project or project.space_type != "external":
            return
        cta_url = f"{settings.FRONTEND_BASE_URL}/tickets/{ticket.ticket_number}"
        await self.dispatch_and_log(
            db,
            project_id=ticket.project_id,
            ticket_id=ticket.id,
            event_type="client_message",
            to_emails=[address],
            cc_emails=[],
            subject=f"[{project.code}] #{ticket.ticket_number}: {ticket.subject}",
            body_text=f"{author.name} wrote:\n\n{message}\n\nTicket: #{ticket.ticket_number}\nOpen: {cta_url}\nYou can also answer this email.",
            html_content=self._render_html(f"New message from {author.name}", "New Message", ticket, message, cta_url),
        )

    async def notify_email_waiting(self, db: AsyncSession, project: Project) -> None:
        """Tells the people who get the emails of this project that one waits for a decision."""
        rules = (
            await db.execute(
                select(EmailRoutingRule)
                .where(EmailRoutingRule.project_id == project.id, EmailRoutingRule.is_active.is_(True))
                .order_by(EmailRoutingRule.module_id.is_not(None))  # the rule of the whole project first
            )
        ).scalars()
        rule = next((r for r in rules if r.notify_on_new_feedback and (r.to_emails or r.cc_emails)), None)
        if rule:
            await self.dispatch_and_log(
                db,
                project_id=project.id,
                ticket_id=None,
                event_type="email_waiting",
                to_emails=rule.to_emails or [],
                cc_emails=rule.cc_emails or [],
                subject=f"[{project.code}] An email is waiting for your review",
                body_text=(
                    f"An email for {project.name} did not become a ticket yet, because its sender could not be "
                    "checked.\nPlease accept or discard it under Settings, Activity & Email Log:\n"
                    f"{settings.FRONTEND_BASE_URL}/settings"
                ),
            )

    async def notify_ticket_event(
        self,
        db: AsyncSession,
        *,
        ticket: Ticket,
        event_type: str,  # new_feedback | status_change | assignment | sla_late
        headline: str,
        intro: str,
        extra_to: Optional[List[str]] = None,
        extra_intro: Optional[str] = None,  # other words for the people in extra_to
    ) -> Optional[EmailDeliveryLog]:
        """Resolves module/project EmailRoutingRule To & CC lists plus Action Owner (and backup if offline)."""
        rules = (
            await db.execute(
                select(EmailRoutingRule).where(
                    EmailRoutingRule.project_id == ticket.project_id,
                    EmailRoutingRule.is_active.is_(True),
                    or_(EmailRoutingRule.module_id == ticket.module_id, EmailRoutingRule.module_id.is_(None)),
                )
            )
        ).scalars().all()
        # The module's own rule wins over the project default
        rule = next((r for r in rules if r.module_id is not None), None) or next(iter(rules), None)

        to_list: List[str] = []
        cc_list: List[str] = []
        if rule and (
            (event_type == "new_feedback" and rule.notify_on_new_feedback)
            or (event_type == "status_change" and rule.notify_on_status_change)
            or (event_type == "assignment" and rule.notify_on_assignment)
            # Somebody has to hear about a late ticket that has neither an owner nor a team lead
            or (event_type == "sla_late" and not ticket.action_owner_id and not extra_to)
        ):
            to_list.extend(rule.to_emails or [])
            cc_list.extend(rule.cc_emails or [])

        if ticket.action_owner_id:
            owner = (await db.execute(select(User).where(User.id == ticket.action_owner_id))).scalar_one_or_none()
            if owner and owner.is_active:
                pref_key = {"assignment": "notify_on_assign", "status_change": "notify_on_status_change"}.get(event_type)
                if pref_key is None or (owner.preferences or {}).get(pref_key, True):
                    to_list.append(owner.email)
                if owner.availability in ("offline", "on_leave") and owner.backup_assignee_id:
                    backup = (
                        await db.execute(select(User).where(User.id == owner.backup_assignee_id))
                    ).scalar_one_or_none()
                    if backup and backup.is_active:
                        cc_list.append(backup.email)

        proj_code = (
            await db.execute(select(Project.code).where(Project.id == ticket.project_id))
        ).scalar_one_or_none() or "PRJ"
        cta_url = f"{settings.FRONTEND_BASE_URL}/tickets/{ticket.ticket_number}"
        subject = f"[{proj_code}] #{ticket.ticket_number} ({ticket.severity.upper()}): {ticket.subject}"

        def message(text: str) -> Dict[str, Any]:
            return {
                "project_id": ticket.project_id,
                "ticket_id": ticket.id,
                "event_type": event_type,
                "subject": subject,
                "body_text": f"{text}\n\nTicket: #{ticket.ticket_number}\nSubject: {ticket.subject}\nOpen: {cta_url}",
                "html_content": self._render_html(
                    headline, event_type.replace("_", " ").title(), ticket, text, cta_url
                ),
            }

        log: Optional[EmailDeliveryLog] = None
        if to_list or cc_list:
            log = await self.dispatch_and_log(db, to_emails=to_list, cc_emails=cc_list, **message(intro))
        # The reporter gets a separate message so internal addresses are never disclosed to clients
        internal = {a.lower() for a in to_list + cc_list}
        for address in extra_to or []:
            if address.lower() not in internal:
                reporter_log = await self.dispatch_and_log(
                    db, to_emails=[address], cc_emails=[], **message(extra_intro or intro)
                )
                log = log or reporter_log
        return log


email_dispatcher = EmailDispatcher()
