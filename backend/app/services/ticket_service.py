from __future__ import annotations
import re
import secrets
import uuid
from typing import Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Ticket, WorkflowStatus

# Matches numbers produced by generate_ticket_number, e.g. "WEB-48213"
TICKET_NUMBER_RE = re.compile(r"\b([A-Z0-9][A-Z0-9_-]{1,19}-\d{5,9})\b")


def generate_ticket_token() -> str:
    """Unguessable reply token used in support+<token>@domain."""
    return f"tk-{secrets.token_hex(12)}"


async def generate_ticket_number(db: AsyncSession, project_code: str) -> str:
    """Random per-project number; widens the range when a project's short numbers fill up."""
    for digits in (5, 5, 5, 5, 6, 7, 8, 9):
        low = 10 ** (digits - 1)
        candidate = f"{project_code}-{low + secrets.randbelow(9 * low)}"
        taken = (await db.execute(select(Ticket.id).where(Ticket.ticket_number == candidate))).scalar_one_or_none()
        if taken is None:
            return candidate
    raise RuntimeError(f"Could not allocate a ticket number for project {project_code}")


async def find_initial_status(db: AsyncSession, project_id: uuid.UUID) -> Optional[WorkflowStatus]:
    """First active, still-open status available to the project."""
    return (
        await db.execute(
            select(WorkflowStatus)
            .where(
                or_(WorkflowStatus.project_id == project_id, WorkflowStatus.project_id.is_(None)),
                WorkflowStatus.status == "active",
                WorkflowStatus.is_closed.is_(False),
            )
            .order_by(WorkflowStatus.sort_order.asc())
        )
    ).scalars().first()
