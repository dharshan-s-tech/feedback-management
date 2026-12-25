"""SLA timers: how long a ticket may stay open. Staff only; clients never see them."""
from __future__ import annotations
import datetime
from typing import Any, Dict, Optional

from fastapi import HTTPException
from sqlalchemy import and_

from app.core.config import settings
from app.core.options import SEVERITIES
from app.models import Project, Ticket, WorkflowStatus

# Holding any one of them is enough
SET_TIMER_PERMISSIONS = ("project:configure", "ticket:triage")
SETTINGS_KEY = "sla_minutes"


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _is_valid(minutes: Any) -> bool:
    return type(minutes) is int and 1 <= minutes <= settings.SLA_MAX_MINUTES


def project_timers(project: Project) -> Dict[str, int]:
    """Minutes per severity. Severities without a timer are left out."""
    stored = (project.custom_settings or {}).get(SETTINGS_KEY)
    return {s: stored[s] for s in SEVERITIES if _is_valid(stored.get(s))} if isinstance(stored, dict) else {}


def merge_timers(current: Dict[str, int], changes: Any) -> Dict[str, int]:
    """Applies changes per severity; None removes a timer."""
    if not isinstance(changes, dict):
        raise HTTPException(status_code=422, detail="SLA timers must be given per severity")
    merged = dict(current)
    for severity, minutes in changes.items():
        if severity not in SEVERITIES:
            raise HTTPException(status_code=422, detail=f"Unknown severity '{severity}'")
        if minutes is None:
            merged.pop(severity, None)
        elif _is_valid(minutes):
            merged[severity] = minutes
        else:
            raise HTTPException(
                status_code=422,
                detail=f"The time limit for {SEVERITIES[severity]} must be between 1 and {settings.SLA_MAX_MINUTES} minutes",
            )
    return merged


def start_timer(ticket: Ticket, project: Project, minutes: Optional[int]) -> bool:
    """Counts from now. Asking for the timer that already runs does not restart it."""
    target = minutes or ticket.sla_minutes or project_timers(project).get(ticket.severity)
    if not target:
        raise HTTPException(
            status_code=422,
            detail=f"This project has no time limit for severity {SEVERITIES[ticket.severity]}. Enter one.",
        )
    if not _is_valid(target):
        raise HTTPException(status_code=422, detail=f"The time limit can be at most {settings.SLA_MAX_MINUTES} minutes")
    if ticket.sla_due_at is not None and target == ticket.sla_minutes:
        return False
    ticket.sla_minutes = target
    ticket.sla_due_at = _now() + datetime.timedelta(minutes=target)
    ticket.sla_breached_at = ticket.sla_alerted_at = None
    return True


def clear_timer(ticket: Ticket) -> bool:
    if ticket.sla_due_at is None:
        return False
    ticket.sla_minutes = ticket.sla_due_at = ticket.sla_breached_at = ticket.sla_alerted_at = None
    return True


def record_status_change(ticket: Ticket, was_closed: bool, is_closed: bool) -> None:
    """The first closing status decides; moving on from Released to Closed later changes nothing."""
    if ticket.sla_due_at is None or was_closed == is_closed:
        return
    now = _now()
    ticket.sla_breached_at = now if is_closed and now > ticket.sla_due_at else None


def is_breached():
    """SQL condition: still open after its time. Needs WorkflowStatus in the statement."""
    return and_(Ticket.sla_due_at <= _now(), WorkflowStatus.is_closed.is_(False))


def serialize_timer(ticket: Ticket, is_closed: bool) -> Dict[str, Any]:
    if ticket.sla_due_at is None:
        return {"enabled": False, "is_breached": False, "status": "none"}
    if is_closed:
        breached = ticket.sla_breached_at is not None
        state = "closed_breached" if breached else "met"
    else:
        breached = ticket.sla_due_at <= _now()
        state = "breached" if breached else "active"
    return {
        "enabled": True,
        "minutes": ticket.sla_minutes,
        "due_at": ticket.sla_due_at.isoformat(),
        "breached_at": ticket.sla_breached_at.isoformat() if ticket.sla_breached_at else None,
        "is_breached": breached,
        "status": state,
    }
