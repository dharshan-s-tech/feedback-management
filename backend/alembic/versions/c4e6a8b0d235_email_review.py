"""sender of incoming emails, for the review of unknown senders and the limit per sender

Revision ID: c4e6a8b0d235
Revises: b3d5f7a9c124
Create Date: 2026-12-26 02:00:00.000000

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "c4e6a8b0d235"
down_revision: Union[str, Sequence[str], None] = "b3d5f7a9c124"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("email_delivery_logs", sa.Column("sender_email", sa.String(254), nullable=True))
    op.add_column("email_delivery_logs", sa.Column("sender_name", sa.String(120), nullable=True))
    op.create_index("ix_email_delivery_logs_sender_email", "email_delivery_logs", ["sender_email"])


def downgrade() -> None:
    op.drop_index("ix_email_delivery_logs_sender_email", table_name="email_delivery_logs")
    op.drop_column("email_delivery_logs", "sender_name")
    op.drop_column("email_delivery_logs", "sender_email")
