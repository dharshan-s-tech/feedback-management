from __future__ import annotations
import re
import secrets
import uuid
from typing import Dict, List, Optional, Set

from sqlalchemy import and_, func, or_, select, true
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Role, Ticket, TicketComment, User, WorkflowStatus

# Permissions that unlock each editable field; holding any one of them is enough
_DEV_OR_TRIAGE = ("ticket:triage", "ticket:update_dev_status")
FIELD_PERMISSIONS: Dict[str, tuple[str, ...]] = {
    "module_id": ("ticket:triage",),
    "category_id": ("ticket:triage",),
    "severity": ("ticket:triage",),
    "subject": ("ticket:triage",),
    "assigned_team_id": ("ticket:triage", "ticket:assign"),
    "bs_translated_brief": ("ticket:translate",),
    "client_status_note": ("ticket:publish_client_update",),
    "is_client_visible": ("ticket:triage", "ticket:publish_client_update"),
    "status_id": _DEV_OR_TRIAGE,
    "remarks": _DEV_OR_TRIAGE,
    "deadline_date": _DEV_OR_TRIAGE,
    "is_blocked": _DEV_OR_TRIAGE,
    "blocker_reason": _DEV_OR_TRIAGE,
}

def needs_review():
    """Raised by a client, and support has not yet explained it to the developers."""
    return and_(func.coalesce(Ticket.bs_translated_brief, "") == "", Ticket.raised_by_perspective == "client")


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


async def find_waiting_status(db: AsyncSession, project_id: uuid.UUID) -> Optional[WorkflowStatus]:
    """First open status that does not count open time: the ticket waits for the client."""
    return (
        await db.execute(
            select(WorkflowStatus)
            .where(
                or_(WorkflowStatus.project_id == project_id, WorkflowStatus.project_id.is_(None)),
                WorkflowStatus.status == "active",
                WorkflowStatus.applies_to_feedback.is_(True),
                WorkflowStatus.is_closed.is_(False),
                WorkflowStatus.is_aging.is_(False),
            )
            .order_by(WorkflowStatus.sort_order.asc())
        )
    ).scalars().first()


async def find_next_status(db: AsyncSession, current: WorkflowStatus) -> Optional[WorkflowStatus]:
    """Where tickets of this status move on to by themselves, e.g. Released -> Closed."""
    if not current.auto_target_status_name:
        return None
    return (
        await db.execute(
            select(WorkflowStatus)
            .where(
                WorkflowStatus.name == current.auto_target_status_name,
                WorkflowStatus.status == "active",
                or_(WorkflowStatus.project_id == current.project_id, WorkflowStatus.project_id.is_(None)),
            )
            .order_by(WorkflowStatus.project_id.desc().nullslast())
        )
    ).scalars().first()


def readable_comments(user: User, role: Role):
    """Condition for the comments of a ticket that this person may read."""
    if role.dashboard_archetype == "client":
        return TicketComment.visibility == "client_public"
    if role.dashboard_archetype == "developer":
        return or_(TicketComment.visibility != "bs_internal", TicketComment.author_id == user.id)
    return true()


def writable_visibilities(role: Role, perms: Set[str], all_permissions: bool = False) -> List[str]:
    """The kinds of comments this person may write. The support team's own notes are not for developers."""
    kinds = {"client_public": "ticket:comment_client"}
    if role.dashboard_archetype != "client":
        kinds["dev_internal"] = "ticket:comment_internal"
        if role.dashboard_archetype != "developer":
            kinds["bs_internal"] = "ticket:comment_internal"
    return [kind for kind, key in kinds.items() if all_permissions or key in perms]
