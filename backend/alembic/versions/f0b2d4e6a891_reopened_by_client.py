"""marker for tickets reopened by the client

Revision ID: f0b2d4e6a891
Revises: e9a1c3d5f780
Create Date: 2026-12-25 12:30:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "f0b2d4e6a891"
down_revision: Union[str, Sequence[str], None] = "e9a1c3d5f780"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("tickets", sa.Column("reopened_by_client", sa.Boolean(), nullable=False, server_default="false"))


def downgrade() -> None:
    op.drop_column("tickets", "reopened_by_client")
