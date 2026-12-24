"""add ticket sla fields

Revision ID: d7a4c2e91f05
Revises: c3f9e1a48b21
Create Date: 2026-12-24 10:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d7a4c2e91f05"
down_revision: Union[str, Sequence[str], None] = "c3f9e1a48b21"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("sla_minutes", sa.Integer(), nullable=True))
    op.add_column("tickets", sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("sla_breached_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_tickets_sla_due_at"), "tickets", ["sla_due_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_tickets_sla_due_at"), table_name="tickets")
    op.drop_column("tickets", "sla_breached_at")
    op.drop_column("tickets", "sla_due_at")
    op.drop_column("tickets", "sla_minutes")
