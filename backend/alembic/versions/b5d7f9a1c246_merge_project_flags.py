"""merge project flags

Revision ID: b5d7f9a1c246
Revises: a9c4e6f8b035, e4b8c1f29a10
Create Date: 2026-12-24 17:30:00.000000

"""
from typing import Sequence, Union


revision: str = "b5d7f9a1c246"
down_revision: Union[str, Sequence[str], None] = ("a9c4e6f8b035", "e4b8c1f29a10")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
