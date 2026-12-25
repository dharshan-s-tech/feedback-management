"""news for clients, quick replies, last activity

Revision ID: d8f0b2c4e679
Revises: c6e8a0b2d357
Create Date: 2026-12-25 01:30:00.000000

"""
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "d8f0b2c4e679"
down_revision: Union[str, Sequence[str], None] = "c6e8a0b2d357"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_active_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("users", sa.Column("updates_seen_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("tickets", sa.Column("client_updated_at", sa.DateTime(timezone=True), nullable=True))
    table = op.create_table(
        "quick_replies",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("title"),
    )
    # A start; they can be changed and deleted in the settings
    op.bulk_insert(
        table,
        [
            {"id": uuid.uuid4(), "title": "Investigating", "content": "We are looking into this and will update you soon."},
            {"id": uuid.uuid4(), "title": "Scheduled for next release", "content": "A fix is planned for the next release."},
            {"id": uuid.uuid4(), "title": "More information needed", "content": "We need more information from you. Please see the comments."},
        ],
    )


def downgrade() -> None:
    op.drop_table("quick_replies")
    op.drop_column("tickets", "client_updated_at")
    op.drop_column("users", "updates_seen_at")
    op.drop_column("users", "last_active_at")
