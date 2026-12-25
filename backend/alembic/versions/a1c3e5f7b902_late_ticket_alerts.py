"""alert once when a ticket passes its time limit

Revision ID: a1c3e5f7b902
Revises: f0b2d4e6a891
Create Date: 2026-12-25 20:45:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "a1c3e5f7b902"
down_revision: Union[str, Sequence[str], None] = "f0b2d4e6a891"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("sla_alerted_at", sa.DateTime(timezone=True), nullable=True))
    # No flood of emails about tickets that are late already
    op.execute("UPDATE tickets SET sla_alerted_at = now() WHERE sla_due_at <= now()")


def downgrade() -> None:
    op.drop_column("tickets", "sla_alerted_at")
