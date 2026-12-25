"""status colours: open is red, work in progress is yellow, finished stays green

Only statuses that still have the old default colour change. Others were chosen by somebody.

Revision ID: d5f7b9c1e346
Revises: c4e6a8b0d235
Create Date: 2026-12-26 03:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "d5f7b9c1e346"
down_revision: Union[str, Sequence[str], None] = "c4e6a8b0d235"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "UPDATE workflow_statuses SET tone = 'danger' "
        "WHERE NOT is_closed AND lower(name) = 'open' AND tone IN ('info', 'warning')"
    )
    op.execute("UPDATE workflow_statuses SET tone = 'warning' WHERE NOT is_closed AND tone = 'info'")


def downgrade() -> None:
    op.execute("UPDATE workflow_statuses SET tone = 'info' WHERE NOT is_closed AND tone IN ('danger', 'warning')")
