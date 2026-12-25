from __future__ import annotations
import uuid
from typing import Iterable, Optional, Set

import jwt
from fastapi import Cookie, Depends, Header, HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.postgresql import array
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.options import SPACE_TYPES
from app.core.permissions import describe, describe_all
from app.core.rate_limit import Limit, enforce_limit
from app.core.security import decode_token, is_token_revoked
from app.db.session import get_db
from app.models import (
    Permission,
    Project,
    ProjectMembership,
    ProjectTeam,
    Role,
    RolePermission,
    Team,
    TeamMembership,
    Ticket,
    User,
)
from app.services import two_factor


async def get_session_user(
    db: AsyncSession = Depends(get_db),
    access_token: Optional[str] = Cookie(default=None),
    authorization: Optional[str] = Header(default=None),
) -> User:
    token = access_token
    if not token and authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    try:
        payload = decode_token(token)
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    if payload.get("type") != "access":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type",
        )

    jti = payload.get("jti", "")
    if jti and await is_token_revoked(jti):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session revoked",
        )

    try:
        user_id = uuid.UUID(payload["sub"])
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid subject")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive",
        )
    if payload.get("ver", 0) != user.token_version:
        # Password change, reset or admin action invalidated every older session
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expired")
    return user


async def get_current_user(user: User = Depends(get_session_user)) -> User:
    """
    The signed-in user, for everything except the few routes needed to set up two-factor sign-in.
    Accounts that must use a second factor can do nothing else before they have one.
    """
    if two_factor.must_enrol(user):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Set up two-factor sign-in on your account to continue"
        )
    return user


def user_rate_limit(scope: str, max_requests: Limit):
    """Limit per account, so that people who share an internet address do not block each other."""

    async def _limiter(user: User = Depends(get_current_user)) -> None:
        await enforce_limit(scope, str(user.id), max_requests() if callable(max_requests) else max_requests)

    return _limiter


async def require_staff(user: User = Depends(get_current_user)) -> User:
    """Blocks client accounts from internal directories (users, roles, teams, providers)."""
    if user.role.dashboard_archetype == "client":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not available to client accounts")
    return user


# Everything a client role may ever do. Other permissions are ignored on client roles, however they got there.
CLIENT_PERMISSIONS = frozenset({"ticket:create_client", "ticket:comment_client", "survey:view", "export:excel"})


async def get_effective_role_and_permissions(
    db: AsyncSession,
    user: User,
    project_id: Optional[uuid.UUID] = None,
) -> tuple[Role, Set[str]]:
    """Returns (effective_role, permission_keys) considering optional per-project role override."""
    effective_role = user.role
    if project_id is not None:
        res = await db.execute(
            select(ProjectMembership).where(
                ProjectMembership.project_id == project_id,
                ProjectMembership.user_id == user.id,
            )
        )
        membership = res.scalar_one_or_none()
        if membership and membership.project_role_id:
            role_res = await db.execute(select(Role).where(Role.id == membership.project_role_id))
            override = role_res.scalar_one_or_none()
            # A project override can never lift a client account out of client isolation
            client_escape = (
                user.role.dashboard_archetype == "client"
                and override is not None
                and override.dashboard_archetype != "client"
            )
            if override and override.is_active and not client_escape:
                effective_role = override

    perms = {p.key for p in effective_role.permissions} if effective_role.is_active else set()
    if user.role.is_active:
        perms |= set(user.granted_permissions or [])
    if effective_role.dashboard_archetype == "client":
        perms &= CLIENT_PERMISSIONS
    return effective_role, perms


def open_spaces(user: User, role: Role, perms: Set[str]) -> Set[str]:
    """Spaces whose projects the user sees without being assigned. Clients always need an assignment."""
    return _open_spaces(user.role.slug, role.dashboard_archetype, perms)


def _open_spaces(slug: str, archetype: str, perms: Set[str]) -> Set[str]:
    if archetype == "client":
        return set()
    if slug == "super_admin" or "project:view_all" in perms:
        return set(SPACE_TYPES)
    return {space for space in SPACE_TYPES if f"project:view_{space}" in perms}


def project_access_label(role: Role) -> str:
    """Says in words which projects people with this role see. Follows the same rule as the access check."""
    spaces = _open_spaces(role.slug, role.dashboard_archetype, {p.key for p in role.permissions})
    if spaces == set(SPACE_TYPES):
        return "All projects"
    if spaces:
        return f"All {', '.join(SPACE_TYPES[s] for s in SPACE_TYPES if s in spaces)} projects"
    return "Assigned projects only"


def require_permission(perm_key: str):
    """Dependency factory verifying global role permission."""

    async def _checker(
        user: User = Depends(get_current_user),
        db: AsyncSession = Depends(get_db),
    ) -> User:
        _, perms = await get_effective_role_and_permissions(db, user)
        if perm_key not in perms and user.role.slug != "super_admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"You do not have permission for this: {describe(perm_key)}",
            )
        return user

    return _checker


async def check_project_permission(
    db: AsyncSession,
    user: User,
    project: Project,
    perm_key: Optional[str] = None,
) -> tuple[Role, Set[str]]:
    """Verifies user can access the project and optionally holds perm_key in that project."""
    role, perms = await get_effective_role_and_permissions(db, user, project.id)

    # Strict client space isolation: client dashboard users can NEVER access internal space
    if role.dashboard_archetype == "client" and project.space_type != "external":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Clients cannot open internal projects",
        )

    if project.space_type not in open_spaces(user, role, perms):
        # Must be explicitly assigned via membership or assigned team
        mem_res = await db.execute(
            select(ProjectMembership.id).where(
                ProjectMembership.project_id == project.id,
                ProjectMembership.user_id == user.id,
            )
        )
        direct_ok = mem_res.scalar_one_or_none() is not None

        team_ok = False
        if not direct_ok and role.dashboard_archetype != "client":
            team_res = await db.execute(
                select(ProjectTeam.team_id)
                .join(TeamMembership, TeamMembership.team_id == ProjectTeam.team_id)
                .where(
                    ProjectTeam.project_id == project.id,
                    TeamMembership.user_id == user.id,
                )
                .limit(1)  # a user may belong to several teams on the same project
            )
            team_ok = team_res.first() is not None

        if not direct_ok and not team_ok:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You are not assigned to this project",
            )

    if perm_key and perm_key not in perms and user.role.slug != "super_admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have permission for this in this project: {describe(perm_key)}",
        )

    return role, perms


async def get_accessible_projects_query(db: AsyncSession, user: User):
    """Returns SQLAlchemy select(Project) scoped strictly to user's space/membership/permissions."""
    role, perms = await get_effective_role_and_permissions(db, user)
    stmt = select(Project)

    if role.dashboard_archetype == "client":
        stmt = (
            stmt.join(ProjectMembership, ProjectMembership.project_id == Project.id)
            .where(
                ProjectMembership.user_id == user.id,
                Project.space_type == "external",
            )
        )
        return stmt

    spaces = open_spaces(user, role, perms)
    if spaces == set(SPACE_TYPES):
        return stmt

    member_proj_ids = select(ProjectMembership.project_id).where(ProjectMembership.user_id == user.id)
    team_proj_ids = (
        select(ProjectTeam.project_id)
        .join(TeamMembership, TeamMembership.team_id == ProjectTeam.team_id)
        .where(TeamMembership.user_id == user.id)
    )
    return stmt.where(
        or_(Project.space_type.in_(spaces), Project.id.in_(member_proj_ids), Project.id.in_(team_proj_ids))
    )


async def scope_to_projects(db: AsyncSession, user: User, stmt, project_column):
    """Limits log queries to accessible projects unless the user may see every project."""
    role, perms = await get_effective_role_and_permissions(db, user)
    if user.role.slug == "super_admin" or ("project:view_all" in perms and role.dashboard_archetype != "client"):
        return stmt
    accessible = await get_accessible_projects_query(db, user)
    return stmt.where(project_column.in_(accessible.with_only_columns(Project.id)))


def assert_hierarchy_authority(actor: User, target_role_rank: int, target_user: Optional[User] = None) -> None:
    """Validates hierarchy rank or direct reporting line for user/project delegation."""
    if actor.role.slug == "super_admin":
        return
    rank = actor.role.hierarchy_rank
    # A reporting line covers peers of equal rank, never someone who outranks the actor
    if target_user and target_user.reports_to_id == actor.id and target_role_rank <= rank:
        return
    if rank <= target_role_rank:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your access level is not high enough to manage or assign this person",
        )


async def assert_can_grant(db: AsyncSession, actor: User, permission_keys: Iterable[str]) -> None:
    """Nobody may hand out a permission they do not hold themselves."""
    if actor.role.slug == "super_admin":
        return
    _, held = await get_effective_role_and_permissions(db, actor)
    missing = sorted(set(permission_keys) - held)
    if missing:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You cannot give permissions you do not have yourself: {describe_all(missing)}",
        )


def has_any(user: User, perms: Set[str], *keys: str) -> bool:
    return user.role.slug == "super_admin" or any(k in perms for k in keys)


def assert_any_permission(user: User, perms: Set[str], *keys: str) -> None:
    if not has_any(user, perms, *keys):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"You do not have permission for this: {describe_all(keys)}",
        )


async def load_ticket_for_user(
    db: AsyncSession,
    user: User,
    ticket_id: uuid.UUID,
    perm_key: Optional[str] = None,
) -> tuple[Ticket, Project, Role, Set[str]]:
    """Loads a live ticket after project, permission and client-visibility checks."""
    row = (
        await db.execute(
            select(Ticket, Project)
            .join(Project, Ticket.project_id == Project.id)
            .where(Ticket.id == ticket_id, Ticket.is_deleted.is_(False))
        )
    ).first()
    if not row:
        raise HTTPException(status_code=404, detail="Ticket not found")
    ticket, project = row
    role, perms = await check_project_permission(db, user, project, perm_key)
    if role.dashboard_archetype == "client" and not ticket.is_client_visible:
        raise HTTPException(status_code=403, detail="This ticket is for staff only")
    return ticket, project, role, perms


def staff_with_access(project: Project):
    """Condition on User for active staff who can open the project. The same rule as check_project_permission."""
    keys = ["project:view_all", f"project:view_{project.space_type}"]
    staff_roles = select(Role.id).where(Role.dashboard_archetype != "client")
    open_roles = (
        select(Role.id)
        .outerjoin(RolePermission, RolePermission.role_id == Role.id)
        .outerjoin(Permission, Permission.id == RolePermission.permission_id)
        .where(or_(Role.slug == "super_admin", and_(Role.is_active.is_(True), Permission.key.in_(keys))))
    )
    members = select(ProjectMembership.user_id).where(ProjectMembership.project_id == project.id)
    team_members = (
        select(TeamMembership.user_id)
        .join(ProjectTeam, ProjectTeam.team_id == TeamMembership.team_id)
        .where(ProjectTeam.project_id == project.id)
    )
    return and_(
        User.is_active.is_(True),
        User.role_id.in_(staff_roles),
        or_(
            User.role_id.in_(open_roles),
            User.granted_permissions.has_any(array(keys)),
            User.id.in_(members),
            User.id.in_(team_members),
        ),
    )


async def validate_assignee(db: AsyncSession, user_id: uuid.UUID, project: Optional[Project] = None) -> User:
    """Ticket owners must be active staff accounts that can open the project."""
    owner = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not owner or not owner.is_active or owner.role.dashboard_archetype == "client":
        raise HTTPException(status_code=400, detail="Assignee must be an active staff user")
    if project and not (
        await db.execute(select(User.id).where(User.id == user_id, staff_with_access(project)))
    ).scalar_one_or_none():
        raise HTTPException(status_code=400, detail=f"{owner.name} cannot open {project.name}. Add them to the project first")
    return owner


async def validate_team(db: AsyncSession, team_id: uuid.UUID) -> Team:
    team = (await db.execute(select(Team).where(Team.id == team_id, Team.is_active.is_(True)))).scalar_one_or_none()
    if not team:
        raise HTTPException(status_code=400, detail="Team not found or inactive")
    return team
