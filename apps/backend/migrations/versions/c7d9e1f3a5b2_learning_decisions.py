"""auditable adaptive learning decisions

Revision ID: c7d9e1f3a5b2
Revises: f2a1c7d9e4b0
Create Date: 2026-09-02 02:35:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c7d9e1f3a5b2"
down_revision: Union[str, None] = "f2a1c7d9e4b0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if "learning_decisions" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "learning_decisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("plan_id", sa.Integer(), nullable=True),
        sa.Column("decision_type", sa.String(length=50), nullable=False),
        sa.Column("trigger_type", sa.String(length=50), nullable=False),
        sa.Column("trigger_summary", sa.String(length=300), nullable=False),
        sa.Column("before_json", sa.JSON(), nullable=False),
        sa.Column("after_json", sa.JSON(), nullable=False),
        sa.Column("evidence_event_ids_json", sa.JSON(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=30), nullable=False),
        sa.Column("confirmed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["plan_id"], ["plans.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("user_id", "plan_id", "decision_type", "trigger_type", "status"):
        op.create_index(op.f(f"ix_learning_decisions_{column}"), "learning_decisions", [column])


def downgrade() -> None:
    for column in ("status", "trigger_type", "decision_type", "plan_id", "user_id"):
        op.drop_index(op.f(f"ix_learning_decisions_{column}"), table_name="learning_decisions")
    op.drop_table("learning_decisions")
