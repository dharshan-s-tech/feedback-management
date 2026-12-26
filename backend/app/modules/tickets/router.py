from __future__ import annotations
import asyncio
import datetime
import io
import uuid
from dataclasses import dataclass, fields
from typing import Any, Dict, List, Optional

import openpyxl
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import and_, asc, case, delete, desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import (
    assert_any_permission,
    check_project_permission,
    get_accessible_projects_query,
    get_current_user,
    get_effective_role_and_permissions,
    has_any,
    load_ticket_for_user,
    require_permission,
    staff_with_access,
    validate_assignee,
    validate_team,
    user_rate_limit,
)
from app.core.options import COMMENT_VISIBILITIES, SEVERITIES, TICKET_FIELD_LABELS, TICKET_SOURCES, one_of
from app.core.sanitizer import Trimmed, spreadsheet_safe
from app.db.session import get_db
from app.models import (
    Attachment,
    AuditLog,
    EmailRoutingRule,
    MeetingNote,
    MeetingNoteTicket,
    QuickReply,
    Project,
    ProjectCategory,
    ProjectModule,
    ProjectTeam,
    Role,
    Team,
    Ticket,
    TicketComment,
    User,
    WorkflowStatus,
)
from app.services import sla_service
from app.services.audit_service import lock_audit, record_audit
from app.services.email_service import email_dispatcher
from app.services.ticket_service import (
    FIELD_PERMISSIONS,
    find_initial_status,
    find_next_status,
    find_waiting_status,
    generate_ticket_number,
    generate_ticket_token,
    needs_review,
    readable_comments,
    writable_visibilities,
)

router = APIRouter(tags=["Manual Ticketing, Feedback & Meeting Notes"])


TEXT_LIMIT = 50_000
# Everyday words for clients in the export; the site uses the same ones (lib/access.ts)
CLIENT_FIELD_NAMES = {"Module": "Area", "Severity": "Priority", "Subject": "Summary"}


class TicketCreate(BaseModel):
    project_id: uuid.UUID
    module_id: Optional[uuid.UUID] = None
    category_id: Optional[uuid.UUID] = None
    severity: str = Field("medium", pattern=one_of(SEVERITIES))
    subject: Trimmed = Field(..., min_length=3, max_length=240)
    original_description: Trimmed = Field(..., min_length=3, max_length=TEXT_LIMIT)
    bs_translated_brief: Optional[str] = Field(None, max_length=TEXT_LIMIT)
    is_client_visible: bool = True
    deadline_date: Optional[datetime.date] = None
    assigned_team_id: Optional[uuid.UUID] = None
    action_owner_id: Optional[uuid.UUID] = None
    source: Optional[str] = Field(None, max_length=32)
    sla_enabled: bool = False
    sla_minutes: Optional[int] = Field(None, ge=1)  # default: the project's timer for the severity
    custom_fields: Dict[str, Any] = Field(default_factory=dict)


class TicketUpdate(BaseModel):
    module_id: Optional[uuid.UUID] = None
    category_id: Optional[uuid.UUID] = None
    status_id: Optional[uuid.UUID] = None
    severity: Optional[str] = Field(None, pattern=one_of(SEVERITIES))
    subject: Optional[Trimmed] = Field(None, min_length=3, max_length=240)
    bs_translated_brief: Optional[str] = Field(None, max_length=TEXT_LIMIT)
    remarks: Optional[str] = Field(None, max_length=TEXT_LIMIT)
    client_status_note: Optional[str] = Field(None, max_length=TEXT_LIMIT)
    is_client_visible: Optional[bool] = None
    is_blocked: Optional[bool] = None
    blocker_reason: Optional[str] = Field(None, max_length=TEXT_LIMIT)
    deadline_date: Optional[datetime.date] = None
    assigned_team_id: Optional[uuid.UUID] = None
    action_owner_id: Optional[uuid.UUID] = None
    sla_enabled: Optional[bool] = None
    sla_minutes: Optional[int] = Field(None, ge=1)


class BulkTicketUpdate(BaseModel):
    ticket_ids: List[uuid.UUID] = Field(..., min_length=1, max_length=200)
    status_id: Optional[uuid.UUID] = None
    action_owner_id: Optional[uuid.UUID] = None
    assigned_team_id: Optional[uuid.UUID] = None
    deadline_date: Optional[datetime.date] = None
    remarks: Optional[str] = Field(None, max_length=TEXT_LIMIT)


class CommentCreate(BaseModel):
    content: Trimmed = Field(..., min_length=1, max_length=TEXT_LIMIT)
    visibility: str = Field("client_public", pattern=one_of(COMMENT_VISIBILITIES))
    is_clarification_request: bool = False


class ReopenPayload(BaseModel):
    reason: Trimmed = Field(..., min_length=3, max_length=TEXT_LIMIT)


class ClientQuestionPayload(BaseModel):
    question: Trimmed = Field(..., min_length=3, max_length=TEXT_LIMIT)


class QuickReplyPayload(BaseModel):
    title: Trimmed = Field(..., min_length=2, max_length=80)
    content: Trimmed = Field(..., min_length=3, max_length=TEXT_LIMIT)


class MeetingNoteCreate(BaseModel):
    title: Trimmed = Field(..., min_length=3, max_length=200)
    meeting_date: Optional[datetime.datetime] = None
    attendees: List[str] = Field(default_factory=list)
    summary: str = Field(..., min_length=3, max_length=TEXT_LIMIT)
    action_items: List[Dict[str, Any]] = Field(default_factory=list)
    ticket_ids: List[uuid.UUID] = Field(default_factory=list)


@dataclass
class TicketFilters:
    """Query parameters shared by the list, the survey charts and the export, so all three show the same tickets."""

    project_id: Optional[uuid.UUID] = Query(None)
    space_type: Optional[str] = Query(None)
    module_id: Optional[uuid.UUID] = Query(None)
    module_name: Optional[str] = Query(None)  # a bar of the charts: modules of several projects can share a name
    category_id: Optional[uuid.UUID] = Query(None)
    severity: Optional[str] = Query(None)
    status_id: Optional[uuid.UUID] = Query(None)
    status_name: Optional[str] = Query(None)
    raised_by: Optional[str] = Query(None)
    source: Optional[str] = Query(None)
    date_from: Optional[datetime.date] = Query(None)
    date_to: Optional[datetime.date] = Query(None)
    search: Optional[str] = Query(None)
    only_mine: bool = Query(False)
    only_blocked: bool = Query(False)
    is_closed: Optional[bool] = Query(None)
    needs_review: bool = Query(False)
    assigned_to_me: bool = Query(False)
    action_owner_id: Optional[uuid.UUID] = Query(None)
    unassigned: bool = Query(False)
    sla_breached: bool = Query(False)


@dataclass
class TicketSorting:
    sort_by: str = Query(
        "serial_no",
        pattern="^(serial_no|project|module|category|created_at|severity|raised_by|subject|status|deadline_date|owner)$",
    )
    sort_dir: str = Query("desc", pattern="^(asc|desc)$")

    def clauses(self, is_client: bool) -> List[Any]:
        if is_client and self.sort_by == "owner":
            self.sort_by = "serial_no"
        severity_rank = case(
            *((Ticket.severity == key, rank) for rank, key in enumerate(reversed(SEVERITIES), start=1)), else_=0
        )
        column = {
            "serial_no": Ticket.serial_no,
            "project": Project.name,
            "module": ProjectModule.name,
            "category": ProjectCategory.name,
            "created_at": Ticket.created_at,
            "severity": severity_rank,
            "raised_by": Ticket.raised_by_name,
            "subject": Ticket.subject,
            "status": WorkflowStatus.sort_order,
            "deadline_date": Ticket.deadline_date,
            "owner": User.name,
        }[self.sort_by]
        primary = asc(column) if self.sort_dir == "asc" else desc(column)
        return [primary.nullslast()] + ([] if self.sort_by == "serial_no" else [desc(Ticket.serial_no)])


def _shown_module_name(is_client: bool):
    hidden = and_(ProjectModule.visibility == "internal_only", is_client)
    return case((ProjectModule.id.is_(None), "Unassigned Module"), (hidden, "Other"), else_=ProjectModule.name)


def _shown_status_name(is_client: bool):
    return WorkflowStatus.client_label if is_client else WorkflowStatus.name


async def _build_filtered_ticket_stmt(db: AsyncSession, user: User, filters: TicketFilters):
    role, _ = await get_effective_role_and_permissions(db, user, filters.project_id)
    proj_subq = (await get_accessible_projects_query(db, user)).with_only_columns(Project.id)

    stmt = (
        select(Ticket, Project, ProjectModule, ProjectCategory, WorkflowStatus, User)
        .join(Project, Ticket.project_id == Project.id)
        .outerjoin(ProjectModule, Ticket.module_id == ProjectModule.id)
        .outerjoin(ProjectCategory, Ticket.category_id == ProjectCategory.id)
        .join(WorkflowStatus, Ticket.status_id == WorkflowStatus.id)
        .outerjoin(User, Ticket.action_owner_id == User.id)
        .where(Ticket.is_deleted.is_(False), Ticket.project_id.in_(proj_subq))
    )

    if role.dashboard_archetype == "client":
        stmt = stmt.where(Ticket.is_client_visible.is_(True), Project.space_type == "external")

    if filters.project_id:
        stmt = stmt.where(Ticket.project_id == filters.project_id)
    if filters.space_type:
        stmt = stmt.where(Project.space_type == filters.space_type)
    if filters.module_id:
        stmt = stmt.where(Ticket.module_id == filters.module_id)
    if filters.module_name:
        stmt = stmt.where(_shown_module_name(role.dashboard_archetype == "client") == filters.module_name)
    if filters.status_name:
        stmt = stmt.where(_shown_status_name(role.dashboard_archetype == "client") == filters.status_name)
    if filters.category_id:
        stmt = stmt.where(Ticket.category_id == filters.category_id)
    if filters.severity:
        stmt = stmt.where(Ticket.severity == filters.severity)
    if filters.status_id and role.dashboard_archetype == "client":
        # Clients filter by the label they see, which may cover several internal statuses
        label = select(WorkflowStatus.client_label).where(WorkflowStatus.id == filters.status_id).scalar_subquery()
        stmt = stmt.where(WorkflowStatus.client_label == label)
    elif filters.status_id:
        stmt = stmt.where(Ticket.status_id == filters.status_id)
    if filters.raised_by:
        stmt = stmt.where(Ticket.raised_by_name.icontains(filters.raised_by.strip(), autoescape=True))
    if filters.source:
        stmt = stmt.where(Ticket.source == filters.source)
    if filters.date_from:
        stmt = stmt.where(func.date(Ticket.created_at) >= filters.date_from)
    if filters.date_to:
        stmt = stmt.where(func.date(Ticket.created_at) <= filters.date_to)
    if filters.only_mine:
        stmt = stmt.where(or_(Ticket.action_owner_id == user.id, Ticket.raised_by_id == user.id))
    if filters.assigned_to_me:
        stmt = stmt.where(Ticket.action_owner_id == user.id)
    if role.dashboard_archetype != "client":  # clients do not learn who works on a ticket
        if filters.action_owner_id:
            stmt = stmt.where(Ticket.action_owner_id == filters.action_owner_id)
        if filters.unassigned:
            stmt = stmt.where(Ticket.action_owner_id.is_(None))
    if filters.only_blocked and role.dashboard_archetype != "client":
        stmt = stmt.where(Ticket.is_blocked.is_(True))
    if filters.is_closed is not None:
        stmt = stmt.where(WorkflowStatus.is_closed.is_(filters.is_closed))
    if filters.needs_review and role.dashboard_archetype != "client":
        stmt = stmt.where(needs_review())
    if filters.sla_breached and role.dashboard_archetype != "client":
        stmt = stmt.where(sla_service.is_breached())
    if filters.search:
        text = filters.search.strip()
        columns = [Ticket.subject, Ticket.original_description, Ticket.raised_by_name]
        if role.dashboard_archetype != "client":
            columns.append(User.name)  # the action owner, whom clients do not see
        matches = [column.icontains(text, autoescape=True) for column in columns]
        # The site shows "#SHOP-12345", so people type or paste it with the sign
        matches.append(Ticket.ticket_number.icontains(text.removeprefix("#") or text, autoescape=True))
        stmt = stmt.where(or_(*matches))

    return stmt, role


def _visible(taxonomy, is_client: bool) -> bool:
    """Internal-only module and category names stay hidden from clients."""
    return not is_client or taxonomy.visibility != "internal_only"


async def _serialize_ticket_row(
    db: AsyncSession,
    row,
    archetype: str,
    routing_map: Dict[tuple[uuid.UUID, Optional[uuid.UUID]], EmailRoutingRule],
    att_map: Dict[uuid.UUID, List[Dict[str, Any]]],
) -> Dict[str, Any]:
    t, p, mod, cat, ws, owner = row
    is_client = archetype == "client"
    rule = routing_map.get((t.project_id, t.module_id)) or routing_map.get((t.project_id, None))

    # Aging calculation
    aging_mins = t.aging_minutes
    if ws.is_aging and not ws.is_closed:
        delta = datetime.datetime.now(datetime.timezone.utc) - t.status_changed_at
        aging_mins += max(0, int(delta.total_seconds() // 60))

    return {
        "id": str(t.id),
        "serial_no": None if is_client else t.serial_no,
        "ticket_number": t.ticket_number,
        "ticket_token": None if is_client else t.ticket_token,
        "project": {
            "id": str(p.id),
            "code": p.code,
            "slug": p.slug,
            "name": p.name,
            "space_type": None if is_client else p.space_type,
        },
        "module": {"id": str(mod.id), "name": mod.name} if mod and _visible(mod, is_client) else None,
        "category": {"id": str(cat.id), "name": cat.name} if cat and _visible(cat, is_client) else None,
        "status": {
            "id": str(ws.id),
            "name": ws.client_label if is_client else ws.name,
            "raw_name": ws.client_label if is_client else ws.name,
            "client_label": ws.client_label,
            "tone": ws.tone,
            "is_closed": ws.is_closed,
            "is_aging": ws.is_aging and not is_client,
            "requires_deadline": ws.requires_deadline and not is_client,
            "requires_remarks": ws.requires_remarks and not is_client,
        },
        "severity": t.severity,
        "source": t.source,
        "source_label": TICKET_SOURCES.get(t.source, t.source),
        "raised_by_perspective": t.raised_by_perspective,
        "subject": t.subject,
        "original_description": t.original_description,
        "bs_translated_brief": None if is_client else t.bs_translated_brief,
        "remarks": None if is_client else t.remarks,
        "client_status_note": t.client_status_note,
        "is_client_visible": t.is_client_visible,
        "is_blocked": False if is_client else t.is_blocked,
        "reopened_by_client": False if is_client else t.reopened_by_client,
        # Finished work that closes by itself later; the client may confirm it sooner
        "can_confirm": is_client and ws.is_closed and bool(ws.auto_target_status_name),
        "blocker_reason": None if is_client else t.blocker_reason,
        "deadline_date": t.deadline_date.isoformat() if t.deadline_date else None,
        "raised_by_name": t.raised_by_name,
        "assigned_team_id": str(t.assigned_team_id) if t.assigned_team_id and not is_client else None,
        "custom_fields": {k: v for k, v in (t.custom_fields or {}).items() if not (is_client and k == "reporter_email")},
        "action_owner": (
            None
            if is_client or not owner
            else {"id": str(owner.id), "name": owner.name, "initials": owner.initials, "email": owner.email}
        ),
        "routing_preview": (
            None
            if is_client or not rule
            else {"leader": rule.leader_name, "to_emails": rule.to_emails, "cc_emails": rule.cc_emails}
        ),
        "attachments": att_map.get(t.id, []),
        "sla": None if is_client else sla_service.serialize_timer(t, ws.is_closed),
        "aging_minutes": 0 if is_client else aging_mins,
        "created_at": t.created_at.isoformat(),
        "updated_at": t.updated_at.isoformat(),
    }


@router.get("/tickets")
async def list_tickets(
    filters: TicketFilters = Depends(),
    sorting: TicketSorting = Depends(),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=200),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt, role = await _build_filtered_ticket_stmt(db, user, filters)

    count_stmt = select(func.count()).select_from(stmt.subquery())
    total = (await db.execute(count_stmt)).scalar_one()

    rows = (
        await db.execute(
            stmt.order_by(*sorting.clauses(role.dashboard_archetype == "client")).offset((page - 1) * page_size).limit(page_size)
        )
    ).all()

    ticket_ids = [r[0].id for r in rows]
    proj_ids = list({r[0].project_id for r in rows})

    routing_map: Dict[tuple[uuid.UUID, Optional[uuid.UUID]], EmailRoutingRule] = {}
    if proj_ids:
        rules = (
            await db.execute(
                select(EmailRoutingRule).where(EmailRoutingRule.project_id.in_(proj_ids), EmailRoutingRule.is_active.is_(True))
            )
        ).scalars().all()
        for rule in rules:
            routing_map[(rule.project_id, rule.module_id)] = rule

    att_map: Dict[uuid.UUID, List[Dict[str, Any]]] = {}
    if ticket_ids:
        atts = (
            await db.execute(select(Attachment).where(Attachment.ticket_id.in_(ticket_ids)))
        ).scalars().all()
        for a in atts:
            att_map.setdefault(a.ticket_id, []).append({
                "id": str(a.id),
                "file_name": a.file_name,
                "mime_type": a.mime_type,
                "size_bytes": a.size_bytes,
                "scan_verdict": a.scan_verdict,
                "link_url": a.link_url,
                "is_resolution_proof": a.is_resolution_proof,
            })

    data = [await _serialize_ticket_row(db, r, role.dashboard_archetype, routing_map, att_map) for r in rows]
    # The rows are plain JSON values already; the converter of FastAPI would take as long as all queries together
    return JSONResponse({"data": data, "total": total, "page": page, "page_size": page_size})


@router.get("/tickets/sla-alerts")
async def get_sla_alerts(
    filters: TicketFilters = Depends(),
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Open tickets past their SLA time, longest overdue first. Always empty for clients."""
    filters.sla_breached = True
    stmt, role = await _build_filtered_ticket_stmt(db, user, filters)
    if role.dashboard_archetype == "client":
        return {"total": 0, "alerts": []}
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(Ticket.sla_due_at.asc()).limit(limit))).all()
    return {
        "total": total,
        "alerts": [
            {
                "id": str(t.id),
                "serial_no": t.serial_no,
                "ticket_number": t.ticket_number,
                "subject": t.subject,
                "severity": t.severity,
                "project": {"id": str(p.id), "code": p.code, "slug": p.slug, "name": p.name},
                "module_name": mod.name if mod else None,
                "status_name": ws.name,
                "action_owner_name": owner.name if owner else None,
                "sla": sla_service.serialize_timer(t, ws.is_closed),
            }
            for t, p, mod, _, ws, owner in rows
        ],
    }


@router.get("/tickets/survey-charts")
async def get_survey_charts(
    filters: TicketFilters = Depends(),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Live Survey Charts computed directly from the active filter selection."""
    stmt, role = await _build_filtered_ticket_stmt(db, user, filters)
    is_client = role.dashboard_archetype == "client"
    _, perms = await get_effective_role_and_permissions(db, user, filters.project_id)
    assert_any_permission(user, perms, "survey:view")

    async def count_by(column) -> List[tuple[Any, int]]:
        label = column.label("bucket")
        grouped = stmt.with_only_columns(label, func.count(Ticket.id)).group_by(label)
        return [(k, n) for k, n in (await db.execute(grouped)).all()]

    by_module = await count_by(_shown_module_name(is_client))
    by_severity = {**dict.fromkeys(SEVERITIES, 0), **dict(await count_by(Ticket.severity))}
    status_name = _shown_status_name(is_client).label("bucket")
    # In the order of the workflow. Several statuses can share a name, e.g. for clients
    by_status = await db.execute(
        stmt.with_only_columns(status_name, func.count(Ticket.id), func.min(WorkflowStatus.tone))
        .group_by(status_name)
        .order_by(func.min(WorkflowStatus.sort_order), status_name)
    )
    by_date = await count_by(func.date(Ticket.created_at))

    return {
        "total": sum(by_severity.values()),
        "by_module": [{"name": k, "count": v} for k, v in sorted(by_module, key=lambda x: -x[1])],
        "by_severity": [{"name": k, "count": v} for k, v in by_severity.items()],
        "by_status": [{"name": k, "count": v, "tone": tone} for k, v, tone in by_status],
        "by_date": [{"date": k.isoformat(), "count": v} for k, v in sorted(by_date)],
    }


@router.get(
    "/tickets/export.xlsx",
    dependencies=[Depends(user_rate_limit("export", lambda: settings.RATE_LIMIT_EXPORT_PER_MINUTE))],
)
async def export_tickets_excel(
    filters: TicketFilters = Depends(),
    sorting: TicketSorting = Depends(),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt, role = await _build_filtered_ticket_stmt(db, user, filters)
    _, perms = await get_effective_role_and_permissions(db, user, filters.project_id)
    assert_any_permission(user, perms, "export:excel")
    rows = (await db.execute(stmt.order_by(*sorting.clauses(role.dashboard_archetype == "client")).limit(settings.MAX_EXPORT_ROWS))).all()
    is_client = role.dashboard_archetype == "client"

    headers = [
        "Sl No", "Ticket #", "Project", "Module", "Category", "Severity",
        "Status", "Raised By", "Created At", "Deadline", "Subject", "Description",
    ]
    if is_client:  # the words clients see on the site
        headers = [CLIENT_FIELD_NAMES.get(name, name) for name in headers]
    else:
        headers.extend(["Action Owner", "Team Summary", "Remarks", "Blocked"])

    table: List[List[Any]] = [headers]
    for position, (t, p, mod, cat, st, owner) in enumerate(rows, start=1):
        row_vals: List[Any] = [
            # The serial number counts the tickets of all projects, which is not the business of a client
            position if is_client else t.serial_no,
            t.ticket_number,
            p.name,
            mod.name if mod and _visible(mod, is_client) else "",
            cat.name if cat and _visible(cat, is_client) else "",
            t.severity.upper(),
            st.client_label if is_client else st.name,
            t.raised_by_name,
            t.created_at.strftime("%Y-%m-%d %H:%M"),
            t.deadline_date.isoformat() if t.deadline_date else "",
            t.subject,
            t.original_description,
        ]
        if not is_client:
            row_vals.extend([
                owner.name if owner else "Unassigned",
                t.bs_translated_brief or "",
                t.remarks or "",
                "Yes" if t.is_blocked else "No",
            ])
        # Excel rejects cells above 32,767 characters
        table.append([spreadsheet_safe(v)[:32_767] if isinstance(v, str) else v for v in row_vals])

    def build_workbook() -> bytes:
        wb = openpyxl.Workbook(write_only=True)
        sheet = wb.create_sheet("Ticket Export")
        for line in table:
            sheet.append(line)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    content = await asyncio.to_thread(build_workbook)
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=opsdesk_ticket_export.xlsx"},
    )


def _assert_can_assign(user: User, perms: set[str], owner: User) -> None:
    if has_any(user, perms, "ticket:assign", "ticket:triage") or owner.id == user.id:
        return
    if "ticket:assign_juniors" in perms and owner.reports_to_id == user.id:
        return
    raise HTTPException(status_code=403, detail="You may only assign tickets to yourself or your direct reports")


@router.post("/tickets", status_code=status.HTTP_201_CREATED)
async def create_ticket(
    payload: TicketCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = (await db.execute(select(Project).where(Project.id == payload.project_id))).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    role, perms = await check_project_permission(db, user, proj)
    is_client = role.dashboard_archetype == "client"
    if is_client:
        assert_any_permission(user, perms, "ticket:create_client")
    else:
        assert_any_permission(user, perms, "ticket:create_internal", "ticket:create_client")
        if payload.bs_translated_brief:
            assert_any_permission(user, perms, "ticket:translate")
        if payload.action_owner_id:
            _assert_can_assign(user, perms, await validate_assignee(db, payload.action_owner_id, proj))
        if payload.assigned_team_id:
            assert_any_permission(user, perms, "ticket:triage", "ticket:assign")
            await validate_team(db, payload.assigned_team_id)
    if payload.sla_enabled:
        if is_client:
            raise HTTPException(status_code=403, detail="You do not have permission to set a time limit")
        assert_any_permission(user, perms, *sla_service.SET_TIMER_PERMISSIONS)

    # Enforce exclusive module & category belong to this project
    mod_obj: Optional[ProjectModule] = None
    if payload.module_id:
        mod_obj = (
            await db.execute(
                select(ProjectModule).where(ProjectModule.id == payload.module_id, ProjectModule.project_id == proj.id)
            )
        ).scalar_one_or_none()
        if not mod_obj:
            raise HTTPException(status_code=400, detail="Module does not belong to selected project")
        if mod_obj.status != "active":
            raise HTTPException(status_code=400, detail="Module is archived")
        if is_client and mod_obj.visibility == "internal_only":
            raise HTTPException(status_code=403, detail="This module is for staff only")

    if payload.category_id:
        cat_obj = (
            await db.execute(
                select(ProjectCategory).where(ProjectCategory.id == payload.category_id, ProjectCategory.project_id == proj.id)
            )
        ).scalar_one_or_none()
        if not cat_obj:
            raise HTTPException(status_code=400, detail="Category does not belong to selected project")
        if cat_obj.status != "active":
            raise HTTPException(status_code=400, detail="Category is archived")
        if is_client and cat_obj.visibility == "internal_only":
            raise HTTPException(status_code=403, detail="This category is for staff only")

    open_status = await find_initial_status(db, proj.id)
    if not open_status:
        raise HTTPException(status_code=500, detail="No active workflow statuses configured")

    # Determine default owner/team from module if not explicitly assigned
    action_owner_id = None if is_client else payload.action_owner_id
    assigned_team_id = None if is_client else payload.assigned_team_id
    if not action_owner_id and mod_obj and mod_obj.default_assignee_id:
        # The default may have left since it was configured; the ticket then stays unassigned
        action_owner_id = (
            await db.execute(select(User.id).where(User.id == mod_obj.default_assignee_id, staff_with_access(proj)))
        ).scalar_one_or_none()
    if not assigned_team_id and mod_obj and mod_obj.default_team_id:
        assigned_team_id = mod_obj.default_team_id

    ticket = Ticket(
        ticket_number=await generate_ticket_number(db, proj.code),
        ticket_token=generate_ticket_token(),
        project_id=proj.id,
        module_id=payload.module_id,
        category_id=payload.category_id,
        status_id=open_status.id,
        severity=payload.severity,
        source="client_portal" if is_client else (payload.source or f"{role.ticket_form_mode}_portal")[:32],
        raised_by_perspective=role.ticket_form_mode,
        subject=payload.subject.strip(),
        original_description=payload.original_description.strip(),
        bs_translated_brief=None if is_client else payload.bs_translated_brief,
        is_client_visible=is_client or (payload.is_client_visible and proj.space_type == "external"),
        deadline_date=None if is_client else payload.deadline_date,
        raised_by_id=user.id,
        raised_by_name=user.name,
        assigned_team_id=assigned_team_id,
        action_owner_id=action_owner_id,
        custom_fields={k: v for k, v in payload.custom_fields.items() if k != "reporter_email"},
    )
    if payload.sla_enabled:
        sla_service.start_timer(ticket, proj, payload.sla_minutes)
    db.add(ticket)
    await db.flush()

    await record_audit(
        db,
        actor=user,
        action="ticket.created",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        module_name=mod_obj.name if mod_obj else None,
        what_changed=f"Raised #{ticket.ticket_number} ({SEVERITIES[ticket.severity]}) in {proj.name}",
    )

    await email_dispatcher.notify_ticket_event(
        db,
        ticket=ticket,
        event_type="new_feedback",
        headline="New Ticket Registered",
        intro=f"{user.name} raised #{ticket.ticket_number} in {proj.name}: {ticket.subject}",
        extra_to=[user.email] if is_client else None,
    )

    await db.commit()
    await db.refresh(ticket)
    return {
        "status": "success",
        "ticket": {"id": str(ticket.id), "serial_no": None if is_client else ticket.serial_no, "ticket_number": ticket.ticket_number},
    }


def _may_delete_comment(user: User, perms: set[str], comment: TicketComment) -> bool:
    return comment.author_id == user.id or has_any(user, perms, "ticket:triage", "ticket:delete")


MAX_UPDATES = 20
COMMENT_ACTIONS = ("ticket.comment_added", "ticket.comment_deleted")


async def _staff_updates(db: AsyncSession, user: User, role: Role, visible, since: datetime.datetime) -> List[Dict[str, Any]]:
    """The newest change per ticket the person owns or raised, and late tickets of the teams they lead."""
    led_teams = select(Team.id).where(Team.lead_user_id == user.id, Team.is_active.is_(True))
    led_projects = select(ProjectTeam.project_id).where(ProjectTeam.team_id.in_(led_teams))
    where = [
        AuditLog.created_at > since,
        AuditLog.actor_id.is_distinct_from(user.id),
        or_(AuditLog.action.like("ticket.%"), AuditLog.action == "evidence.uploaded"),
        or_(
            Ticket.action_owner_id == user.id,
            Ticket.raised_by_id == user.id,
            and_(
                AuditLog.action == "ticket.overdue",
                or_(Ticket.assigned_team_id.in_(led_teams), Ticket.project_id.in_(led_projects)),
            ),
        ),
        Ticket.id.in_(visible.with_only_columns(Ticket.id)),
    ]
    if role.dashboard_archetype == "developer":  # same rule as readable_comments
        where.append(
            or_(AuditLog.action.not_in(COMMENT_ACTIONS), AuditLog.details_json["visibility"].astext.in_(["client_public", "dev_internal"]))
        )
    newest = (
        select(AuditLog.id)
        .join(Ticket, Ticket.id == AuditLog.ticket_id)
        .where(*where)
        .distinct(AuditLog.ticket_id)
        .order_by(AuditLog.ticket_id, AuditLog.seq.desc())
    )
    rows = await db.execute(
        select(AuditLog, Ticket, WorkflowStatus)
        .join(Ticket, Ticket.id == AuditLog.ticket_id)
        .join(WorkflowStatus, WorkflowStatus.id == Ticket.status_id)
        .where(AuditLog.id.in_(newest))
        .order_by(AuditLog.seq.desc())
        .limit(MAX_UPDATES)
    )
    return [
        {
            "id": str(t.id),
            "ticket_number": t.ticket_number,
            "subject": t.subject,
            "status": {"name": ws.name, "tone": ws.tone, "is_closed": ws.is_closed},
            "text": f"{log.actor_name}: {log.what_changed}",
            "updated_at": log.created_at.isoformat(),
        }
        for log, t, ws in rows.all()
    ]


@router.get("/tickets/updates")
async def list_client_updates(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """What others changed on somebody's tickets since they last marked the news as read."""
    since = user.updates_seen_at or user.created_at
    stmt, role = await _build_filtered_ticket_stmt(db, user, TicketFilters(**{f.name: None for f in fields(TicketFilters)}))
    if role.dashboard_archetype != "client":
        return {"data": await _staff_updates(db, user, role, stmt, since)}
    rows = (
        await db.execute(stmt.where(Ticket.client_updated_at > since).order_by(Ticket.client_updated_at.desc()).limit(MAX_UPDATES))
    ).all()
    replies: Dict[uuid.UUID, TicketComment] = {}
    if rows:
        comments = await db.execute(
            select(TicketComment)
            .where(
                TicketComment.ticket_id.in_([row[0].id for row in rows]),
                TicketComment.visibility == "client_public",
                TicketComment.author_id.is_distinct_from(user.id),
                TicketComment.created_at > since,
            )
            .order_by(TicketComment.created_at.asc())
        )
        replies = {c.ticket_id: c for c in comments.scalars()}  # the newest one wins
    return {
        "data": [
            {
                "id": str(t.id),
                "ticket_number": t.ticket_number,
                "subject": t.subject,
                "status": {"name": ws.client_label, "tone": ws.tone, "is_closed": ws.is_closed},
                "reply": {"author_name": replies[t.id].author_name, "content": replies[t.id].content} if t.id in replies else None,
                "client_status_note": t.client_status_note,
                "updated_at": t.client_updated_at.isoformat(),
            }
            for t, _, _, _, ws, _ in rows
        ]
    }


@router.post("/tickets/updates/seen")
async def mark_client_updates_seen(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    user.updates_seen_at = datetime.datetime.now(datetime.timezone.utc)
    await db.commit()
    return {"status": "success"}


# ---------------- Quick replies ----------------

async def _save_quick_reply(db: AsyncSession, user: User, reply: QuickReply, payload: QuickReplyPayload, action: str):
    title = payload.title.strip()
    taken = select(QuickReply.id).where(func.lower(QuickReply.title) == title.lower())
    if reply.id:
        taken = taken.where(QuickReply.id != reply.id)
    if (await db.execute(taken)).first():
        raise HTTPException(status_code=400, detail=f"There is already a quick reply named '{title}'")
    reply.title, reply.content = title, payload.content.strip()
    db.add(reply)
    await db.flush()
    await record_audit(
        db, actor=user, action=f"quick_reply.{action}", entity_type="quick_reply", entity_id=str(reply.id),
        what_changed=f"{action.capitalize()} quick reply '{title}'",
    )
    await db.commit()
    return {"status": "success", "id": str(reply.id)}


async def _get_quick_reply(db: AsyncSession, reply_id: uuid.UUID) -> QuickReply:
    reply = await db.get(QuickReply, reply_id)
    if not reply:
        raise HTTPException(status_code=404, detail="Quick reply not found")
    return reply


@router.get("/quick-replies")
async def list_quick_replies(
    _: User = Depends(require_permission("ticket:publish_client_update")), db: AsyncSession = Depends(get_db)
):
    rows = (await db.execute(select(QuickReply).order_by(QuickReply.title))).scalars().all()
    return {"data": [{"id": str(r.id), "title": r.title, "content": r.content} for r in rows]}


@router.post("/quick-replies", status_code=status.HTTP_201_CREATED)
async def create_quick_reply(
    payload: QuickReplyPayload,
    user: User = Depends(require_permission("ticket:publish_client_update")),
    db: AsyncSession = Depends(get_db),
):
    return await _save_quick_reply(db, user, QuickReply(), payload, "created")


@router.put("/quick-replies/{reply_id}")
async def update_quick_reply(
    reply_id: uuid.UUID,
    payload: QuickReplyPayload,
    user: User = Depends(require_permission("ticket:publish_client_update")),
    db: AsyncSession = Depends(get_db),
):
    return await _save_quick_reply(db, user, await _get_quick_reply(db, reply_id), payload, "updated")


@router.delete("/quick-replies/{reply_id}")
async def delete_quick_reply(
    reply_id: uuid.UUID,
    user: User = Depends(require_permission("ticket:publish_client_update")),
    db: AsyncSession = Depends(get_db),
):
    reply = await _get_quick_reply(db, reply_id)
    await record_audit(
        db, actor=user, action="quick_reply.deleted", entity_type="quick_reply", entity_id=str(reply.id),
        what_changed=f"Deleted quick reply '{reply.title}'",
    )
    await db.delete(reply)
    await db.commit()
    return {"status": "success"}


@router.get("/tickets/{ticket_id}")
async def get_ticket_detail(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(Ticket, Project, ProjectModule, ProjectCategory, WorkflowStatus, User)
            .join(Project, Ticket.project_id == Project.id)
            .outerjoin(ProjectModule, Ticket.module_id == ProjectModule.id)
            .outerjoin(ProjectCategory, Ticket.category_id == ProjectCategory.id)
            .join(WorkflowStatus, Ticket.status_id == WorkflowStatus.id)
            .outerjoin(User, Ticket.action_owner_id == User.id)
            .where(Ticket.id == ticket_id, Ticket.is_deleted.is_(False))
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Ticket not found")

    t, p, *_ = row
    role, perms = await check_project_permission(db, user, p)
    if role.dashboard_archetype == "client" and not t.is_client_visible:
        raise HTTPException(status_code=403, detail="This ticket is for staff only")

    rules = (
        await db.execute(select(EmailRoutingRule).where(EmailRoutingRule.project_id == p.id, EmailRoutingRule.is_active.is_(True)))
    ).scalars().all()
    routing_map = {(r.project_id, r.module_id): r for r in rules}
    atts = (await db.execute(select(Attachment).where(Attachment.ticket_id == t.id))).scalars().all()
    att_map = {
        t.id: [
            {
                "id": str(a.id),
                "file_name": a.file_name,
                "mime_type": a.mime_type,
                "size_bytes": a.size_bytes,
                "scan_verdict": a.scan_verdict,
                "link_url": a.link_url,
                "is_resolution_proof": a.is_resolution_proof,
            }
            for a in atts
        ]
    }
    data = await _serialize_ticket_row(db, row, role.dashboard_archetype, routing_map, att_map)

    c_stmt = (
        select(TicketComment)
        .where(TicketComment.ticket_id == t.id, readable_comments(user, role))
        .order_by(TicketComment.created_at.asc())
    )
    comments = (await db.execute(c_stmt)).scalars().all()
    data["comments"] = [
        {
            "id": str(c.id),
            "author_name": c.author_name,
            "author_role_label": c.author_role_label,
            "visibility": c.visibility,
            "visibility_label": COMMENT_VISIBILITIES.get(c.visibility, c.visibility),
            "content": c.content,
            "is_clarification_request": c.is_clarification_request,
            "created_at": c.created_at.isoformat(),
            "can_delete": _may_delete_comment(user, perms, c),
        }
        for c in comments
    ]

    if role.dashboard_archetype != "client":
        mn_rows = (
            await db.execute(
                select(MeetingNote)
                .join(MeetingNoteTicket, MeetingNoteTicket.meeting_note_id == MeetingNote.id)
                .where(MeetingNoteTicket.ticket_id == t.id)
            )
        ).scalars().all()
        data["meeting_notes"] = [
            {"id": str(m.id), "title": m.title, "meeting_date": m.meeting_date.isoformat(), "summary": m.summary}
            for m in mn_rows
        ]
    else:
        data["meeting_notes"] = []

    return {"ticket": data}


def _in_words(value: Any) -> str:
    """A stored value as the activity log shows it."""
    if isinstance(value, bool):
        return "yes" if value else "no"
    return SEVERITIES.get(value, str(value)) if value is not None else "none"


# Fields a caller may empty by sending an explicit null
CLEARABLE_FIELDS = {"module_id", "category_id", "deadline_date", "assigned_team_id", "action_owner_id"}


async def _apply_ticket_changes(
    db: AsyncSession,
    user: User,
    perms: set[str],
    ticket: Ticket,
    proj: Project,
    values: Dict[str, Any],
) -> List[str]:
    """
    Validates and applies field changes, audits them and queues notifications. Only values that
    differ from the ticket are checked, because the UI submits the whole form on every save.
    """
    if isinstance(values.get("subject"), str):
        values["subject"] = values["subject"].strip()
    timer_enabled, timer_minutes = values.pop("sla_enabled", None), values.pop("sla_minutes", None)
    changed: Dict[str, Any] = {}
    for key, value in values.items():
        current = getattr(ticket, key)
        if value == current or (value is None and key not in CLEARABLE_FIELDS) or (value == "" and current is None):
            continue
        changed[key] = value
    if not changed and timer_enabled is None and timer_minutes is None:
        return []

    for key in changed:
        if key != "action_owner_id":
            assert_any_permission(user, perms, *FIELD_PERMISSIONS[key])

    if changed.keys() & {"is_blocked", "blocker_reason"} and changed.get("is_blocked", ticket.is_blocked):
        if not (changed.get("blocker_reason", ticket.blocker_reason) or "").strip():
            raise HTTPException(status_code=422, detail="Please write what blocks this ticket")

    changes: List[str] = []
    old_status = (await db.execute(select(WorkflowStatus).where(WorkflowStatus.id == ticket.status_id))).scalar_one()
    new_status: Optional[WorkflowStatus] = None

    for key, model, label in (("module_id", ProjectModule, "module"), ("category_id", ProjectCategory, "category")):
        if changed.get(key):
            found = (
                await db.execute(select(model).where(model.id == changed[key], model.project_id == proj.id))
            ).scalar_one_or_none()
            if not found:
                raise HTTPException(status_code=400, detail=f"{label.title()} does not belong to ticket project")
            changes.append(f"{label} -> {found.name}")

    if "action_owner_id" in changed:
        if changed["action_owner_id"]:
            _assert_can_assign(user, perms, await validate_assignee(db, changed["action_owner_id"], proj))
        else:
            assert_any_permission(user, perms, "ticket:assign", "ticket:triage")
        changes.append("reassigned action owner")
    if changed.get("assigned_team_id"):
        await validate_team(db, changed["assigned_team_id"])

    if changed.get("status_id"):
        new_status = (
            await db.execute(
                select(WorkflowStatus).where(
                    WorkflowStatus.id == changed["status_id"],
                    WorkflowStatus.status == "active",
                    or_(WorkflowStatus.project_id == proj.id, WorkflowStatus.project_id.is_(None)),
                )
            )
        ).scalar_one_or_none()
        if not new_status:
            raise HTTPException(status_code=404, detail="Target status not found")
        if new_status.requires_remarks and not changed.get("remarks", ticket.remarks):
            raise HTTPException(status_code=422, detail=f"Status '{new_status.name}' requires remarks before saving")
        if new_status.requires_deadline and not changed.get("deadline_date", ticket.deadline_date):
            raise HTTPException(
                status_code=422, detail=f"Status '{new_status.name}' requires a deadline date before saving"
            )
        now = datetime.datetime.now(datetime.timezone.utc)
        if old_status.is_aging and not old_status.is_closed:
            ticket.aging_minutes += max(0, int((now - ticket.status_changed_at).total_seconds() // 60))
        ticket.status_changed_at = now
        ticket.reopened_by_client = False
        if old_status.client_label != new_status.client_label:
            ticket.client_updated_at = now
        changes.append(f"status: {old_status.name} -> {new_status.name}")

    for key in ("severity", "is_blocked", "is_client_visible", "deadline_date"):
        if key in changed:
            changes.append(f"{TICKET_FIELD_LABELS[key]}: {_in_words(getattr(ticket, key))} -> {_in_words(changed[key])}")
    for key in ("subject", "bs_translated_brief", "remarks", "client_status_note", "blocker_reason", "assigned_team_id"):
        if key in changed:
            changes.append(f"updated {TICKET_FIELD_LABELS[key]}")
    for key in ("module_id", "category_id"):
        if key in changed and changed[key] is None:
            changes.append(f"cleared {TICKET_FIELD_LABELS[key]}")

    if changed.get("client_status_note"):
        ticket.client_updated_at = datetime.datetime.now(datetime.timezone.utc)

    for key, value in changed.items():
        setattr(ticket, key, value)

    is_closed = (new_status or old_status).is_closed
    sla_service.record_status_change(ticket, old_status.is_closed, is_closed)
    if timer_enabled is False:
        if sla_service.clear_timer(ticket):
            assert_any_permission(user, perms, *sla_service.SET_TIMER_PERMISSIONS)
            changes.append("removed the SLA timer")
    elif timer_enabled or timer_minutes:
        if sla_service.start_timer(ticket, proj, timer_minutes):
            assert_any_permission(user, perms, *sla_service.SET_TIMER_PERMISSIONS)
            if is_closed:
                raise HTTPException(status_code=422, detail="A closed ticket cannot get a new time limit")
            changes.append(f"SLA timer: {ticket.sla_minutes} minutes from now")
    if not changes:
        return []

    await record_audit(
        db,
        actor=user,
        action="ticket.updated",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Updated #{ticket.ticket_number}: {', '.join(changes)}",
    )
    if new_status:
        await email_dispatcher.notify_ticket_event(
            db,
            ticket=ticket,
            event_type="status_change",
            headline=f"Status Updated: {new_status.name}",
            intro=f"#{ticket.ticket_number} moved from '{old_status.name}' to '{new_status.name}' by {user.name}.",
        )
    if changed.get("action_owner_id"):
        await email_dispatcher.notify_ticket_event(
            db,
            ticket=ticket,
            event_type="assignment",
            headline="Ticket Assigned",
            intro=f"#{ticket.ticket_number} has been assigned in {proj.name}.",
        )
    return changes


async def _load_ticket_for_triage(db: AsyncSession, user: User, ticket_id: uuid.UUID):
    ticket, proj, role, perms = await load_ticket_for_user(db, user, ticket_id)
    if role.dashboard_archetype == "client":
        raise HTTPException(status_code=403, detail="Clients cannot change these ticket details")
    return ticket, proj, perms


@router.patch("/tickets/{ticket_id}")
async def update_ticket(
    ticket_id: uuid.UUID,
    payload: TicketUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ticket, proj, perms = await _load_ticket_for_triage(db, user, ticket_id)
    await _apply_ticket_changes(db, user, perms, ticket, proj, payload.model_dump(exclude_unset=True))
    await db.commit()
    return {"status": "success"}


@router.post("/tickets/bulk-update")
async def bulk_update_tickets(
    payload: BulkTicketUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """All-or-nothing: each ticket passes the same checks as a single update before anything is saved."""
    values = payload.model_dump(exclude_none=True, exclude={"ticket_ids"})
    updated = 0
    # Sorted ids give concurrent bulk edits a consistent row-lock order
    for ticket_id in sorted(set(payload.ticket_ids)):
        ticket, proj, perms = await _load_ticket_for_triage(db, user, ticket_id)
        if await _apply_ticket_changes(db, user, perms, ticket, proj, dict(values)):
            updated += 1
    await db.commit()
    return {"status": "success", "updated_count": updated}


@router.delete("/tickets/{ticket_id}")
async def soft_delete_ticket(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ticket, proj, _, _ = await load_ticket_for_user(db, user, ticket_id, "ticket:delete")

    ticket.is_deleted = True
    ticket.deleted_at = datetime.datetime.now(datetime.timezone.utc)
    ticket.deleted_by_id = user.id

    await record_audit(
        db,
        actor=user,
        action="ticket.deleted",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Deleted #{ticket.ticket_number} ({ticket.subject})",
        details={"recoverable": True, "ticket_number": ticket.ticket_number, "subject": ticket.subject},
    )
    await db.commit()
    return {"status": "success", "recoverable": True}


@router.post("/tickets/{ticket_id}/reopen")
async def reopen_ticket(
    ticket_id: uuid.UUID,
    payload: ReopenPayload,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Lets whoever may write to the client on a closed ticket open it again. The reason becomes a comment."""
    ticket, proj, role, perms = await load_ticket_for_user(db, user, ticket_id)
    assert_any_permission(user, perms, "ticket:comment_client")
    await lock_audit(db)
    await db.refresh(ticket, with_for_update=True)  # two people may click at the same time
    old_status = (await db.execute(select(WorkflowStatus).where(WorkflowStatus.id == ticket.status_id))).scalar_one()
    if not old_status.is_closed:
        raise HTTPException(status_code=409, detail="This ticket is already open")
    new_status = await find_initial_status(db, proj.id)
    if not new_status:
        raise HTTPException(status_code=500, detail="No active workflow statuses configured")

    ticket.status_id = new_status.id
    ticket.status_changed_at = datetime.datetime.now(datetime.timezone.utc)
    ticket.reopened_by_client = role.dashboard_archetype == "client"
    if not ticket.reopened_by_client:
        ticket.client_updated_at = ticket.status_changed_at
    sla_service.record_status_change(ticket, True, False)
    db.add(
        TicketComment(
            ticket_id=ticket.id,
            author_id=user.id,
            author_name=user.name,
            author_role_label=role.name,
            visibility="client_public",
            content=payload.reason.strip(),
        )
    )
    await record_audit(
        db,
        actor=user,
        action="ticket.reopened",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Reopened #{ticket.ticket_number}: {old_status.name} -> {new_status.name}",
    )
    await email_dispatcher.notify_ticket_event(
        db,
        ticket=ticket,
        event_type="status_change",
        headline="Ticket Reopened",
        intro=f"#{ticket.ticket_number} was reopened by {user.name}.",
    )
    await db.commit()
    return {"status": "success"}


@router.post("/tickets/{ticket_id}/confirm")
async def confirm_ticket(
    ticket_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The client says that the work is fine, so the ticket moves on without waiting for the automatic change."""
    ticket, proj, role, perms = await load_ticket_for_user(db, user, ticket_id)
    if role.dashboard_archetype != "client":
        raise HTTPException(status_code=403, detail="Only the client can confirm this")
    assert_any_permission(user, perms, "ticket:comment_client")
    await lock_audit(db)
    await db.refresh(ticket, with_for_update=True)
    old_status = (await db.execute(select(WorkflowStatus).where(WorkflowStatus.id == ticket.status_id))).scalar_one()
    new_status = await find_next_status(db, old_status) if old_status.is_closed else None
    if not new_status:
        raise HTTPException(status_code=409, detail="There is nothing to confirm on this ticket")

    ticket.status_id = new_status.id
    ticket.status_changed_at = datetime.datetime.now(datetime.timezone.utc)
    sla_service.record_status_change(ticket, True, new_status.is_closed)
    await record_audit(
        db,
        actor=user,
        action="ticket.confirmed",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Confirmed that #{ticket.ticket_number} is solved: {old_status.name} -> {new_status.name}",
    )
    await email_dispatcher.notify_ticket_event(
        db,
        ticket=ticket,
        event_type="status_change",
        headline="Solution Confirmed",
        intro=f"{user.name} confirmed that #{ticket.ticket_number} is solved.",
    )
    await db.commit()
    return {"status": "success"}


@router.post("/tickets/{ticket_id}/ask-client")
async def ask_client(
    ticket_id: uuid.UUID,
    payload: ClientQuestionPayload,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Sends a question to the client and sets the status that waits for the answer, in one step."""
    ticket, proj, role, perms = await load_ticket_for_user(db, user, ticket_id)
    if role.dashboard_archetype == "client":
        raise HTTPException(status_code=403, detail="Only staff can ask the client")
    assert_any_permission(user, perms, "ticket:comment_client")
    assert_any_permission(user, perms, *FIELD_PERMISSIONS["status_id"])
    if proj.space_type != "external" or not ticket.is_client_visible:
        raise HTTPException(status_code=409, detail="The client cannot see this ticket")
    waiting = await find_waiting_status(db, proj.id)
    if not waiting:
        raise HTTPException(status_code=409, detail="There is no open status that waits for the client")
    await lock_audit(db)
    await db.refresh(ticket, with_for_update=True)

    values: Dict[str, Any] = {"status_id": waiting.id}
    if waiting.requires_remarks and not ticket.remarks:
        values["remarks"] = payload.question
    await _apply_ticket_changes(db, user, perms, ticket, proj, values)
    ticket.client_updated_at = datetime.datetime.now(datetime.timezone.utc)
    db.add(
        TicketComment(
            ticket_id=ticket.id,
            author_id=user.id,
            author_name=user.name,
            author_role_label=role.name,
            visibility="client_public",
            content=payload.question,
            is_clarification_request=True,
        )
    )
    await record_audit(
        db,
        actor=user,
        action="ticket.client_asked",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Asked the client a question on #{ticket.ticket_number}",
    )
    await email_dispatcher.notify_client_message(db, ticket=ticket, author=user, message=payload.question)
    await db.commit()
    return {"status": "success"}


@router.post("/tickets/{ticket_id}/comments", status_code=status.HTTP_201_CREATED)
async def add_ticket_comment(
    ticket_id: uuid.UUID,
    payload: CommentCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ticket, proj, role, perms = await load_ticket_for_user(db, user, ticket_id)

    vis = "client_public" if role.dashboard_archetype == "client" else payload.visibility
    assert_any_permission(
        user, perms, "ticket:comment_client" if vis == "client_public" else "ticket:comment_internal"
    )
    if vis not in writable_visibilities(role, perms, all_permissions=True):
        raise HTTPException(status_code=403, detail="Only the support team can write this kind of comment")
    comment = TicketComment(
        ticket_id=ticket.id,
        author_id=user.id,
        author_name=user.name,
        author_role_label=role.name,
        visibility=vis,
        content=payload.content.strip(),
        is_clarification_request=payload.is_clarification_request,
    )
    db.add(comment)
    if vis == "client_public" and role.dashboard_archetype != "client":
        ticket.client_updated_at = datetime.datetime.now(datetime.timezone.utc)

    await record_audit(
        db,
        actor=user,
        action="ticket.comment_added",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Added a comment ({COMMENT_VISIBILITIES[vis]}) on #{ticket.ticket_number}",
        details={"visibility": vis},
    )
    if vis == "client_public" and role.dashboard_archetype != "client":
        await email_dispatcher.notify_client_message(db, ticket=ticket, author=user, message=comment.content)
    await db.commit()
    return {"status": "success", "comment_id": str(comment.id)}


@router.delete("/tickets/{ticket_id}/comments/{comment_id}")
async def delete_ticket_comment(
    ticket_id: uuid.UUID,
    comment_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    ticket, proj, role, perms = await load_ticket_for_user(db, user, ticket_id)
    stmt = select(TicketComment).where(
        TicketComment.id == comment_id, TicketComment.ticket_id == ticket.id, readable_comments(user, role)
    )
    comment = (await db.execute(stmt)).scalar_one_or_none()
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    if not _may_delete_comment(user, perms, comment):
        raise HTTPException(status_code=403, detail="You can only delete your own comments")
    await record_audit(
        db,
        actor=user,
        action="ticket.comment_deleted",
        entity_type="ticket",
        entity_id=str(ticket.id),
        project_id=proj.id,
        ticket_id=ticket.id,
        ticket_serial_no=ticket.serial_no,
        what_changed=f"Deleted a comment ({COMMENT_VISIBILITIES.get(comment.visibility, comment.visibility)}) by {comment.author_name} on #{ticket.ticket_number}",
        details={"visibility": comment.visibility},
    )
    await db.execute(delete(TicketComment).where(TicketComment.id == comment.id))
    await db.commit()
    return {"status": "success"}


# ---------------- Meeting Notes ----------------

@router.get("/projects/{project_id}/meeting-notes")
async def list_meeting_notes(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    role, _ = await check_project_permission(db, user, proj)
    if role.dashboard_archetype == "client":
        raise HTTPException(status_code=403, detail="Only staff can see meeting notes")

    notes = (
        await db.execute(
            select(MeetingNote).where(MeetingNote.project_id == proj.id).order_by(desc(MeetingNote.meeting_date))
        )
    ).scalars().all()
    links = (
        await db.execute(
            select(MeetingNoteTicket.meeting_note_id, Ticket.id, Ticket.ticket_number, Ticket.serial_no)
            .join(Ticket, Ticket.id == MeetingNoteTicket.ticket_id)
            .where(Ticket.project_id == proj.id, Ticket.is_deleted.is_(False))
        )
    ).all()
    link_map: Dict[uuid.UUID, List[Dict[str, Any]]] = {}
    for mid, tid, tnum, sno in links:
        link_map.setdefault(mid, []).append({"id": str(tid), "ticket_number": tnum, "serial_no": sno})

    return {
        "data": [
            {
                "id": str(n.id),
                "title": n.title,
                "meeting_date": n.meeting_date.isoformat(),
                "attendees": n.attendees,
                "summary": n.summary,
                "action_items": n.action_items,
                "linked_tickets": link_map.get(n.id, []),
            }
            for n in notes
        ]
    }


@router.post("/projects/{project_id}/meeting-notes", status_code=status.HTTP_201_CREATED)
async def create_meeting_note(
    project_id: uuid.UUID,
    payload: MeetingNoteCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = (await db.execute(select(Project).where(Project.id == project_id))).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    await check_project_permission(db, user, proj, "meeting:manage")

    mn = MeetingNote(
        project_id=proj.id,
        title=payload.title.strip(),
        meeting_date=payload.meeting_date or datetime.datetime.now(datetime.timezone.utc),
        attendees=payload.attendees,
        summary=payload.summary.strip(),
        action_items=payload.action_items,
        created_by_id=user.id,
    )
    db.add(mn)
    await db.flush()
    linked_ids = set(payload.ticket_ids)
    if linked_ids:
        valid = (
            await db.execute(
                select(func.count(Ticket.id)).where(
                    Ticket.id.in_(linked_ids), Ticket.project_id == proj.id, Ticket.is_deleted.is_(False)
                )
            )
        ).scalar_one()
        if valid != len(linked_ids):
            raise HTTPException(status_code=400, detail="Linked tickets must belong to this project")
    for tid in linked_ids:
        db.add(MeetingNoteTicket(meeting_note_id=mn.id, ticket_id=tid))

    await record_audit(
        db,
        actor=user,
        action="meeting_note.created",
        entity_type="meeting_note",
        entity_id=str(mn.id),
        project_id=proj.id,
        what_changed=f"Logged meeting note '{mn.title}' linked to {len(payload.ticket_ids)} tickets",
    )
    await db.commit()
    return {"status": "success", "meeting_note_id": str(mn.id)}


@router.delete("/projects/{project_id}/meeting-notes/{note_id}")
async def delete_meeting_note(
    project_id: uuid.UUID,
    note_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await db.get(Project, project_id)
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    await check_project_permission(db, user, proj, "meeting:manage")
    note = (
        await db.execute(select(MeetingNote).where(MeetingNote.id == note_id, MeetingNote.project_id == proj.id))
    ).scalar_one_or_none()
    if not note:
        raise HTTPException(status_code=404, detail="Meeting note not found")
    await record_audit(
        db,
        actor=user,
        action="meeting_note.deleted",
        entity_type="meeting_note",
        entity_id=str(note.id),
        project_id=proj.id,
        what_changed=f"Deleted meeting note '{note.title}'",
    )
    await db.execute(delete(MeetingNote).where(MeetingNote.id == note.id))
    await db.commit()
    return {"status": "success"}
