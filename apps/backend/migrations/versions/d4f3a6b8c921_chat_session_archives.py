"""add archive state to assistant conversations"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "d4f3a6b8c921"
down_revision: Union[str, None] = "c28e7400a117"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("chat_sessions", sa.Column("archived_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f("ix_chat_sessions_archived_at"), "chat_sessions", ["archived_at"], unique=False)


def downgrade() -> None:
    op.drop_index(op.f("ix_chat_sessions_archived_at"), table_name="chat_sessions")
    op.drop_column("chat_sessions", "archived_at")
