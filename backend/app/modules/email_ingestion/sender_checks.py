"""Decides whether an email may be filed at once or has to wait until somebody has looked at it."""
from __future__ import annotations
import datetime
import re
from typing import Any, Dict, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import EmailDeliveryLog, Ticket, User


def looks_forged(headers: Optional[Dict[str, Any]]) -> bool:
    """
    Reads the verdict of the receiving mail server (SPF, DKIM, DMARC). That server puts its header
    above those the sender may have added, so only the first one counts. No verdict is no proof.
    """
    value = next((str(v) for k, v in (headers or {}).items() if k.lower() == "authentication-results"), "")
    results = dict(reversed(re.findall(r"\b(dmarc|dkim|spf)\s*=\s*([a-z]+)", value.lower())))
    if "dmarc" in results and results["dmarc"] in ("pass", "fail"):
        return results["dmarc"] == "fail"
    return results.get("spf") in ("fail", "softfail") and results.get("dkim") != "pass"


async def is_known_sender(db: AsyncSession, sender: str) -> bool:
    """People with an account, approved domains, and everybody whose earlier email became a ticket."""
    if sender.rpartition("@")[2] in {d.strip().lower().lstrip("@") for d in settings.INBOUND_APPROVED_DOMAINS}:
        return True
    user = await db.execute(select(User.id).where(User.email == sender, User.is_active.is_(True)))
    if user.first():
        return True
    earlier = await db.execute(
        select(Ticket.id)
        .where(Ticket.custom_fields["reporter_email"].astext == sender, Ticket.is_deleted.is_(False))
        .limit(1)
    )
    return earlier.first() is not None


async def emails_in_last_hour(db: AsyncSession, sender: str) -> int:
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)
    return (
        await db.execute(
            select(func.count(EmailDeliveryLog.id)).where(
                EmailDeliveryLog.sender_email == sender,
                EmailDeliveryLog.direction == "inbound",
                EmailDeliveryLog.created_at > since,
            )
        )
    ).scalar_one()
