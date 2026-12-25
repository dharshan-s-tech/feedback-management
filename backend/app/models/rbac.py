from __future__ import annotations
import datetime
import uuid
from typing import Any, List, Optional

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Role(Base):
    __tablename__ = "roles"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    dashboard_archetype: Mapped[str] = mapped_column(
        String(32), nullable=False, default="developer"
    )  # admin | business_support | developer | client
    ticket_form_mode: Mapped[str] = mapped_column(
        String(32), nullable=False, default="developer"
    )  # admin | business_support | developer | client
    hierarchy_rank: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    is_system_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    permissions: Mapped[List["Permission"]] = relationship(
        secondary="role_permissions", back_populates="roles", lazy="selectin"
    )


class Permission(Base):
    __tablename__ = "permissions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(40), nullable=False, default="general")
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    roles: Mapped[List["Role"]] = relationship(
        secondary="role_permissions", back_populates="permissions"
    )


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True
    )


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    username: Mapped[Optional[str]] = mapped_column(String(64), unique=True, nullable=True, index=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, nullable=False, index=True)
    initials: Mapped[str] = mapped_column(String(8), nullable=False, default="US")
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("roles.id", ondelete="RESTRICT"), nullable=False
    )
    seniority: Mapped[str] = mapped_column(
        String(24), nullable=False, default="na"
    )  # lead | senior | junior | na
    reports_to_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    availability: Mapped[str] = mapped_column(
        String(24), nullable=False, default="available"
    )  # available | on_break | offline | on_leave
    shift: Mapped[str] = mapped_column(String(80), nullable=False, default="Standard")
    backup_assignee_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    # Permissions of this person on top of the role; only administrators can change them
    granted_permissions: Mapped[List[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    preferences: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    last_active_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Clients: news on their tickets after this moment is listed on the dashboard
    updates_seen_at: Mapped[Optional[datetime.datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    project_flags: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # False only for self-registered accounts that have not opened their confirmation link yet
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default="true")
    # Embedded in every JWT; incrementing it signs the user out everywhere
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    # Registered by themselves and not looked at by an administrator yet (otherwise inactive = deactivated)
    pending_approval: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    # Two-factor sign-in. The secret is set during enrolment and only counts once totp_enabled is true.
    totp_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    totp_secret_enc: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    totp_last_step: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)  # refuses replayed codes
    recovery_code_hashes: Mapped[List[str]] = mapped_column(JSONB, nullable=False, default=list, server_default="[]")
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    role: Mapped["Role"] = relationship("Role", lazy="selectin")
    reports_to: Mapped[Optional["User"]] = relationship(
        "User", remote_side=[id], foreign_keys=[reports_to_id]
    )
    backup_assignee: Mapped[Optional["User"]] = relationship(
        "User", remote_side=[id], foreign_keys=[backup_assignee_id]
    )


class Team(Base):
    __tablename__ = "teams"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    team_type: Mapped[str] = mapped_column(
        String(32), nullable=False, default="developer"
    )  # developer | business_support | admin | qa | mixed
    description: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    lead_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    project_flags: Mapped[list[int]] = mapped_column(JSONB, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    memberships: Mapped[List["TeamMembership"]] = relationship(
        "TeamMembership", back_populates="team", cascade="all, delete-orphan", lazy="selectin"
    )


class TeamMembership(Base):
    __tablename__ = "team_memberships"

    team_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    team_role: Mapped[str] = mapped_column(String(32), nullable=False, default="member")
    added_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    team: Mapped["Team"] = relationship("Team", back_populates="memberships")
    user: Mapped["User"] = relationship("User", lazy="selectin")
