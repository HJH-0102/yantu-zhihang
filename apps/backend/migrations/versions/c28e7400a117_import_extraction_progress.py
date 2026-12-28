"""add import extraction progress

Revision ID: c28e7400a117
Revises: 93c7b2e1f004
Create Date: 2026-07-20 02:10:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c28e7400a117"
down_revision: Union[str, None] = "93c7b2e1f004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("import_tasks", sa.Column("extraction_progress", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    op.drop_column("import_tasks", "extraction_progress")
