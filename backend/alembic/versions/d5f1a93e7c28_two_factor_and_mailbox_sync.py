"""two-factor sign-in, mailbox connections and sync state

Revision ID: d5f1a93e7c28
Revises: c4e7b2d91a55
Create Date: 2026-12-24 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


revision: str = "d5f1a93e7c28"
down_revision: Union[str, Sequence[str], None] = "c4e7b2d91a55"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

USER_COLUMNS = [
    sa.Column("pending_approval", sa.Boolean(), nullable=False, server_default="false"),
    sa.Column("totp_enabled", sa.Boolean(), nullable=False, server_default="false"),
    sa.Column("totp_secret_enc", sa.Text(), nullable=True),
    sa.Column("totp_last_step", sa.BigInteger(), nullable=True),
    sa.Column("recovery_code_hashes", postgresql.JSONB(), nullable=False, server_default="[]"),
]
MAILBOX_COLUMNS = [
    sa.Column("last_success_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("last_error", sa.Text(), nullable=True),
    sa.Column("last_sync_count", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
    sa.Column("connection", postgresql.JSONB(), nullable=False, server_default="{}"),
    sa.Column("credentials_enc", sa.Text(), nullable=True),
    sa.Column("uid_validity", sa.BigInteger(), nullable=True),
    sa.Column("last_uid", sa.BigInteger(), nullable=True),
    sa.Column("sync_requested_at", sa.DateTime(timezone=True), nullable=True),
    sa.Column("sync_started_at", sa.DateTime(timezone=True), nullable=True),
]


def upgrade() -> None:
    for column in USER_COLUMNS:
        op.add_column("users", column.copy())
    # Inactive accounts that no administrator ever edited are still waiting for approval
    op.execute(
        "UPDATE users u SET pending_approval = true WHERE NOT u.is_active AND NOT EXISTS "
        "(SELECT 1 FROM audit_logs a WHERE a.action IN ('user.updated', 'user.created') AND a.entity_id = u.id::text)"
    )
    for column in MAILBOX_COLUMNS:
        op.add_column("source_mailboxes", column.copy())
    # Nothing was ever polled before, so "connected" was never true
    op.execute("UPDATE source_mailboxes SET last_sync_status = 'not_synced'")


def downgrade() -> None:
    op.execute("UPDATE source_mailboxes SET last_sync_status = 'connected'")
    for column in reversed(MAILBOX_COLUMNS):
        op.drop_column("source_mailboxes", column.name)
    for column in reversed(USER_COLUMNS):
        op.drop_column("users", column.name)
