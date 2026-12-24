"""merge ticket sla fields

Revision ID: a9c4e6f8b035
Revises: f7b3c5d9e024, d7a4c2e91f05
Create Date: 2026-12-24 11:45:00.000000

"""
from typing import Sequence, Union


revision: str = "a9c4e6f8b035"
down_revision: Union[str, Sequence[str], None] = ("f7b3c5d9e024", "d7a4c2e91f05")
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
