"""normalize learning evidence events

Revision ID: f2a1c7d9e4b0
Revises: d4f3a6b8c921
Create Date: 2026-09-02 02:20:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "f2a1c7d9e4b0"
down_revision: Union[str, None] = "d4f3a6b8c921"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    if "learning_evidence_events" in sa.inspect(op.get_bind()).get_table_names():
        return
    op.create_table(
        "learning_evidence_events",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("source_type", sa.String(length=50), nullable=False),
        sa.Column("source_id", sa.String(length=80), nullable=True),
        sa.Column("course_id", sa.Integer(), nullable=True),
        sa.Column("knowledge_point_id", sa.Integer(), nullable=True),
        sa.Column("task_id", sa.Integer(), nullable=True),
        sa.Column("summary", sa.String(length=300), nullable=False),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"]),
        sa.ForeignKeyConstraint(["knowledge_point_id"], ["knowledge_points.id"]),
        sa.ForeignKeyConstraint(["task_id"], ["plan_tasks.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("user_id", "source_type", "source_id", "course_id", "knowledge_point_id", "task_id", "occurred_at"):
        op.create_index(op.f(f"ix_learning_evidence_events_{column}"), "learning_evidence_events", [column])


def downgrade() -> None:
    for column in ("occurred_at", "task_id", "knowledge_point_id", "course_id", "source_id", "source_type", "user_id"):
        op.drop_index(op.f(f"ix_learning_evidence_events_{column}"), table_name="learning_evidence_events")
    op.drop_table("learning_evidence_events")
