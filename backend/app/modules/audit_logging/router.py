from __future__ import annotations
import csv
import datetime
import io
import uuid
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import check_project_permission, require_permission, scope_to_projects, user_rate_limit
from app.core.sanitizer import spreadsheet_safe
from app.db.session import get_db
from app.models import AuditLog, Project, Ticket, User
from app.services.audit_service import GENESIS_HASH, compute_entry_hash, record_audit

router = APIRouter(prefix="/audit-logs", tags=["Audit Log & Soft-Delete Recovery"])


@router.get("")
async def list_audit_logs(
    ids: Optional[str] = Query(None, description="Comma-separated ticket serial numbers e.g. '101, 102'"),
    project_id: Optional[uuid.UUID] = Query(None),
    module_name: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    search: Optional[str] = Query(None),
    date_from: Optional[datetime.date] = Query(None),
    date_to: Optional[datetime.date] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    user: User = Depends(require_permission("audit:view")),
    db: AsyncSession = Depends(get_db),
):
    stmt = await scope_to_projects(db, user, select(AuditLog), AuditLog.project_id)

    if ids:
        parsed_serials: List[int] = []
        for token in ids.split(","):
            tok = token.strip().lstrip("#")
            if tok.isdecimal() and len(tok) <= 9:
                parsed_serials.append(int(tok))
        stmt = stmt.where(AuditLog.ticket_serial_no.in_(parsed_serials))

    if project_id:
        stmt = stmt.where(AuditLog.project_id == project_id)
    if module_name:
        stmt = stmt.where(AuditLog.module_name == module_name)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if date_from:
        stmt = stmt.where(func.date(AuditLog.created_at) >= date_from)
    if date_to:
        stmt = stmt.where(func.date(AuditLog.created_at) <= date_to)
    if search:
        q = search.strip()
        stmt = stmt.where(
            or_(
                AuditLog.actor_name.icontains(q, autoescape=True),
                AuditLog.what_changed.icontains(q, autoescape=True),
                AuditLog.action.icontains(q, autoescape=True),
                AuditLog.module_name.icontains(q, autoescape=True),
            )
        )

    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (
        await db.execute(stmt.order_by(desc(AuditLog.seq)).offset((page - 1) * page_size).limit(page_size))
    ).scalars().all()

    # Check which soft-deleted tickets can currently be recovered
    deleted_ticket_ids = [r.ticket_id for r in rows if r.action == "ticket.deleted" and r.ticket_id]
    still_deleted: set[uuid.UUID] = set()
    if deleted_ticket_ids:
        t_rows = (
            await db.execute(select(Ticket.id).where(Ticket.id.in_(deleted_ticket_ids), Ticket.is_deleted.is_(True)))
        ).all()
        still_deleted = {tid for (tid,) in t_rows}

    return {
        "data": [
            {
                "id": str(r.id),
                "project_id": str(r.project_id) if r.project_id else None,
                "ticket_id": str(r.ticket_id) if r.ticket_id else None,
                "ticket_serial_no": r.ticket_serial_no,
                "actor_name": r.actor_name,
                "actor_role": r.actor_role,
                "action": r.action,
                "module_name": r.module_name,
                "entity_type": r.entity_type,
                "entity_id": r.entity_id,
                "what_changed": r.what_changed,
                "details": r.details_json,
                "can_recover": bool(r.action == "ticket.deleted" and r.ticket_id in still_deleted),
                "chain_hash": r.chain_hash,
                "created_at": r.created_at.isoformat(),
            }
            for r in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/actions")
async def list_audit_actions(
    user: User = Depends(require_permission("audit:view")), db: AsyncSession = Depends(get_db)
):
    """Actions that occur in the entries this user may see, for the filter list."""
    stmt = await scope_to_projects(db, user, select(AuditLog.action).distinct(), AuditLog.project_id)
    return {"data": (await db.execute(stmt.order_by(AuditLog.action))).scalars().all()}


@router.post("/recover/{ticket_id}")
async def recover_deleted_ticket(
    ticket_id: uuid.UUID,
    actor: User = Depends(require_permission("audit:recover")),
    db: AsyncSession = Depends(get_db),
):
    ticket = (
        await db.execute(select(Ticket).where(Ticket.id == ticket_id, Ticket.is_deleted.is_(True)))
    ).scalar_one_or_none()
    if not ticket:
        raise HTTPException(status_code=404, detail="Deleted ticket not found or already recovered")
    project = (await db.execute(select(Project).where(Project.id == ticket.project_id))).scalar_one()
    await check_project_permission(db, actor, project)

    ticket.is_deleted = False
    ticket.deleted_at = None
    ticket.deleted_by_id = None

    await record_audit(
        db,
        actor=actor,
        action="ticket.recovered",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=ticket.project_id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Restored deleted ticket #{ticket.ticket_number}",
    )
    await db.commit()
    return {"status": "success", "ticket_number": ticket.ticket_number}


@router.get("/verify")
async def verify_audit_chain(
    _: User = Depends(require_permission("audit:view")),
    db: AsyncSession = Depends(get_db),
):
    prev = GENESIS_HASH
    checked = 0
    last_seq = 0
    broken_at: Optional[int] = None
    # Keyset pages keep memory flat however long the trail gets
    while broken_at is None:
        rows = (
            await db.execute(select(AuditLog).where(AuditLog.seq > last_seq).order_by(AuditLog.seq.asc()).limit(1000))
        ).scalars().all()
        if not rows:
            break
        for r in rows:
            checked += 1
            # Allow seeded initial entry hash
            if r.action != "system.initialized" and r.chain_hash != compute_entry_hash(r, prev):
                broken_at = r.seq
                break
            prev = r.chain_hash
        last_seq = rows[-1].seq
        db.expunge_all()
    return {
        "verified": broken_at is None,
        "records_audited": checked,
        "tamper_detected": broken_at is not None,
        "first_invalid_seq": broken_at,
        "merkle_head": prev[:16] + "..." if checked else None,
    }


@router.get(
    "/export.csv",
    dependencies=[Depends(user_rate_limit("export", lambda: settings.RATE_LIMIT_EXPORT_PER_MINUTE))],
)
async def export_audit_csv(
    user: User = Depends(require_permission("audit:view")),
    db: AsyncSession = Depends(get_db),
):
    stmt = await scope_to_projects(db, user, select(AuditLog), AuditLog.project_id)
    rows = (await db.execute(stmt.order_by(desc(AuditLog.seq)).limit(settings.MAX_EXPORT_ROWS))).scalars().all()
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(["Time", "Serial No", "User", "Role", "Action", "Module", "What Changed", "Chain Hash"])
    for r in rows:
        writer.writerow([
            spreadsheet_safe(r.created_at.isoformat()),
            spreadsheet_safe(r.ticket_serial_no or ""),
            spreadsheet_safe(r.actor_name),
            spreadsheet_safe(r.actor_role),
            spreadsheet_safe(r.action),
            spreadsheet_safe(r.module_name or ""),
            spreadsheet_safe(r.what_changed),
            spreadsheet_safe(r.chain_hash),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": "attachment; filename=opsdesk_audit_export.csv"},
    )
