"""colour of ticket statuses

Revision ID: c6e8a0b2d357
Revises: b5d7f9a1c246
Create Date: 2026-12-25 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c6e8a0b2d357"
down_revision: Union[str, Sequence[str], None] = "b5d7f9a1c246"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("workflow_statuses", sa.Column("tone", sa.String(length=16), server_default="info", nullable=False))
    # Existing statuses keep the colours they had: green once closed, brown before
    op.execute("UPDATE workflow_statuses SET tone = 'success' WHERE is_closed")


def downgrade() -> None:
    op.drop_column("workflow_statuses", "tone")
