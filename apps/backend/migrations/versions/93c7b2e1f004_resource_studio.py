"""personalized multi-agent resource studio

Revision ID: 93c7b2e1f004
Revises: 6f8d21ce704a
Create Date: 2026-07-18 05:10:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "93c7b2e1f004"
down_revision: Union[str, None] = "6f8d21ce704a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "resource_bundles",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("knowledge_point_id", sa.Integer(), nullable=True),
        sa.Column("run_id", sa.Integer(), nullable=True),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("request_text", sa.Text(), nullable=False),
        sa.Column("goal", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False),
        sa.Column("current_stage", sa.String(length=120), nullable=False),
        sa.Column("requested_types_json", sa.JSON(), nullable=False),
        sa.Column("profile_snapshot_json", sa.JSON(), nullable=False),
        sa.Column("learning_path_json", sa.JSON(), nullable=False),
        sa.Column("verification_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"]),
        sa.ForeignKeyConstraint(["knowledge_point_id"], ["knowledge_points.id"]),
        sa.ForeignKeyConstraint(["run_id"], ["ai_runs.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    for column in ("user_id", "course_id", "knowledge_point_id", "run_id", "status"):
        op.create_index(op.f(f"ix_resource_bundles_{column}"), "resource_bundles", [column])
    op.create_table(
        "learning_resources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("bundle_id", sa.Integer(), nullable=False),
        sa.Column("resource_type", sa.String(length=60), nullable=False),
        sa.Column("title", sa.String(length=260), nullable=False),
        sa.Column("format", sa.String(length=40), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("agent_name", sa.String(length=100), nullable=False),
        sa.Column("content_json", sa.JSON(), nullable=False),
        sa.Column("citations_json", sa.JSON(), nullable=False),
        sa.Column("verification_json", sa.JSON(), nullable=False),
        sa.Column("feedback_json", sa.JSON(), nullable=False),
        sa.Column("usage_status", sa.String(length=40), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["bundle_id"], ["resource_bundles.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("bundle_id", "resource_type"),
    )
    for column in ("bundle_id", "resource_type", "status", "usage_status"):
        op.create_index(op.f(f"ix_learning_resources_{column}"), "learning_resources", [column])


def downgrade() -> None:
    for column in ("usage_status", "status", "resource_type", "bundle_id"):
        op.drop_index(op.f(f"ix_learning_resources_{column}"), table_name="learning_resources")
    op.drop_table("learning_resources")
    for column in ("status", "run_id", "knowledge_point_id", "course_id", "user_id"):
        op.drop_index(op.f(f"ix_resource_bundles_{column}"), table_name="resource_bundles")
    op.drop_table("resource_bundles")
