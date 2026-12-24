"""optional extra ticket field per module

Revision ID: e6a2b4c8d013
Revises: d5f1a93e7c28
Create Date: 2026-12-24 19:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "e6a2b4c8d013"
down_revision: Union[str, Sequence[str], None] = "d5f1a93e7c28"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("project_modules", sa.Column("detail_label", sa.String(80), nullable=True))
    # The ticket form used to ask this for every module whose name starts with "Subsites"
    op.execute(
        "UPDATE project_modules SET detail_label = 'Affected Office / State / URL' WHERE name ~* '^subsites\\M'"
    )


def downgrade() -> None:
    op.drop_column("project_modules", "detail_label")
