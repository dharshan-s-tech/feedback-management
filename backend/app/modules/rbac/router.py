from __future__ import annotations
import secrets
import uuid
from typing import Iterable, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.deps import (
    CLIENT_PERMISSIONS,
    assert_can_grant,
    assert_hierarchy_authority,
    get_effective_role_and_permissions,
    get_session_user,
    has_any,
    require_permission,
    project_access_label,
    require_staff,
)
from app.core.options import (
    ARCHETYPES,
    AVAILABILITIES,
    COMMENT_VISIBILITIES,
    SCAN_VERDICTS,
    STATUS_TONES,
    PROJECT_STATUSES,
    SENIORITIES,
    SEVERITIES,
    SPACE_TYPES,
    TAXONOMY_VISIBILITIES,
    TEAM_TYPES,
    TICKET_SOURCES,
    as_list,
    one_of,
    upload_types,
)
from app.core.permissions import PERMISSION_GROUPS, describe, describe_all
from app.core.security import NewPassword, hash_password_async
from app.core.sanitizer import Trimmed
from app.db.session import get_db
from app.models import Permission, Project, ProjectMembership, ProjectTeam, Role, Team, TeamMembership, Ticket, User, WorkflowStatus
from app.modules.auth.router import _clean_username, _generate_unique_username
from app.modules.auth.two_factor import record_two_factor_change
from app.services import two_factor
from app.services.audit_service import record_audit
from app.services.project_flag_service import sync_project_flags

router = APIRouter(prefix="/rbac", tags=["Dynamic RBAC, Users & Teams"])


class RoleCreate(BaseModel):
    slug: Trimmed = Field(..., min_length=2, max_length=64)
    name: Trimmed = Field(..., min_length=2, max_length=120)
    description: Optional[str] = None
    dashboard_archetype: str = Field("developer", pattern=one_of(ARCHETYPES))
    ticket_form_mode: str = Field("developer", pattern=one_of(ARCHETYPES))
    hierarchy_rank: int = Field(30, ge=1, le=99)
    permission_keys: List[str] = Field(default_factory=list)


class RoleUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=120)
    description: Optional[str] = None
    dashboard_archetype: Optional[str] = Field(None, pattern=one_of(ARCHETYPES))
    ticket_form_mode: Optional[str] = Field(None, pattern=one_of(ARCHETYPES))
    hierarchy_rank: Optional[int] = Field(None, ge=1, le=99)
    permission_keys: Optional[List[str]] = None
    is_active: Optional[bool] = None


class UserCreate(BaseModel):
    name: Trimmed = Field(..., min_length=2, max_length=120)
    username: Optional[Trimmed] = Field(None, min_length=3, max_length=64)
    email: EmailStr
    password: Optional[NewPassword] = None  # omitted = generate a one-time password
    role_id: uuid.UUID
    seniority: str = Field("junior", pattern=one_of(SENIORITIES))
    reports_to_id: Optional[uuid.UUID] = None
    shift: Trimmed = Field("Standard", min_length=1, max_length=80)
    availability: str = Field("available", pattern=one_of(AVAILABILITIES))
    backup_assignee_id: Optional[uuid.UUID] = None


class UserUpdate(BaseModel):
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=120)
    username: Optional[Trimmed] = Field(None, min_length=3, max_length=64)
    role_id: Optional[uuid.UUID] = None
    seniority: Optional[str] = Field(None, pattern=one_of(SENIORITIES))
    reports_to_id: Optional[uuid.UUID] = None
    shift: Optional[Trimmed] = Field(None, min_length=1, max_length=80)
    availability: Optional[str] = Field(None, pattern=one_of(AVAILABILITIES))
    backup_assignee_id: Optional[uuid.UUID] = None
    is_active: Optional[bool] = None
    granted_permissions: Optional[List[str]] = None  # on top of the role


async def _assert_role_editable(db: AsyncSession, actor: User, rank: int, permission_keys: List[str]) -> None:
    """role:manage holders below Super Admin only shape roles beneath them, from permissions they hold."""
    if actor.role.slug != "super_admin":
        assert_hierarchy_authority(actor, rank)
        await assert_can_grant(db, actor, permission_keys)


def _assert_client_boundary(archetype: str, permission_keys: List[str]) -> None:
    if archetype == "client":
        extra = sorted(set(permission_keys) - CLIENT_PERMISSIONS)
        if extra:
            raise HTTPException(status_code=400, detail=f"Client roles cannot hold staff permissions: {describe_all(extra)}")


async def _assert_staff(
    db: AsyncSession, *user_ids: Optional[uuid.UUID], unchanged: Iterable[Optional[uuid.UUID]] = ()
) -> None:
    """
    Managers, backups, team leads and members must be active staff accounts.
    `unchanged` lists references already stored, so a colleague who has since left does not block an edit.
    """
    wanted = {uid for uid in user_ids if uid} - set(unchanged)
    if not wanted:
        return
    found = (
        await db.execute(
            select(func.count(User.id))
            .join(Role, User.role_id == Role.id)
            .where(User.id.in_(wanted), User.is_active.is_(True), Role.dashboard_archetype != "client")
        )
    ).scalar_one()
    if found != len(wanted):
        raise HTTPException(status_code=400, detail="Referenced user not found, inactive, or not a staff account")


async def _assert_super_admin_remains(db: AsyncSession, target: User) -> None:
    others = (
        await db.execute(
            select(func.count(User.id))
            .join(Role, User.role_id == Role.id)
            .where(Role.slug == "super_admin", User.is_active.is_(True), User.id != target.id)
        )
    ).scalar_one()
    if others == 0:
        raise HTTPException(status_code=400, detail="At least one active Super Admin must remain")


class TeamCreate(BaseModel):
    name: Trimmed = Field(..., min_length=2, max_length=120)
    team_type: str = Field("developer", pattern=one_of(TEAM_TYPES))
    description: Optional[str] = None
    lead_user_id: Optional[uuid.UUID] = None
    member_user_ids: List[uuid.UUID] = Field(default_factory=list)


class TeamUpdate(BaseModel):
    member_user_ids: Optional[List[uuid.UUID]] = None  # leaving it out keeps the members
    lead_user_id: Optional[uuid.UUID] = None  # null removes the lead, leaving it out keeps it
    name: Optional[Trimmed] = Field(None, min_length=2, max_length=120)
    team_type: Optional[str] = Field(None, pattern=one_of(TEAM_TYPES))
    description: Optional[str] = None


class TeamMembersUpdate(TeamUpdate):
    member_user_ids: List[uuid.UUID]


def _may_manage(actor: User, rank: int, target: Optional[User] = None) -> bool:
    try:
        assert_hierarchy_authority(actor, rank, target)
    except HTTPException:
        return False
    return True


async def _set_granted_permissions(
    db: AsyncSession, actor: User, target: User, role: Role, keys: List[str]
) -> dict[str, List[str]]:
    """Personal permissions follow the rules for roles: known keys, held by the actor, never staff keys for clients."""
    wanted, before = set(keys), set(target.granted_permissions)
    known = set((await db.execute(select(Permission.key).where(Permission.key.in_(wanted)))).scalars())
    if wanted - known:
        raise HTTPException(status_code=400, detail=f"Unknown permissions: {', '.join(sorted(wanted - known))}")
    _assert_client_boundary(role.dashboard_archetype, sorted(wanted))
    # Permissions the person already has may stay, whoever edits the account
    await assert_can_grant(db, actor, wanted - before)
    target.granted_permissions = sorted(wanted)
    return {"permissions_added": sorted(wanted - before), "permissions_removed": sorted(before - wanted)}


async def _assert_no_reporting_loop(db: AsyncSession, target: User, manager_id: uuid.UUID) -> None:
    seen = {target.id}
    current: Optional[uuid.UUID] = manager_id
    while current:
        if current in seen:
            raise HTTPException(status_code=400, detail="This would make two people report to each other")
        seen.add(current)
        current = (await db.execute(select(User.reports_to_id).where(User.id == current))).scalar_one_or_none()


@router.get("/options")
async def list_options(_: User = Depends(get_session_user)):
    """Fixed choices for forms, so the interface never keeps its own copy."""
    return {
        "archetypes": as_list(ARCHETYPES),
        "seniorities": as_list(SENIORITIES),
        "availabilities": as_list(AVAILABILITIES),
        "team_types": as_list(TEAM_TYPES),
        "project_statuses": as_list(PROJECT_STATUSES),
        "ticket_sources": as_list(TICKET_SOURCES),
        "space_types": as_list(SPACE_TYPES),
        "severities": as_list(SEVERITIES),
        "taxonomy_visibilities": as_list(TAXONOMY_VISIBILITIES),
        "comment_visibilities": as_list(COMMENT_VISIBILITIES),
        "status_tones": as_list(STATUS_TONES),
        "scan_verdicts": as_list(SCAN_VERDICTS),
        "upload_types": as_list(upload_types(settings.ALLOWED_UPLOAD_MIME_TYPES)),
        "shift_suggestions": [{"value": s, "label": s} for s in settings.SHIFT_SUGGESTIONS],
        "sla_max_minutes": settings.SLA_MAX_MINUTES,
        "version": settings.VERSION,
    }


@router.get("/permissions")
async def list_permissions(
    _: User = Depends(require_staff),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Permission).order_by(Permission.category, Permission.key))
    return {
        "data": [
            {
                "id": str(p.id),
                "key": p.key,
                "category": PERMISSION_GROUPS.get(p.category, p.category),
                "description": describe(p.key, p.description),
            }
            for p in res.scalars().all()
        ]
    }


@router.get("/roles")
async def list_roles(
    actor: User = Depends(require_staff),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Role).order_by(Role.hierarchy_rank.desc(), Role.name.asc()))
    return {
        "data": [
            {
                "id": str(r.id),
                "slug": r.slug,
                "name": r.name,
                "description": r.description,
                "dashboard_archetype": r.dashboard_archetype,
                "ticket_form_mode": r.ticket_form_mode,
                "hierarchy_rank": r.hierarchy_rank,
                "is_system_default": r.is_system_default,
                "is_active": r.is_active,
                "permissions": [p.key for p in r.permissions],
                "project_access": project_access_label(r),
                "can_manage": _may_manage(actor, r.hierarchy_rank),  # below the caller: may be assigned and edited
            }
            for r in res.scalars().all()
        ]
    }


@router.post("/roles", status_code=status.HTTP_201_CREATED)
async def create_role(
    payload: RoleCreate,
    actor: User = Depends(require_permission("role:manage")),
    db: AsyncSession = Depends(get_db),
):
    await _assert_role_editable(db, actor, payload.hierarchy_rank, payload.permission_keys)
    _assert_client_boundary(payload.dashboard_archetype, payload.permission_keys)
    clean_slug = payload.slug.strip().lower().replace(" ", "_")
    dup = await db.execute(select(Role).where(Role.slug == clean_slug))
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"A role with the identifier '{clean_slug}' already exists")

    perms_res = await db.execute(select(Permission).where(Permission.key.in_(payload.permission_keys)))
    perms = list(perms_res.scalars().all())

    role = Role(
        slug=clean_slug,
        name=payload.name.strip(),
        description=payload.description,
        dashboard_archetype=payload.dashboard_archetype,
        ticket_form_mode=payload.ticket_form_mode,
        hierarchy_rank=payload.hierarchy_rank,
        is_system_default=False,
        permissions=perms,
    )
    db.add(role)
    await db.flush()
    await record_audit(
        db,
        actor=actor,
        action="role.created",
        entity_type="role",
        entity_id=str(role.id),
        what_changed=f"Created role '{role.name}' (account type: {ARCHETYPES[role.dashboard_archetype]}, access level: {role.hierarchy_rank})",
        details={"permissions": [p.key for p in perms]},
    )
    await db.commit()
    return {"status": "success", "role": {"id": str(role.id), "slug": role.slug, "name": role.name}}


@router.patch("/roles/{role_id}")
async def update_role(
    role_id: uuid.UUID,
    payload: RoleUpdate,
    actor: User = Depends(require_permission("role:manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Role).where(Role.id == role_id))
    role = res.scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.slug == "super_admin" and payload.is_active is False:
        raise HTTPException(status_code=400, detail="Cannot deactivate Super Admin role")
    if role.slug == "super_admin" and actor.role.slug != "super_admin":
        raise HTTPException(status_code=403, detail="Only a Super Admin can edit the Super Admin role")
    # Permissions the role already has may stay, whoever edits it
    added = set(payload.permission_keys or []) - {p.key for p in role.permissions}
    await _assert_role_editable(db, actor, max(role.hierarchy_rank, payload.hierarchy_rank or 0), sorted(added))

    archetype = payload.dashboard_archetype or role.dashboard_archetype
    if (archetype == "client") != (role.dashboard_archetype == "client"):
        raise HTTPException(
            status_code=400, detail="A role cannot be switched between client and staff; create a new role instead"
        )
    if role.is_system_default and archetype != role.dashboard_archetype:
        raise HTTPException(status_code=400, detail="The account type of a built-in role cannot be changed")
    _assert_client_boundary(archetype, payload.permission_keys or [])

    if payload.name is not None:
        role.name = payload.name.strip()
    if "description" in payload.model_fields_set:
        role.description = payload.description
    if payload.dashboard_archetype is not None and role.slug != "super_admin":
        role.dashboard_archetype = payload.dashboard_archetype
    if payload.ticket_form_mode is not None:
        role.ticket_form_mode = payload.ticket_form_mode
    if payload.hierarchy_rank is not None and role.slug != "super_admin":
        role.hierarchy_rank = payload.hierarchy_rank
    if payload.is_active is not None:
        role.is_active = payload.is_active
    if payload.permission_keys is not None and role.slug != "super_admin":
        perms_res = await db.execute(select(Permission).where(Permission.key.in_(payload.permission_keys)))
        role.permissions = list(perms_res.scalars().all())

    await record_audit(
        db,
        actor=actor,
        action="role.updated",
        entity_type="role",
        entity_id=str(role.id),
        what_changed=f"Updated role '{role.name}'",
        details={"permissions": [p.key for p in role.permissions]},
    )
    await db.commit()
    return {"status": "success", "id": str(role.id)}


@router.delete("/roles/{role_id}")
async def delete_role(
    role_id: uuid.UUID,
    actor: User = Depends(require_permission("role:manage")),
    db: AsyncSession = Depends(get_db),
):
    role = (await db.execute(select(Role).where(Role.id == role_id))).scalar_one_or_none()
    if not role:
        raise HTTPException(status_code=404, detail="Role not found")
    if role.is_system_default:
        raise HTTPException(status_code=400, detail="Built-in roles cannot be deleted")
    await _assert_role_editable(db, actor, role.hierarchy_rank, [])
    if (await db.execute(select(User.id).where(User.role_id == role.id).limit(1))).first():
        raise HTTPException(status_code=400, detail="People still have this role. Give them another one first")
    # Removing it would silently give those members their global role in the project
    if (await db.execute(select(ProjectMembership.id).where(ProjectMembership.project_role_id == role.id).limit(1))).first():
        raise HTTPException(status_code=400, detail="This role is still used for members of a project")
    await record_audit(
        db,
        actor=actor,
        action="role.deleted",
        entity_type="role",
        entity_id=str(role.id),
        what_changed=f"Deleted role '{role.name}'",
        details={"permissions": sorted(p.key for p in role.permissions)},
    )
    await db.execute(delete(Role).where(Role.id == role.id))
    await db.commit()
    return {"status": "success"}


@router.get("/users")
async def list_users(
    archetype: Optional[str] = Query(None),
    exclude_archetype: Optional[str] = Query(None, pattern=one_of(ARCHETYPES)),
    eligible_for_project_id: Optional[uuid.UUID] = Query(None, description="Only people who can still be assigned to it"),
    project_flag: Optional[int] = Query(None, ge=1, description="Only people of this project"),
    include_inactive: bool = Query(False),
    actor: User = Depends(require_staff),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(User).join(Role, User.role_id == Role.id)
    if not include_inactive:
        stmt = stmt.where(User.is_active.is_(True))
    if archetype:
        stmt = stmt.where(Role.dashboard_archetype == archetype)
    if exclude_archetype:
        stmt = stmt.where(Role.dashboard_archetype != exclude_archetype)
    if eligible_for_project_id:
        space = select(Project.space_type).where(Project.id == eligible_for_project_id).scalar_subquery()
        members = select(ProjectMembership.user_id).where(ProjectMembership.project_id == eligible_for_project_id)
        stmt = stmt.where(User.id.not_in(members), or_(space == "external", Role.dashboard_archetype != "client"))
    if project_flag is not None:
        stmt = stmt.where(User.project_flags.contains([project_flag]))
    stmt = stmt.order_by(Role.hierarchy_rank.desc(), User.name.asc())
    users = (await db.execute(stmt)).scalars().all()

    # Compute active open ticket counts per action_owner
    counts = {
        owner_id: open_count
        for owner_id, open_count in (
            await db.execute(
                select(Ticket.action_owner_id, func.count(Ticket.id))
                .join(WorkflowStatus, Ticket.status_id == WorkflowStatus.id)
                .where(
                    Ticket.is_deleted.is_(False),
                    WorkflowStatus.is_closed.is_(False),
                    Ticket.action_owner_id.is_not(None),
                )
                .group_by(Ticket.action_owner_id)
            )
        ).all()
    }

    user_name_map = {u.id: u.name for u in users}
    _, perms = await get_effective_role_and_permissions(db, actor)
    manages = has_any(actor, perms, "user:manage")
    sees_workload = manages or has_any(actor, perms, "team:view_workload")
    return {
        "data": [
            {
                "id": str(u.id),
                "name": u.name,
                "username": u.username,
                "email": u.email,
                "initials": u.initials,
                "seniority": u.seniority,
                "reports_to_id": str(u.reports_to_id) if u.reports_to_id else None,
                "reports_to_name": user_name_map.get(u.reports_to_id) if u.reports_to_id else None,
                "availability": u.availability,
                "shift": u.shift,
                "backup_assignee_id": str(u.backup_assignee_id) if u.backup_assignee_id else None,
                "backup_assignee_name": user_name_map.get(u.backup_assignee_id) if u.backup_assignee_id else None,
                "active_tickets": counts.get(u.id, 0) if sees_workload else None,
                "is_active": u.is_active,
                "pending_approval": u.pending_approval,
                "two_factor_enabled": u.totp_enabled if manages else None,
                "last_active_at": u.last_active_at.isoformat() if manages and u.last_active_at else None,
                "can_manage": _may_manage(actor, u.role.hierarchy_rank, u),
                "granted_permissions": u.granted_permissions if manages else [],
                "project_flags": u.project_flags,
                "role": {
                    "id": str(u.role.id),
                    "slug": u.role.slug,
                    "name": u.role.name,
                    "dashboard_archetype": u.role.dashboard_archetype,
                    "hierarchy_rank": u.role.hierarchy_rank,
                },
            }
            for u in users
        ]
    }


@router.post("/users", status_code=status.HTTP_201_CREATED)
async def create_user(
    payload: UserCreate,
    actor: User = Depends(require_permission("user:manage")),
    db: AsyncSession = Depends(get_db),
):
    clean_email = str(payload.email).lower().strip()
    dup = await db.execute(select(User).where(User.email == clean_email))
    if dup.scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"Email '{clean_email}' already registered")

    role_res = await db.execute(select(Role).where(Role.id == payload.role_id))
    target_role = role_res.scalar_one_or_none()
    if not target_role:
        raise HTTPException(status_code=404, detail="Role not found")

    if not target_role.is_active:
        raise HTTPException(status_code=400, detail="Role is deactivated")
    assert_hierarchy_authority(actor, target_role.hierarchy_rank)
    await assert_can_grant(db, actor, [p.key for p in target_role.permissions])
    await _assert_staff(db, payload.reports_to_id, payload.backup_assignee_id)

    parts = payload.name.strip().split()
    initials = "".join(p[0] for p in parts).upper()[:2] if parts else "US"
    username = await _generate_unique_username(db, clean_email, payload.username)
    temporary_password = None if payload.password else secrets.token_urlsafe(16)
    new_user = User(
        name=payload.name.strip(),
        username=username,
        email=clean_email,
        initials=initials,
        password_hash=await hash_password_async(payload.password or temporary_password),
        role_id=target_role.id,
        seniority=payload.seniority,
        reports_to_id=payload.reports_to_id,
        shift=payload.shift,
        availability=payload.availability,
        backup_assignee_id=payload.backup_assignee_id,
    )
    db.add(new_user)
    await db.flush()
    await record_audit(
        db,
        actor=actor,
        action="user.created",
        entity_type="user",
        entity_id=str(new_user.id),
        what_changed=f"Added {new_user.name} ({target_role.name}, seniority: {SENIORITIES.get(new_user.seniority, new_user.seniority)})",
    )
    await db.commit()
    # Shown once to the creating admin; only the hash is stored
    return {"status": "success", "user_id": str(new_user.id), "temporary_password": temporary_password}


@router.post("/users/{user_id}/reset-password")
async def admin_reset_password(
    user_id: uuid.UUID,
    actor: User = Depends(require_permission("user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Generates a one-time password for a user who cannot receive reset emails."""
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    assert_hierarchy_authority(actor, target.role.hierarchy_rank, target)
    # Whoever knows the password can sign in as this person
    _, target_permissions = await get_effective_role_and_permissions(db, target)
    await assert_can_grant(db, actor, target_permissions)

    temporary_password = secrets.token_urlsafe(16)
    target.password_hash = await hash_password_async(temporary_password)
    target.token_version += 1
    await record_audit(
        db,
        actor=actor,
        action="user.password_reset_by_admin",
        entity_type="user",
        entity_id=str(target.id),
        what_changed=f"Generated a temporary password for {target.name}",
    )
    await db.commit()
    return {"status": "success", "temporary_password": temporary_password}


@router.post("/users/{user_id}/reset-2fa")
async def admin_reset_two_factor(
    user_id: uuid.UUID,
    actor: User = Depends(require_permission("user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """For users who lost both their phone and their recovery codes. Signs them out everywhere."""
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == actor.id:
        raise HTTPException(status_code=400, detail="Turn off your own two-factor sign-in from your profile")
    assert_hierarchy_authority(actor, target.role.hierarchy_rank, target)
    if not target.totp_enabled:
        raise HTTPException(status_code=400, detail="Two-factor sign-in is not on for this user")
    two_factor.clear(target)
    target.token_version += 1
    await record_two_factor_change(
        db,
        actor=actor,
        user=target,
        action="user.two_factor_reset_by_admin",
        summary="Two-factor sign-in was reset by an administrator",
    )
    await db.commit()
    return {"status": "success"}


@router.patch("/users/{user_id}")
async def update_user(
    user_id: uuid.UUID,
    payload: UserUpdate,
    actor: User = Depends(require_permission("user:manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(User).where(User.id == user_id))
    target = res.scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")

    assert_hierarchy_authority(actor, target.role.hierarchy_rank, target)
    await _assert_staff(
        db,
        payload.reports_to_id,
        payload.backup_assignee_id,
        unchanged=(target.reports_to_id, target.backup_assignee_id),
    )

    if payload.name is not None:
        target.name = payload.name.strip()
        parts = target.name.split()
        target.initials = "".join(p[0] for p in parts).upper()[:2] or "US"
    if payload.username is not None:
        clean_uname = _clean_username(payload.username)
        dup_u = (
            await db.execute(
                select(User.id).where(func.lower(User.username) == clean_uname, User.id != target.id)
            )
        ).scalar_one_or_none()
        if dup_u:
            raise HTTPException(status_code=400, detail=f"Username '{clean_uname}' is already taken")
        target.username = clean_uname
    new_role: Optional[Role] = None
    if payload.role_id is not None:
        r_res = await db.execute(select(Role).where(Role.id == payload.role_id))
        new_role = r_res.scalar_one_or_none()
        if not new_role:
            raise HTTPException(status_code=404, detail="Role not found")
        if new_role.id != target.role_id:
            if not new_role.is_active:
                raise HTTPException(status_code=400, detail="Role is deactivated")
            assert_hierarchy_authority(actor, new_role.hierarchy_rank)
            await assert_can_grant(db, actor, [p.key for p in new_role.permissions])
            if target.role.slug == "super_admin":
                await _assert_super_admin_remains(db, target)
        target.role_id = new_role.id
    details = None
    if payload.granted_permissions is not None:
        details = await _set_granted_permissions(db, actor, target, new_role or target.role, payload.granted_permissions)
    if payload.seniority is not None:
        target.seniority = payload.seniority
    if "reports_to_id" in payload.model_fields_set and payload.reports_to_id != target.reports_to_id:
        if payload.reports_to_id == target.id:
            raise HTTPException(status_code=400, detail="A user cannot report to themselves")
        if payload.reports_to_id:
            await _assert_no_reporting_loop(db, target, payload.reports_to_id)
        target.reports_to_id = payload.reports_to_id
    if payload.shift is not None:
        target.shift = payload.shift
    if payload.availability is not None:
        target.availability = payload.availability
    if "backup_assignee_id" in payload.model_fields_set:
        if payload.backup_assignee_id == target.id:
            raise HTTPException(status_code=400, detail="A user cannot be their own backup")
        target.backup_assignee_id = payload.backup_assignee_id
    if payload.is_active is not None:
        if payload.is_active is False and target.role.slug == "super_admin":
            await _assert_super_admin_remains(db, target)
        target.is_active = payload.is_active
        if payload.is_active:
            target.pending_approval = False

    await record_audit(
        db,
        actor=actor,
        action="user.updated",
        entity_type="user",
        entity_id=str(target.id),
        what_changed=f"Updated user {target.name}",
        details=details,
    )
    await db.commit()
    return {"status": "success"}


@router.delete("/users/{user_id}")
async def delete_user(
    user_id: uuid.UUID,
    actor: User = Depends(require_permission("user:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Removes an account for good. Tickets, comments and the audit log keep the person's name."""
    target = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=404, detail="User not found")
    if target.id == actor.id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account")
    assert_hierarchy_authority(actor, target.role.hierarchy_rank, target)
    if target.role.slug == "super_admin":
        await _assert_super_admin_remains(db, target)
    owned = (await db.execute(select(func.count(Ticket.id)).where(Ticket.action_owner_id == target.id))).scalar_one()
    await record_audit(
        db,
        actor=actor,
        action="user.deleted",
        entity_type="user",
        entity_id=str(target.id),
        what_changed=f"Deleted user {target.name} ({target.role.name})",
        details={"tickets_left_unassigned": owned},
    )
    await db.execute(delete(User).where(User.id == target.id))
    await db.commit()
    return {"status": "success"}


async def _assert_team_name_is_free(db: AsyncSession, name: str, own_id: Optional[uuid.UUID] = None) -> None:
    stmt = select(Team.id).where(func.lower(Team.name) == name.strip().lower())
    if own_id:
        stmt = stmt.where(Team.id != own_id)
    if (await db.execute(stmt)).first():
        raise HTTPException(status_code=400, detail="Team name already exists")


@router.get("/teams")
async def list_teams(
    exclude_project_id: Optional[uuid.UUID] = Query(None, description="Leave out teams already attached to it"),
    project_flag: Optional[int] = Query(None, ge=1, description="Only teams of this project"),
    _: User = Depends(require_staff),
    db: AsyncSession = Depends(get_db),
):
    stmt = select(Team).where(Team.is_active.is_(True)).order_by(Team.name.asc())
    if exclude_project_id:
        attached = select(ProjectTeam.team_id).where(ProjectTeam.project_id == exclude_project_id)
        stmt = stmt.where(Team.id.not_in(attached))
    if project_flag is not None:
        stmt = stmt.where(Team.project_flags.contains([project_flag]))
    res = await db.execute(stmt)
    teams = res.scalars().all()
    return {
        "data": [
            {
                "id": str(t.id),
                "name": t.name,
                "team_type": t.team_type,
                "description": t.description,
                "lead_user_id": str(t.lead_user_id) if t.lead_user_id else None,
                "project_flags": t.project_flags,
                "members": [
                    {
                        "user_id": str(m.user_id),
                        "name": m.user.name,
                        "email": m.user.email,
                        "initials": m.user.initials,
                        "seniority": m.user.seniority,
                        "role_name": m.user.role.name,
                        "team_role": m.team_role,
                    }
                    for m in t.memberships
                ],
            }
            for t in teams
        ]
    }


@router.post("/teams", status_code=status.HTTP_201_CREATED)
async def create_team(
    payload: TeamCreate,
    actor: User = Depends(require_permission("team:manage")),
    db: AsyncSession = Depends(get_db),
):
    await _assert_team_name_is_free(db, payload.name)
    await _assert_staff(db, payload.lead_user_id, *payload.member_user_ids)

    team = Team(
        name=payload.name.strip(),
        team_type=payload.team_type,
        description=payload.description,
        lead_user_id=payload.lead_user_id,
    )
    db.add(team)
    await db.flush()

    member_ids = set(payload.member_user_ids)
    if payload.lead_user_id:
        member_ids.add(payload.lead_user_id)
    for uid in member_ids:
        db.add(
            TeamMembership(
                team_id=team.id,
                user_id=uid,
                team_role="lead" if uid == payload.lead_user_id else "member",
            )
        )

    await record_audit(
        db,
        actor=actor,
        action="team.created",
        entity_type="team",
        entity_id=str(team.id),
        what_changed=f"Created team '{team.name}' ({TEAM_TYPES.get(team.team_type, team.team_type)}, {len(member_ids)} members)",
    )
    await db.commit()
    return {"status": "success", "team_id": str(team.id)}


@router.patch("/teams/{team_id}")
async def update_team(
    team_id: uuid.UUID,
    payload: TeamUpdate,
    actor: User = Depends(require_permission("team:manage")),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(select(Team).where(Team.id == team_id))
    team = res.scalar_one_or_none()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    current_ids = {m.user_id for m in team.memberships}
    member_ids = current_ids if payload.member_user_ids is None else set(payload.member_user_ids)
    await _assert_staff(
        db,
        payload.lead_user_id,
        *member_ids,
        unchanged=[team.lead_user_id, *current_ids],
    )

    if payload.name is not None and payload.name.strip() != team.name:
        await _assert_team_name_is_free(db, payload.name, team.id)
        team.name = payload.name.strip()
    if payload.team_type is not None:
        team.team_type = payload.team_type
    if "description" in payload.model_fields_set:
        team.description = payload.description
    if "lead_user_id" in payload.model_fields_set:
        team.lead_user_id = payload.lead_user_id

    team.memberships.clear()
    await db.flush()

    if team.lead_user_id:
        member_ids = member_ids | {team.lead_user_id}
    for uid in member_ids:
        team.memberships.append(
            TeamMembership(
                team_id=team.id,
                user_id=uid,
                team_role="lead" if uid == team.lead_user_id else "member",
            )
        )

    await sync_project_flags(db)
    await record_audit(
        db,
        actor=actor,
        action="team.updated",
        entity_type="team",
        entity_id=str(team.id),
        what_changed=f"Updated team '{team.name}' ({len(member_ids)} members)",
    )
    await db.commit()
    return {"status": "success"}


@router.put("/teams/{team_id}/members")
async def replace_team_members(
    team_id: uuid.UUID,
    payload: TeamMembersUpdate,
    actor: User = Depends(require_permission("team:manage")),
    db: AsyncSession = Depends(get_db),
):
    return await update_team(team_id, payload, actor, db)


@router.delete("/teams/{team_id}")
async def delete_team(
    team_id: uuid.UUID,
    actor: User = Depends(require_permission("team:manage")),
    db: AsyncSession = Depends(get_db),
):
    """Members lose the project access they had through this team. Tickets stay, without a team."""
    team = (await db.execute(select(Team).where(Team.id == team_id))).scalar_one_or_none()
    if not team:
        raise HTTPException(status_code=404, detail="Team not found")
    await record_audit(
        db,
        actor=actor,
        action="team.deleted",
        entity_type="team",
        entity_id=str(team.id),
        what_changed=f"Deleted team '{team.name}'",
        details={"member_ids": [str(m.user_id) for m in team.memberships]},
    )
    await db.execute(delete(Team).where(Team.id == team.id))
    await sync_project_flags(db)
    await db.commit()
    return {"status": "success"}
