"""links to files that are stored elsewhere, e.g. in OneDrive

Revision ID: b3d5f7a9c124
Revises: a1c3e5f7b902
Create Date: 2026-12-26 01:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "b3d5f7a9c124"
down_revision: Union[str, Sequence[str], None] = "a1c3e5f7b902"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("attachments", sa.Column("link_url", sa.Text(), nullable=True))
    op.alter_column("attachments", "storage_key", existing_type=sa.String(500), nullable=True)


def downgrade() -> None:
    op.execute("DELETE FROM attachments WHERE storage_key IS NULL")
    op.alter_column("attachments", "storage_key", existing_type=sa.String(500), nullable=False)
    op.drop_column("attachments", "link_url")
