from __future__ import annotations
import asyncio
import logging
import os
import uuid
from typing import Any, Dict, Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import (
    assert_can_grant,
    assert_hierarchy_authority,
    check_project_permission,
    get_accessible_projects_query,
    get_current_user,
    get_effective_role_and_permissions,
    has_any,
    require_permission,
    staff_with_access,
    validate_assignee,
    validate_team,
)
from app.core.options import PROJECT_STATUSES, SEVERITIES, SPACE_TYPES, STATUS_TONES, TAXONOMY_VISIBILITIES, field_names, one_of
from app.core.sanitizer import Trimmed
from app.db.session import get_db
from app.models import (
    Attachment,
    MeetingNote,
    Project,
    ProjectCategory,
    ProjectMembership,
    ProjectModule,
    ProjectTeam,
    Role,
    SourceMailbox,
    Team,
    TeamMembership,
    Ticket,
    User,
    WorkflowStatus,
)
from app.models.project import slugify_project_name
from app.modules.evidence_vault.storage import vault_path
from app.services import sla_service
from app.services.audit_service import record_audit
from app.services.project_flag_service import sync_project_flag_sequence, sync_project_flags
from app.services.ticket_service import FIELD_PERMISSIONS, find_waiting_status, needs_review, writable_visibilities

logger = logging.getLogger("opsdesk.projects")

router = APIRouter(tags=["Spaces, Projects, Taxonomies & Statuses"])


MAX_PROJECT_FLAG = 999_999
# Compared for the activity log when a project is saved
PROJECT_FIELDS = ("name", "client_org_name", "description", "status", "health_summary", "project_flag", "custom_settings")


class ProjectCreate(BaseModel):
    code: Trimmed = Field(..., min_length=2, max_length=20, pattern=r"^\s*[A-Za-z0-9][A-Za-z0-9_-]*\s*$")
    name: Trimmed = Field(..., min_length=2, max_length=140)
    space_type: str = Field("external", pattern=one_of(SPACE_TYPES))
    client_org_name: Optional[str] = Field(None, max_length=140)
    description: Optional[str] = None
    health_summary: Optional[str] = None
    project_flag: Optional[int] = Field(None, ge=1, le=MAX_PROJECT_FLAG)  # default: the next free number
    team_ids: List[uuid.UUID] = Field(default_factory=list)
    initial_modules: List[str] = Field(default_factory=list)
    initial_categories: List[str] = Field(default_factory=list)
    sla_minutes: Optional[Dict[str, Optional[int]]] = None  # per severity


class ProjectUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=140)
    client_org_name: Optional[str] = Field(None, max_length=140)
    description: Optional[str] = None
    status: Optional[str] = Field(None, pattern=one_of(PROJECT_STATUSES))
    health_summary: Optional[str] = None
    project_flag: Optional[int] = Field(None, ge=1, le=MAX_PROJECT_FLAG)
    custom_settings: Optional[Dict[str, Any]] = None
    sla_minutes: Optional[Dict[str, Optional[int]]] = None  # per severity; null removes a timer


class AssignMemberPayload(BaseModel):
    user_id: uuid.UUID
    project_role_id: Optional[uuid.UUID] = None


class AssignTeamPayload(BaseModel):
    team_id: uuid.UUID


class ModuleCreate(BaseModel):
    name: Trimmed = Field(..., min_length=2, max_length=120)
    description: Optional[str] = None
    visibility: str = Field("all", pattern=one_of(TAXONOMY_VISIBILITIES))
    default_team_id: Optional[uuid.UUID] = None
    default_assignee_id: Optional[uuid.UUID] = None
    # Asks for one more required detail on tickets of this module, e.g. "Affected office"
    detail_label: Optional[str] = Field(None, max_length=80)
    sort_order: int = 1


class ModuleUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=120)
    description: Optional[str] = None
    visibility: Optional[str] = Field(None, pattern=one_of(TAXONOMY_VISIBILITIES))
    default_team_id: Optional[uuid.UUID] = None
    default_assignee_id: Optional[uuid.UUID] = None
    detail_label: Optional[str] = Field(None, max_length=80)
    sort_order: Optional[int] = None
    status: Optional[str] = Field(None, pattern="^(active|archived)$")


class CategoryCreate(BaseModel):
    name: Trimmed = Field(..., min_length=2, max_length=120)
    description: Optional[str] = None
    visibility: str = Field("all", pattern=one_of(TAXONOMY_VISIBILITIES))
    default_severity: str = Field("medium", pattern=one_of(SEVERITIES))
    sort_order: int = 1


class CategoryUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=120)
    description: Optional[str] = None
    visibility: Optional[str] = Field(None, pattern=one_of(TAXONOMY_VISIBILITIES))
    default_severity: Optional[str] = Field(None, pattern=one_of(SEVERITIES))
    sort_order: Optional[int] = None
    status: Optional[str] = Field(None, pattern="^(active|archived)$")


class StatusCreate(BaseModel):
    project_id: Optional[uuid.UUID] = None
    name: Trimmed = Field(..., min_length=2, max_length=80)
    description: Optional[str] = None
    client_label: Trimmed = Field("In Progress", min_length=1, max_length=80)
    tone: str = Field("info", pattern=one_of(STATUS_TONES))
    is_closed: bool = False
    is_aging: bool = True
    requires_deadline: bool = False
    requires_remarks: bool = False
    applies_to_feedback: bool = True
    auto_close_hours: Optional[int] = Field(None, ge=1, le=720)
    auto_target_status_name: Optional[str] = Field(None, max_length=80)
    sort_order: int = 10


class StatusUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=80)
    description: Optional[str] = None
    client_label: Optional[Trimmed] = Field(None, min_length=1, max_length=80)
    tone: Optional[str] = Field(None, pattern=one_of(STATUS_TONES))
    is_closed: Optional[bool] = None
    is_aging: Optional[bool] = None
    requires_deadline: Optional[bool] = None
    requires_remarks: Optional[bool] = None
    applies_to_feedback: Optional[bool] = None
    auto_close_hours: Optional[int] = Field(None, ge=1, le=720)
    auto_target_status_name: Optional[str] = Field(None, max_length=80)
    sort_order: Optional[int] = None
    status: Optional[str] = Field(None, pattern="^(active|archived)$")


def _unique_names(names: List[str]) -> List[str]:
    """The first spelling wins: "Login" and "login" are one name."""
    unique: Dict[str, str] = {}
    for name in names:
        if name.strip():
            unique.setdefault(name.strip()[:120].lower(), name.strip()[:120])
    return list(unique.values())


async def _ensure_unique_taxonomy_name(
    db: AsyncSession, model: Any, label: str, project_id: uuid.UUID, name: str, ignore_id: Optional[uuid.UUID] = None
) -> None:
    stmt = select(model.id).where(model.project_id == project_id, func.lower(model.name) == name.strip().lower())
    if ignore_id:
        stmt = stmt.where(model.id != ignore_id)
    if (await db.execute(stmt.limit(1))).first():
        raise HTTPException(status_code=400, detail=f"{label} '{name.strip()}' already exists in this project")


async def _get_project_or_404(db: AsyncSession, project_id: uuid.UUID) -> Project:
    res = await db.execute(select(Project).where(Project.id == project_id))
    proj = res.scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    return proj


RECENT_MEETINGS = 5


async def _get_project_by_ref(db: AsyncSession, project_ref: str) -> Project:
    """Finds a project by its ID or by the slug used in page addresses."""
    try:
        condition = Project.id == uuid.UUID(project_ref)
    except ValueError:
        condition = Project.slug == project_ref.strip().lower()
    proj = (await db.execute(select(Project).where(condition))).scalar_one_or_none()
    if not proj:
        raise HTTPException(status_code=404, detail="Project not found")
    return proj


async def _unique_slug(db: AsyncSession, name: str, project_id: Optional[uuid.UUID] = None) -> str:
    base = slugify_project_name(name)
    taken = set(
        (
            await db.execute(
                select(Project.slug).where(
                    Project.slug.startswith(base, autoescape=True), Project.id.is_distinct_from(project_id)
                )
            )
        ).scalars()
    )
    slug, number = base, 1
    while slug in taken:
        number += 1
        slug = f"{base}-{number}"
    return slug


async def _ticket_stats(
    db: AsyncSession, project_ids: List[uuid.UUID], is_client: bool = False
) -> Dict[uuid.UUID, Dict[str, int]]:
    """Ticket counts per project. Clients only count what they can see, and never learn about blockers."""
    is_open = WorkflowStatus.is_closed.is_(False)
    untranslated = is_open & needs_review()
    stmt = (
        select(
            Ticket.project_id,
            func.count(Ticket.id),
            func.count(case((is_open, 1))),
            func.count(case((is_open & Ticket.is_blocked.is_(True), 1))),
            func.count(case((untranslated, 1))),
            func.count(case((sla_service.is_breached(), 1))),
        )
        .join(WorkflowStatus, Ticket.status_id == WorkflowStatus.id)
        .where(Ticket.project_id.in_(project_ids), Ticket.is_deleted.is_(False))
        .group_by(Ticket.project_id)
    )
    if is_client:
        stmt = stmt.where(Ticket.is_client_visible.is_(True))
    empty = {"total": 0, "open": 0, "closed": 0, "blocked": 0, "needs_translation": 0, "sla_breached": 0}
    stats = {pid: dict(empty) for pid in project_ids}
    for pid, total, open_count, blocked, needs_translation, sla_breached in (await db.execute(stmt)).all():
        stats[pid] = {
            "total": total,
            "open": open_count,
            "closed": total - open_count,
            "blocked": 0 if is_client else blocked,
            "needs_translation": 0 if is_client else needs_translation,
            "sla_breached": 0 if is_client else sla_breached,
        }
    return stats


async def _project_teams(db: AsyncSession, project_ids: List[uuid.UUID]) -> Dict[uuid.UUID, List[Dict[str, str]]]:
    teams: Dict[uuid.UUID, List[Dict[str, str]]] = {pid: [] for pid in project_ids}
    rows = await db.execute(
        select(ProjectTeam.project_id, Team.id, Team.name, Team.team_type)
        .join(Team, Team.id == ProjectTeam.team_id)
        .where(ProjectTeam.project_id.in_(project_ids))
        .order_by(Team.name.asc())
    )
    for pid, tid, name, team_type in rows.all():
        teams[pid].append({"id": str(tid), "name": name, "team_type": team_type})
    return teams


async def _assert_flag_is_free(db: AsyncSession, flag: int) -> None:
    if (await db.execute(select(Project.id).where(Project.project_flag == flag))).first():
        raise HTTPException(status_code=400, detail=f"Project flag {flag} is already in use")


def _serialize_project(
    p: Project, is_client: bool, stats: Dict[str, int], teams: List[Dict[str, str]]
) -> Dict[str, Any]:
    return {
        "id": str(p.id),
        "project_flag": None if is_client else p.project_flag,
        "code": p.code,
        "slug": p.slug,
        "name": p.name,
        "space_type": None if is_client else p.space_type,  # how projects are organised is internal
        "client_org_name": p.client_org_name,
        "description": p.description,
        "status": p.status,
        "health_summary": p.health_summary,
        "custom_settings": {
            k: v for k, v in (p.custom_settings or {}).items() if not (is_client and k == sla_service.SETTINGS_KEY)
        },
        "sla_minutes": None if is_client else sla_service.project_timers(p),
        "stats": stats,
        "teams": teams,
    }


@router.get("/projects")
async def list_projects(
    space_type: Optional[str] = Query(None, pattern=one_of(SPACE_TYPES)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = await get_accessible_projects_query(db, user)
    if space_type:
        stmt = stmt.where(Project.space_type == space_type)
    stmt = stmt.order_by(Project.project_flag.asc())
    projects = (await db.execute(stmt)).scalars().all()

    role, _ = await get_effective_role_and_permissions(db, user)
    is_client = role.dashboard_archetype == "client"
    project_ids = [p.id for p in projects]
    stats = await _ticket_stats(db, project_ids, is_client)
    teams = await _project_teams(db, project_ids)
    return {"data": [_serialize_project(p, is_client, stats[p.id], teams[p.id]) for p in projects]}


@router.post("/projects", status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate,
    actor: User = Depends(require_permission("project:create")),
    db: AsyncSession = Depends(get_db),
):
    clean_code = payload.code.strip().upper()
    dup = await db.execute(select(Project).where(Project.code == clean_code))
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Project code '{clean_code}' already exists")
    chosen_flag = {}
    if payload.project_flag is not None:
        await _assert_flag_is_free(db, payload.project_flag)
        chosen_flag["project_flag"] = payload.project_flag

    proj = Project(
        code=clean_code,
        slug=await _unique_slug(db, payload.name),
        name=payload.name.strip(),
        space_type=payload.space_type,
        client_org_name=payload.client_org_name if payload.space_type == "external" else None,
        description=payload.description,
        health_summary=(payload.health_summary or "").strip() or None,
        custom_settings={
            "enable_rtm": False,
            sla_service.SETTINGS_KEY: sla_service.merge_timers({}, payload.sla_minutes or {}),
        },
        created_by_id=actor.id,
        **chosen_flag,
    )
    db.add(proj)
    await db.flush()
    if chosen_flag:
        await sync_project_flag_sequence(db)

    for tid in dict.fromkeys(payload.team_ids):
        await validate_team(db, tid)
        db.add(ProjectTeam(project_id=proj.id, team_id=tid, assigned_by_id=actor.id))
    if payload.team_ids:
        await sync_project_flags(db)

    for idx, mod_name in enumerate(_unique_names(payload.initial_modules), start=1):
        if mod_name.strip():
            db.add(ProjectModule(project_id=proj.id, name=mod_name.strip(), sort_order=idx))

    cats = _unique_names(payload.initial_categories) or ["Bug Report", "Pain Point", "Enhancement"]
    for idx, cat_name in enumerate(cats, start=1):
        if cat_name.strip():
            db.add(ProjectCategory(project_id=proj.id, name=cat_name.strip(), sort_order=idx))

    await record_audit(
        db,
        actor=actor,
        action="project.created",
        entity_type="project",
        entity_id=str(proj.id),
        project_id=proj.id,
        what_changed=f"Created project '{proj.name}' ({SPACE_TYPES[proj.space_type]}, {proj.code}, flag {proj.project_flag})",
    )
    await db.commit()
    return {"status": "success", "project": {"id": str(proj.id), "project_flag": proj.project_flag, "code": proj.code, "slug": proj.slug, "name": proj.name}}


@router.get("/projects/{project_ref}")
async def get_project(
    project_ref: str,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """One project with its counts, teams and latest meetings. Accepts the project's ID or its slug."""
    proj = await _get_project_by_ref(db, project_ref)
    try:
        role, perms = await check_project_permission(db, user, proj)
    except HTTPException as exc:
        if user.role.dashboard_archetype != "client":
            raise
        # Names can be guessed: a client must not learn which other projects exist
        raise HTTPException(status_code=404, detail="Project not found") from exc
    is_client = role.dashboard_archetype == "client"

    meetings: Iterable[MeetingNote] = []
    if not is_client:
        meetings = (
            await db.execute(
                select(MeetingNote)
                .where(MeetingNote.project_id == proj.id)
                .order_by(MeetingNote.meeting_date.desc())
                .limit(RECENT_MEETINGS)
            )
        ).scalars()
    stats = await _ticket_stats(db, [proj.id], is_client)
    teams = await _project_teams(db, [proj.id])
    return {
        "project": {
            **_serialize_project(proj, is_client, stats[proj.id], teams[proj.id]),
            "recent_meetings": [
                {
                    "id": str(m.id),
                    "title": m.title,
                    "meeting_date": m.meeting_date.isoformat(),
                    "summary": m.summary,
                }
                for m in meetings
            ],
            "effective_role": role.slug,
            "effective_permissions": sorted(perms),
            "has_all_permissions": user.role.slug == "super_admin",
        }
    }


@router.patch("/projects/{project_id}")
async def update_project(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "project:configure")

    before = {key: getattr(proj, key) for key in PROJECT_FIELDS}
    if payload.name is not None:
        if slugify_project_name(payload.name) != slugify_project_name(proj.name):
            proj.slug = await _unique_slug(db, payload.name, proj.id)
        proj.name = payload.name.strip()
    if "client_org_name" in payload.model_fields_set:
        proj.client_org_name = payload.client_org_name
    if "description" in payload.model_fields_set:
        proj.description = payload.description
    if payload.status is not None:
        proj.status = payload.status
    if "health_summary" in payload.model_fields_set:
        proj.health_summary = payload.health_summary
    if payload.project_flag is not None and payload.project_flag != proj.project_flag:
        await _assert_flag_is_free(db, payload.project_flag)
        proj.project_flag = payload.project_flag
        await sync_project_flags(db)
        await sync_project_flag_sequence(db)
    if payload.custom_settings is not None or payload.sla_minutes is not None:
        custom = dict(payload.custom_settings or {})
        timers = sla_service.merge_timers(sla_service.project_timers(proj), custom.pop(sla_service.SETTINGS_KEY, None) or {})
        timers = sla_service.merge_timers(timers, payload.sla_minutes or {})
        proj.custom_settings = {**(proj.custom_settings or {}), **custom, sla_service.SETTINGS_KEY: timers}

    await record_audit(
        db,
        actor=user,
        action="project.updated",
        entity_type="project",
        entity_id=str(proj.id),
        project_id=proj.id,
        what_changed=f"Updated project '{proj.name}' ({field_names(k for k in PROJECT_FIELDS if getattr(proj, k) != before[k]) or 'no changes'})",
    )
    await db.commit()
    return {"status": "success", "project": {"id": str(proj.id), "project_flag": proj.project_flag, "slug": proj.slug}}


def _remove_files(storage_keys: List[str]) -> None:
    for key in storage_keys:
        try:
            os.unlink(vault_path(key))
        except FileNotFoundError:
            pass  # infected uploads are removed right after the scan
        except (OSError, HTTPException):
            logger.warning("Could not remove evidence file %s of a deleted project", key)


@router.delete("/projects/{project_id}")
async def delete_project(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Removes a project for good, with its tickets and evidence. Archiving it instead keeps everything."""
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "project:delete")

    files = list(
        (
            await db.execute(
                select(Attachment.storage_key)
                .join(Ticket, Ticket.id == Attachment.ticket_id)
                .where(Ticket.project_id == proj.id, Attachment.storage_key.is_not(None))
            )
        ).scalars()
    )
    ticket_count = (
        await db.execute(select(func.count(Ticket.id)).where(Ticket.project_id == proj.id))
    ).scalar_one()
    # Without its project a mailbox would file new mail somewhere else
    await db.execute(update(SourceMailbox).where(SourceMailbox.project_id == proj.id).values(is_active=False))
    await record_audit(
        db,
        actor=user,
        action="project.deleted",
        entity_type="project",
        entity_id=str(proj.id),
        what_changed=f"Permanently deleted project '{proj.name}' ({proj.code})",
        details={"tickets": ticket_count, "files": len(files)},
    )
    # Tickets first: they hold on to the project's own workflow statuses
    await db.execute(delete(Ticket).where(Ticket.project_id == proj.id))
    await db.execute(delete(Project).where(Project.id == proj.id))
    await sync_project_flags(db)
    await db.commit()
    await asyncio.to_thread(_remove_files, files)
    return {"status": "success", "deleted_tickets": ticket_count}


# ---------------- Project Teams & Hierarchical Member Assignments ----------------

@router.post("/projects/{project_id}/teams")
async def assign_team_to_project(
    project_id: uuid.UUID,
    payload: AssignTeamPayload,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "project:assign_members")

    t_res = await db.execute(select(Team).where(Team.id == payload.team_id, Team.is_active.is_(True)))
    team = t_res.scalar_one_or_none()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found or inactive")

    dup = await db.execute(
        select(ProjectTeam).where(ProjectTeam.project_id == proj.id, ProjectTeam.team_id == team.id)
    )
    if not dup.scalar_one_or_none():
        db.add(ProjectTeam(project_id=proj.id, team_id=team.id, assigned_by_id=user.id))
        await sync_project_flags(db)
        await record_audit(
            db,
            actor=user,
            action="project.team_assigned",
            entity_type="project",
            entity_id=str(proj.id),
            project_id=proj.id,
            what_changed=f"Assigned team '{team.name}' to project '{proj.name}'",
        )
        await db.commit()
    return {"status": "success"}


@router.delete("/projects/{project_id}/teams/{team_id}")
async def remove_team_from_project(
    project_id: uuid.UUID,
    team_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "project:assign_members")

    res = await db.execute(
        select(ProjectTeam).where(ProjectTeam.project_id == proj.id, ProjectTeam.team_id == team_id)
    )
    pt = res.scalar_one_or_none()
    if pt:
        team_name = (await db.execute(select(Team.name).where(Team.id == team_id))).scalar_one()
        await db.delete(pt)
        await sync_project_flags(db)
        await record_audit(
            db,
            actor=user,
            action="project.team_unassigned",
            entity_type="project",
            entity_id=str(proj.id),
            project_id=proj.id,
            what_changed=f"Removed team '{team_name}' from project '{proj.name}'",
        )
        await db.commit()
    return {"status": "success"}


@router.get("/projects/{project_id}/members")
async def list_project_members(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    role, _ = await check_project_permission(db, user, proj)
    if role.dashboard_archetype == "client":
        raise HTTPException(status_code=403, detail="Only staff can see who works on a project")

    mem_rows = (
        await db.execute(
            select(ProjectMembership, User, Role)
            .join(User, User.id == ProjectMembership.user_id)
            .join(Role, Role.id == User.role_id)
            .where(ProjectMembership.project_id == proj.id)
        )
    ).all()

    team_rows = (
        await db.execute(
            select(Team, User, Role)
            .join(ProjectTeam, ProjectTeam.team_id == Team.id)
            .join(TeamMembership, TeamMembership.team_id == Team.id)
            .join(User, User.id == TeamMembership.user_id)
            .join(Role, Role.id == User.role_id)
            .where(ProjectTeam.project_id == proj.id, User.is_active.is_(True))
        )
    ).all()

    override_ids = {pm.project_role_id for pm, _, _ in mem_rows if pm.project_role_id}
    override_names: Dict[uuid.UUID, str] = {}
    if override_ids:
        for r in (await db.execute(select(Role).where(Role.id.in_(override_ids)))).scalars().all():
            override_names[r.id] = r.name

    return {
        "direct_members": [
            {
                "user_id": str(u.id),
                "name": u.name,
                "email": u.email,
                "initials": u.initials,
                "seniority": u.seniority,
                "global_role": r.name,
                "archetype": r.dashboard_archetype,
                "project_role_id": str(pm.project_role_id) if pm.project_role_id else None,
                "project_role_name": override_names.get(pm.project_role_id) if pm.project_role_id else None,
            }
            for pm, u, r in mem_rows
        ],
        "team_members": [
            {
                "team_id": str(t.id),
                "team_name": t.name,
                "user_id": str(u.id),
                "name": u.name,
                "email": u.email,
                "initials": u.initials,
                "seniority": u.seniority,
                "global_role": r.name,
                "archetype": r.dashboard_archetype,
            }
            for t, u, r in team_rows
        ],
    }


@router.post("/projects/{project_id}/members")
async def assign_member_to_project(
    project_id: uuid.UUID,
    payload: AssignMemberPayload,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "project:assign_members")

    u_res = await db.execute(select(User).where(User.id == payload.user_id))
    target = u_res.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="Target user not found")

    if target.role.dashboard_archetype == "client" and proj.space_type != "external":
        raise HTTPException(
            status_code=400,
            detail="Clients cannot be added to internal projects",
        )

    assert_hierarchy_authority(user, target.role.hierarchy_rank, target)

    if payload.project_role_id:
        override = (await db.execute(select(Role).where(Role.id == payload.project_role_id))).scalar_one_or_none()
        if not override or not override.is_active:
            raise HTTPException(status_code=400, detail="Project role not found or inactive")
        if (override.dashboard_archetype == "client") != (target.role.dashboard_archetype == "client"):
            raise HTTPException(status_code=400, detail="Client and staff roles cannot be mixed in a project override")
        # An override grants its full permission set, so it is limited like a global role
        assert_hierarchy_authority(user, override.hierarchy_rank)
        await assert_can_grant(db, user, [perm.key for perm in override.permissions])

    existing = (
        await db.execute(
            select(ProjectMembership).where(
                ProjectMembership.project_id == proj.id,
                ProjectMembership.user_id == target.id,
            )
        )
    ).scalar_one_or_none()

    if existing:
        existing.project_role_id = payload.project_role_id
        existing.assigned_by_id = user.id
    else:
        db.add(
            ProjectMembership(
                project_id=proj.id,
                user_id=target.id,
                project_role_id=payload.project_role_id,
                assigned_by_id=user.id,
            )
        )
        await sync_project_flags(db)

    await record_audit(
        db,
        actor=user,
        action="project.member_assigned",
        entity_type="project",
        entity_id=str(proj.id),
        project_id=proj.id,
        what_changed=f"Assigned {target.name} ({target.role.name}) to '{proj.name}'",
    )
    await db.commit()
    return {"status": "success"}


@router.delete("/projects/{project_id}/members/{user_id}")
async def remove_member_from_project(
    project_id: uuid.UUID,
    user_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "project:assign_members")

    existing = (
        await db.execute(
            select(ProjectMembership).where(
                ProjectMembership.project_id == proj.id,
                ProjectMembership.user_id == user_id,
            )
        )
    ).scalar_one_or_none()
    if existing:
        target = (await db.execute(select(User).where(User.id == user_id))).scalar_one()
        if target.id != user.id:
            assert_hierarchy_authority(user, target.role.hierarchy_rank, target)
        await db.delete(existing)
        await sync_project_flags(db)
        await record_audit(
            db,
            actor=user,
            action="project.member_unassigned",
            entity_type="project",
            entity_id=str(proj.id),
            project_id=proj.id,
            what_changed=f"Removed {target.name} from '{proj.name}'",
        )
        await db.commit()
    return {"status": "success"}


# ---------------- Exclusive Per-Project Modules & Categories ----------------

@router.get("/projects/{project_id}/modules")
async def list_project_modules(
    project_id: uuid.UUID,
    include_archived: bool = Query(False),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    role, _ = await check_project_permission(db, user, proj)

    stmt = select(ProjectModule).where(ProjectModule.project_id == proj.id)
    if not include_archived:
        stmt = stmt.where(ProjectModule.status == "active")
    is_client = role.dashboard_archetype == "client"
    if is_client:
        stmt = stmt.where(ProjectModule.visibility == "all")
    stmt = stmt.order_by(ProjectModule.sort_order.asc(), ProjectModule.name.asc())
    mods = (await db.execute(stmt)).scalars().all()
    return {
        "data": [
            {
                "id": str(m.id),
                "project_id": str(m.project_id),
                "name": m.name,
                "description": m.description,
                "visibility": m.visibility,
                "default_team_id": str(m.default_team_id) if m.default_team_id and not is_client else None,
                "default_assignee_id": str(m.default_assignee_id) if m.default_assignee_id and not is_client else None,
                "detail_label": m.detail_label,
                "sort_order": m.sort_order,
                "status": m.status,
                "created_at": m.created_at.isoformat(),
            }
            for m in mods
        ]
    }


@router.post("/projects/{project_id}/modules", status_code=status.HTTP_201_CREATED)
async def create_project_module(
    project_id: uuid.UUID,
    payload: ModuleCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "taxonomy:manage")
    if payload.default_team_id:
        await validate_team(db, payload.default_team_id)
    if payload.default_assignee_id:
        await validate_assignee(db, payload.default_assignee_id, proj)

    await _ensure_unique_taxonomy_name(db, ProjectModule, "Module", proj.id, payload.name)

    mod = ProjectModule(
        project_id=proj.id,
        name=payload.name.strip(),
        description=payload.description,
        visibility=payload.visibility,
        default_team_id=payload.default_team_id,
        default_assignee_id=payload.default_assignee_id,
        detail_label=(payload.detail_label or "").strip() or None,
        sort_order=payload.sort_order,
    )
    db.add(mod)
    await db.flush()
    await record_audit(
        db,
        actor=user,
        action="module.created",
        entity_type="project_module",
        entity_id=str(mod.id),
        project_id=proj.id,
        module_name=mod.name,
        what_changed=f"Added module '{mod.name}' to '{proj.name}'",
    )
    await db.commit()
    return {"status": "success", "module_id": str(mod.id)}


@router.patch("/projects/{project_id}/modules/{module_id}")
async def update_project_module(
    project_id: uuid.UUID,
    module_id: uuid.UUID,
    payload: ModuleUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "taxonomy:manage")
    if payload.default_team_id:
        await validate_team(db, payload.default_team_id)
    if payload.default_assignee_id:
        await validate_assignee(db, payload.default_assignee_id, proj)

    mod = (
        await db.execute(
            select(ProjectModule).where(ProjectModule.id == module_id, ProjectModule.project_id == proj.id)
        )
    ).scalar_one_or_none()
    if not mod:
        raise HTTPException(status_code=404, detail="Module not found")

    if payload.name is not None and payload.name.strip() != mod.name:
        await _ensure_unique_taxonomy_name(db, ProjectModule, "Module", proj.id, payload.name, mod.id)
        mod.name = payload.name.strip()
    # These can be cleared again by sending null
    for field in ("description", "default_team_id", "default_assignee_id"):
        if field in payload.model_fields_set:
            setattr(mod, field, getattr(payload, field))
    if "detail_label" in payload.model_fields_set:
        mod.detail_label = (payload.detail_label or "").strip() or None
    if payload.visibility is not None:
        mod.visibility = payload.visibility
    if payload.sort_order is not None:
        mod.sort_order = payload.sort_order
    if payload.status is not None:
        mod.status = payload.status

    await record_audit(
        db,
        actor=user,
        action="module.updated",
        entity_type="project_module",
        entity_id=str(mod.id),
        project_id=proj.id,
        module_name=mod.name,
        what_changed=f"Updated module '{mod.name}' ({'active' if mod.status == 'active' else 'archived'})",
    )
    await db.commit()
    return {"status": "success"}


@router.delete("/projects/{project_id}/modules/{module_id}")
async def delete_project_module(
    project_id: uuid.UUID,
    module_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Tickets stay, without a module. The module's email rule goes with it."""
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "taxonomy:manage")
    item = (
        await db.execute(select(ProjectModule).where(ProjectModule.id == module_id, ProjectModule.project_id == proj.id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Module not found")
    tickets = (await db.execute(select(func.count(Ticket.id)).where(Ticket.module_id == item.id))).scalar_one()
    await record_audit(
        db,
        actor=user,
        action="module.deleted",
        entity_type="project_module",
        entity_id=str(item.id),
        project_id=proj.id,
        what_changed=f"Deleted module '{item.name}' from '{proj.name}'",
        details={"tickets": tickets},
    )
    await db.execute(delete(ProjectModule).where(ProjectModule.id == item.id))
    await db.commit()
    return {"status": "success"}


@router.get("/projects/{project_id}/categories")
async def list_project_categories(
    project_id: uuid.UUID,
    include_archived: bool = Query(False),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    role, _ = await check_project_permission(db, user, proj)

    stmt = select(ProjectCategory).where(ProjectCategory.project_id == proj.id)
    if not include_archived:
        stmt = stmt.where(ProjectCategory.status == "active")
    if role.dashboard_archetype == "client":
        stmt = stmt.where(ProjectCategory.visibility == "all")
    stmt = stmt.order_by(ProjectCategory.sort_order.asc(), ProjectCategory.name.asc())
    cats = (await db.execute(stmt)).scalars().all()
    return {
        "data": [
            {
                "id": str(c.id),
                "project_id": str(c.project_id),
                "name": c.name,
                "description": c.description,
                "visibility": c.visibility,
                "default_severity": c.default_severity,
                "sort_order": c.sort_order,
                "status": c.status,
                "created_at": c.created_at.isoformat(),
            }
            for c in cats
        ]
    }


@router.post("/projects/{project_id}/categories", status_code=status.HTTP_201_CREATED)
async def create_project_category(
    project_id: uuid.UUID,
    payload: CategoryCreate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "taxonomy:manage")

    await _ensure_unique_taxonomy_name(db, ProjectCategory, "Category", proj.id, payload.name)

    cat = ProjectCategory(
        project_id=proj.id,
        name=payload.name.strip(),
        description=payload.description,
        visibility=payload.visibility,
        default_severity=payload.default_severity,
        sort_order=payload.sort_order,
    )
    db.add(cat)
    await db.flush()
    await record_audit(
        db,
        actor=user,
        action="category.created",
        entity_type="project_category",
        entity_id=str(cat.id),
        project_id=proj.id,
        what_changed=f"Added category '{cat.name}' to '{proj.name}'",
    )
    await db.commit()
    return {"status": "success", "category_id": str(cat.id)}


@router.patch("/projects/{project_id}/categories/{category_id}")
async def update_project_category(
    project_id: uuid.UUID,
    category_id: uuid.UUID,
    payload: CategoryUpdate,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "taxonomy:manage")

    cat = (
        await db.execute(
            select(ProjectCategory).where(ProjectCategory.id == category_id, ProjectCategory.project_id == proj.id)
        )
    ).scalar_one_or_none()
    if not cat:
        raise HTTPException(status_code=404, detail="Category not found")

    if payload.name is not None and payload.name.strip() != cat.name:
        await _ensure_unique_taxonomy_name(db, ProjectCategory, "Category", proj.id, payload.name, cat.id)
        cat.name = payload.name.strip()
    if payload.description is not None:
        cat.description = payload.description
    if payload.visibility is not None:
        cat.visibility = payload.visibility
    if payload.default_severity is not None:
        cat.default_severity = payload.default_severity
    if payload.sort_order is not None:
        cat.sort_order = payload.sort_order
    if payload.status is not None:
        cat.status = payload.status

    await record_audit(
        db,
        actor=user,
        action="category.updated",
        entity_type="project_category",
        entity_id=str(cat.id),
        project_id=proj.id,
        what_changed=f"Updated category '{cat.name}' ({cat.status})",
    )
    await db.commit()
    return {"status": "success"}


@router.delete("/projects/{project_id}/categories/{category_id}")
async def delete_project_category(
    project_id: uuid.UUID,
    category_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Tickets stay, without a category."""
    proj = await _get_project_or_404(db, project_id)
    await check_project_permission(db, user, proj, "taxonomy:manage")
    item = (
        await db.execute(select(ProjectCategory).where(ProjectCategory.id == category_id, ProjectCategory.project_id == proj.id))
    ).scalar_one_or_none()
    if not item:
        raise HTTPException(status_code=404, detail="Category not found")
    tickets = (await db.execute(select(func.count(Ticket.id)).where(Ticket.category_id == item.id))).scalar_one()
    await record_audit(
        db,
        actor=user,
        action="category.deleted",
        entity_type="project_category",
        entity_id=str(item.id),
        project_id=proj.id,
        what_changed=f"Deleted category '{item.name}' from '{proj.name}'",
        details={"tickets": tickets},
    )
    await db.execute(delete(ProjectCategory).where(ProjectCategory.id == item.id))
    await db.commit()
    return {"status": "success"}


# ---------------- Dynamic Workflow Statuses ----------------

def _serialize_status(s: WorkflowStatus, is_client: bool = False) -> Dict[str, Any]:
    if is_client:
        # Clients only ever learn the simplified label, not the internal workflow
        return {
            "id": str(s.id),
            "project_id": str(s.project_id) if s.project_id else None,
            "name": s.client_label,
            "client_label": s.client_label,
            "tone": s.tone,
            "is_closed": s.is_closed,
            "sort_order": s.sort_order,
            "status": s.status,
        }
    return {
        "id": str(s.id),
        "project_id": str(s.project_id) if s.project_id else None,
        "name": s.name,
        "description": s.description,
        "client_label": s.client_label,
        "tone": s.tone,
        "is_closed": s.is_closed,
        "is_aging": s.is_aging,
        "requires_deadline": s.requires_deadline,
        "requires_remarks": s.requires_remarks,
        "applies_to_feedback": s.applies_to_feedback,
        "auto_close_hours": s.auto_close_hours,
        "auto_target_status_name": s.auto_target_status_name,
        "sort_order": s.sort_order,
        "status": s.status,
        "created_at": s.created_at.isoformat(),
    }


def _serialize_statuses(rows: Iterable[WorkflowStatus], is_client: bool) -> List[Dict[str, Any]]:
    if is_client:
        # Several internal statuses can share one client label; clients see each label once
        first_by_label: Dict[str, WorkflowStatus] = {}
        for ws in rows:
            first_by_label.setdefault(ws.client_label, ws)
        rows = first_by_label.values()
    return [_serialize_status(ws, is_client) for ws in rows]


@router.get("/statuses")
async def list_workflow_statuses(
    project_id: Optional[uuid.UUID] = Query(None),
    include_archived: bool = Query(False),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(WorkflowStatus)
    if project_id:
        await check_project_permission(db, user, await _get_project_or_404(db, project_id))
        stmt = stmt.where(or_(WorkflowStatus.project_id.is_(None), WorkflowStatus.project_id == project_id))
    else:
        stmt = stmt.where(WorkflowStatus.project_id.is_(None))
    if not include_archived:
        stmt = stmt.where(WorkflowStatus.status == "active")
    stmt = stmt.order_by(WorkflowStatus.sort_order.asc(), WorkflowStatus.name.asc())
    is_client = user.role.dashboard_archetype == "client"
    rows = (await db.execute(stmt)).scalars().all()
    return {"data": _serialize_statuses(rows, is_client)}


async def _ensure_unique_status_name(
    db: AsyncSession, name: str, project_id: Optional[uuid.UUID], ignore_id: Optional[uuid.UUID] = None
) -> None:
    """Two active statuses with one name cannot be told apart in the lists of the interface."""
    stmt = select(WorkflowStatus.id).where(
        func.lower(WorkflowStatus.name) == name.strip().lower(),
        WorkflowStatus.status == "active",
        or_(WorkflowStatus.project_id.is_(None), WorkflowStatus.project_id == project_id),
    )
    if ignore_id:
        stmt = stmt.where(WorkflowStatus.id != ignore_id)
    if (await db.execute(stmt.limit(1))).first():
        raise HTTPException(status_code=400, detail=f"There is already an active status named '{name.strip()}'")


@router.post("/statuses", status_code=status.HTTP_201_CREATED)
async def create_workflow_status(
    payload: StatusCreate,
    actor: User = Depends(require_permission("status:manage")),
    db: AsyncSession = Depends(get_db),
):
    if payload.project_id:
        await check_project_permission(db, actor, await _get_project_or_404(db, payload.project_id))
    await _ensure_unique_status_name(db, payload.name, payload.project_id)
    ws = WorkflowStatus(**payload.model_dump())
    db.add(ws)
    await db.flush()
    await record_audit(
        db,
        actor=actor,
        action="status.created",
        entity_type="workflow_status",
        entity_id=str(ws.id),
        project_id=ws.project_id,
        what_changed=f"Created workflow status '{ws.name}' ({'closed' if ws.is_closed else 'open'})",
    )
    await db.commit()
    return {"status": "success", "workflow_status": _serialize_status(ws)}


async def _assert_status_not_needed(db: AsyncSession, ws: WorkflowStatus) -> None:
    """Before a status is deleted, archived or marked as closed: automation and new tickets may rely on it."""
    in_scope = [WorkflowStatus.project_id == ws.project_id] if ws.project_id else []
    follower = (
        await db.execute(
            select(WorkflowStatus.name)
            .where(WorkflowStatus.auto_target_status_name == ws.name, WorkflowStatus.id != ws.id, *in_scope)
            .limit(1)
        )
    ).scalar_one_or_none()
    if follower:
        raise HTTPException(status_code=400, detail=f"Tickets move here automatically from '{follower}'")
    await _assert_open_status_remains(db, ws)


async def _assert_open_status_remains(db: AsyncSession, ws: WorkflowStatus) -> None:
    if ws.project_id is None and ws.status == "active" and not ws.is_closed:
        others = (
            await db.execute(
                select(func.count(WorkflowStatus.id)).where(
                    WorkflowStatus.project_id.is_(None),
                    WorkflowStatus.status == "active",
                    WorkflowStatus.is_closed.is_(False),
                    WorkflowStatus.id != ws.id,
                )
            )
        ).scalar_one()
        if not others:
            raise HTTPException(status_code=400, detail="New tickets need at least one open status")


@router.patch("/statuses/{status_id}")
async def update_workflow_status(
    status_id: uuid.UUID,
    payload: StatusUpdate,
    actor: User = Depends(require_permission("status:manage")),
    db: AsyncSession = Depends(get_db),
):
    ws = (await db.execute(select(WorkflowStatus).where(WorkflowStatus.id == status_id))).scalar_one_or_none()
    if not ws:
        raise HTTPException(status_code=404, detail="Workflow status not found")

    if ws.project_id:
        await check_project_permission(db, actor, await _get_project_or_404(db, ws.project_id))

    if payload.status == "archived" and ws.status == "active":
        await _assert_status_not_needed(db, ws)
    elif payload.is_closed and not ws.is_closed:
        await _assert_open_status_remains(db, ws)

    renamed = bool(payload.name) and payload.name != ws.name
    restored = payload.status == "active" and ws.status != "active"
    if (renamed or restored) and (payload.status or ws.status) == "active":
        await _ensure_unique_status_name(db, payload.name or ws.name, ws.project_id, ws.id)

    if payload.name and payload.name != ws.name:
        # Auto-close targets are stored by name and must follow the rename
        in_scope = [WorkflowStatus.project_id == ws.project_id] if ws.project_id else []
        await db.execute(
            update(WorkflowStatus)
            .where(WorkflowStatus.auto_target_status_name == ws.name, *in_scope)
            .values(auto_target_status_name=payload.name)
        )

    nullable = {"description", "auto_close_hours", "auto_target_status_name"}
    for k, v in payload.model_dump(exclude_unset=True).items():
        if v is None and k not in nullable:
            continue
        setattr(ws, k, v)

    await record_audit(
        db,
        actor=actor,
        action="status.updated",
        entity_type="workflow_status",
        entity_id=str(ws.id),
        project_id=ws.project_id,
        what_changed=f"Updated workflow status '{ws.name}'",
    )
    await db.commit()
    return {"status": "success", "workflow_status": _serialize_status(ws)}


@router.delete("/statuses/{status_id}")
async def delete_workflow_status(
    status_id: uuid.UUID,
    actor: User = Depends(require_permission("status:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Only for statuses that nothing refers to; the others can be archived."""
    ws = (await db.execute(select(WorkflowStatus).where(WorkflowStatus.id == status_id))).scalar_one_or_none()
    if not ws:
        raise HTTPException(status_code=404, detail="Workflow status not found")
    if ws.project_id:
        await check_project_permission(db, actor, await _get_project_or_404(db, ws.project_id))

    if (await db.execute(select(Ticket.id).where(Ticket.status_id == ws.id).limit(1))).first():
        raise HTTPException(status_code=400, detail="Tickets use this status, also deleted ones. Archive it instead")
    await _assert_status_not_needed(db, ws)

    await record_audit(
        db,
        actor=actor,
        action="status.deleted",
        entity_type="workflow_status",
        entity_id=str(ws.id),
        project_id=ws.project_id,
        what_changed=f"Deleted workflow status '{ws.name}'",
    )
    await db.execute(delete(WorkflowStatus).where(WorkflowStatus.id == ws.id))
    await db.commit()
    return {"status": "success"}


# ---------------- Dynamic Role-Specific Ticket Raising Schema ----------------

@router.get("/projects/{project_id}/ticket-schema")
async def get_ticket_raising_schema(
    project_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns project-exclusive modules, categories, statuses, teams, and role-tailored form rules."""
    proj = await _get_project_or_404(db, project_id)
    role, perms = await check_project_permission(db, user, proj)
    is_client = role.dashboard_archetype == "client"
    form_mode = "client" if is_client else role.ticket_form_mode  # client | developer | business_support | admin

    mod_stmt = select(ProjectModule).where(ProjectModule.project_id == proj.id, ProjectModule.status == "active")
    cat_stmt = select(ProjectCategory).where(ProjectCategory.project_id == proj.id, ProjectCategory.status == "active")
    if form_mode == "client":
        mod_stmt = mod_stmt.where(ProjectModule.visibility == "all")
        cat_stmt = cat_stmt.where(ProjectCategory.visibility == "all")

    mods = (await db.execute(mod_stmt.order_by(ProjectModule.sort_order.asc()))).scalars().all()
    cats = (await db.execute(cat_stmt.order_by(ProjectCategory.sort_order.asc()))).scalars().all()

    statuses = (
        await db.execute(
            select(WorkflowStatus)
            .where(
                or_(WorkflowStatus.project_id.is_(None), WorkflowStatus.project_id == proj.id),
                WorkflowStatus.status == "active",
                WorkflowStatus.applies_to_feedback.is_(True),
            )
            .order_by(WorkflowStatus.sort_order.asc())
        )
    ).scalars().all()

    # Assignable teams and users on this project (hidden from client form)
    assignable_teams: List[Dict[str, str]] = []
    assignable_users: List[Dict[str, str]] = []
    if not is_client:
        teams_res = (
            await db.execute(
                select(Team)
                .join(ProjectTeam, ProjectTeam.team_id == Team.id)
                .where(ProjectTeam.project_id == proj.id, Team.is_active.is_(True))
            )
        ).scalars().all()
        assignable_teams = [{"id": str(t.id), "name": t.name, "team_type": t.team_type} for t in teams_res]

        u_stmt = select(User).where(staff_with_access(proj))
        if not has_any(user, perms, "ticket:assign", "ticket:triage"):
            # Same rule as when assigning: yourself, plus direct reports for leads
            mine = [User.id == user.id]
            if "ticket:assign_juniors" in perms:
                mine.append(User.reports_to_id == user.id)
            u_stmt = u_stmt.where(or_(*mine))
        u_rows = (await db.execute(u_stmt.order_by(User.name.asc()))).scalars().all()
        assignable_users = [
            {
                "id": str(u.id),
                "name": u.name,
                "username": u.username,
                "email": u.email,
                "seniority": u.seniority,
                "role": u.role.name,
            }
            for u in u_rows
        ]

    return {
        "project": {
            "id": str(proj.id),
            "code": proj.code,
            "slug": proj.slug,
            "name": proj.name,
            "space_type": None if is_client else proj.space_type,
        },
        "form_mode": form_mode,
        "permissions": sorted(list(perms)),
        # What this user may change on a ticket here, so forms only offer what will be accepted
        "editable_fields": []
        if is_client
        else [field for field, keys in FIELD_PERMISSIONS.items() if has_any(user, perms, *keys)],
        "capabilities": {
            "can_set_bs_brief": "ticket:translate" in perms or form_mode in ("business_support", "admin"),
            "can_assign_owner": "ticket:assign" in perms or "ticket:assign_juniors" in perms or form_mode in ("business_support", "admin"),
            "can_unassign": has_any(user, perms, "ticket:assign", "ticket:triage"),
            "has_client": proj.space_type == "external",  # otherwise every ticket is for staff only
            "can_ask_client": not is_client
            and proj.space_type == "external"
            and has_any(user, perms, "ticket:comment_client")
            and has_any(user, perms, *FIELD_PERMISSIONS["status_id"])
            and await find_waiting_status(db, proj.id) is not None,
            "can_mark_internal_only": form_mode != "client" and proj.space_type == "external",
            "can_set_deadline": form_mode != "client",
            "can_set_sla": not is_client and has_any(user, perms, *sla_service.SET_TIMER_PERMISSIONS),
            "can_create": has_any(user, perms, "ticket:create_client", *([] if is_client else ["ticket:create_internal"])),
            "can_assign_team": not is_client and has_any(user, perms, "ticket:triage", "ticket:assign"),
        },
        "sla_minutes": None if is_client else sla_service.project_timers(proj),
        "modules": [
            {"id": str(m.id), "name": m.name, "visibility": m.visibility, "description": m.description, "detail_label": m.detail_label}
            for m in mods
        ],
        "categories": [
            {"id": str(c.id), "name": c.name, "visibility": c.visibility, "default_severity": c.default_severity}
            for c in cats
        ],
        "statuses": _serialize_statuses(statuses, is_client),
        "comment_visibilities": writable_visibilities(role, perms, all_permissions=user.role.slug == "super_admin"),
        "severities": list(SEVERITIES),
        "assignable_teams": assignable_teams,
        "assignable_users": assignable_users,
    }


# ---------------- Business Support Cross-Project Visibility Hub ----------------

@router.get("/dashboards/business-support")
async def get_business_support_hub(
    space_type: Optional[str] = Query(None, pattern=one_of(SPACE_TYPES)),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Cross-project status, blocked tickets, and dev team workload for Business Support & Admins."""
    role, perms = await get_effective_role_and_permissions(db, user)
    if role.dashboard_archetype == "client":
        raise HTTPException(status_code=403, detail="You do not have permission to see this page")

    proj_stmt = await get_accessible_projects_query(db, user)
    if space_type:
        proj_stmt = proj_stmt.where(Project.space_type == space_type)
    projects = (await db.execute(proj_stmt.order_by(Project.project_flag.asc()))).scalars().all()
    proj_ids = [p.id for p in projects]

    summary_cards = []
    if proj_ids:
        stats = await _ticket_stats(db, proj_ids)
        teams = await _project_teams(db, proj_ids)
        latest = (
            select(
                MeetingNote.id,
                MeetingNote.project_id,
                MeetingNote.title,
                MeetingNote.meeting_date,
                func.row_number()
                .over(partition_by=MeetingNote.project_id, order_by=MeetingNote.meeting_date.desc())
                .label("position"),
            )
            .where(MeetingNote.project_id.in_(proj_ids))
            .subquery()
        )
        meetings = (
            await db.execute(
                select(latest).where(latest.c.position <= 2).order_by(latest.c.position)
            )
        ).all()

        for p in projects:
            p_meetings = [m for m in meetings if m.project_id == p.id]

            summary_cards.append({
                "id": str(p.id),
                "project_flag": p.project_flag,
                "code": p.code,
                "slug": p.slug,
                "name": p.name,
                "space_type": p.space_type,
                "client_org_name": p.client_org_name,
                "status": p.status,
                "health_summary": p.health_summary,
                "teams": [t["name"] for t in teams[p.id]],
                "metrics": stats[p.id],
                "recent_meetings": [
                    {"id": str(m.id), "title": m.title, "meeting_date": m.meeting_date.isoformat()}
                    for m in p_meetings
                ],
            })

    return {"projects": summary_cards, "viewer_archetype": role.dashboard_archetype, "permissions": sorted(list(perms))}
