"""merge the project slug branch, personal permissions and new permission keys

Revision ID: f7b3c5d9e024
Revises: c3f9e1a48b21, e6a2b4c8d013
Create Date: 2026-12-24 21:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "f7b3c5d9e024"
down_revision: Union[str, Sequence[str], None] = ("c3f9e1a48b21", "e6a2b4c8d013")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_PERMISSIONS = {
    "project:delete": "Permanently delete projects with all their tickets and evidence",
    "project:view_internal": "View all Internal Space projects without explicit membership",
    "project:view_external": "View all External Space projects without explicit membership",
}


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("granted_permissions", postgresql.JSONB(), server_default="[]", nullable=False),
    )
    bind = op.get_bind()
    # A new installation has no roles yet; there the startup seed creates everything
    for key, description in NEW_PERMISSIONS.items():
        bind.execute(
            sa.text(
                "INSERT INTO permissions (id, key, category, description) "
                "SELECT gen_random_uuid(), CAST(:key AS varchar), 'projects', :description "
                "WHERE EXISTS (SELECT 1 FROM roles) "
                "AND NOT EXISTS (SELECT 1 FROM permissions WHERE key = CAST(:key AS varchar))"
            ),
            {"key": key, "description": description},
        )
        bind.execute(
            sa.text(
                "INSERT INTO role_permissions (role_id, permission_id) "
                "SELECT r.id, p.id FROM roles r, permissions p "
                "WHERE r.slug IN ('super_admin', 'admin') AND p.key = :key ON CONFLICT DO NOTHING"
            ),
            {"key": key},
        )
    # Development builds kept personal permissions among the display preferences
    op.execute(
        "UPDATE users SET granted_permissions = COALESCE((SELECT jsonb_agg(p.key ORDER BY p.key) FROM permissions p "
        "WHERE users.preferences->'granted_permissions' ? p.key), '[]'::jsonb), "
        "preferences = preferences - 'granted_permissions' WHERE preferences ? 'granted_permissions'"
    )
    # Every new project used to get this sentence as its client-facing status
    op.execute(
        "UPDATE projects SET health_summary = NULL WHERE health_summary = 'Project initialized and ready for triage.'"
    )


def downgrade() -> None:
    # The permission keys stay: a role may have been given them by hand, and older versions ignore them
    op.drop_column("users", "granted_permissions")
