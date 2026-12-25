"""indexes for "only mine" and the email log

Revision ID: e9a1c3d5f780
Revises: d8f0b2c4e679
Create Date: 2026-12-25 04:00:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = "e9a1c3d5f780"
down_revision: Union[str, Sequence[str], None] = "d8f0b2c4e679"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("ix_tickets_raised_by_id", "tickets", ["raised_by_id"])
    op.create_index("ix_email_delivery_logs_created_at", "email_delivery_logs", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_email_delivery_logs_created_at", table_name="email_delivery_logs")
    op.drop_index("ix_tickets_raised_by_id", table_name="tickets")
