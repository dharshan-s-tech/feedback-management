"""add project slug column

Revision ID: c3f9e1a48b21
Revises: a8d3c9f12b40
Create Date: 2026-12-22 14:55:00.000000

"""
from typing import Sequence, Union
import re

from alembic import op
import sqlalchemy as sa


revision: str = "c3f9e1a48b21"
down_revision: Union[str, Sequence[str], None] = "a8d3c9f12b40"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _slugify(name: str) -> str:
    raw = (name or "").strip().lower()
    slug = re.sub(r"[^a-z0-9_-]+", "-", raw)
    slug = re.sub(r"-{2,}", "-", slug).strip("-_")
    return (slug or "project")[:150]


def upgrade() -> None:
    op.add_column("projects", sa.Column("slug", sa.String(length=160), nullable=True))

    bind = op.get_bind()
    rows = bind.execute(sa.text("SELECT id, code, name FROM projects ORDER BY created_at ASC")).fetchall()
    used: set[str] = set()
    for pid, code, name in rows:
        base = _slugify(name or code)
        candidate = base
        idx = 2
        while candidate in used:
            candidate = f"{base[:148 - len(str(idx))]}-{idx}"
            idx += 1
        used.add(candidate)
        bind.execute(sa.text("UPDATE projects SET slug = :s WHERE id = :id"), {"s": candidate, "id": pid})

    op.alter_column("projects", "slug", existing_type=sa.String(length=160), nullable=False)
    op.create_index(op.f("ix_projects_slug"), "projects", ["slug"], unique=True)


def downgrade() -> None:
    op.drop_index(op.f("ix_projects_slug"), table_name="projects")
    op.drop_column("projects", "slug")
