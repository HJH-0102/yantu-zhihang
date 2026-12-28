"""question_candidates

Revision ID: eb361f35ab7a
Revises: 6abe9497ddc6
Create Date: 2026-07-18 10:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "eb361f35ab7a"
down_revision: Union[str, None] = "6abe9497ddc6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "question_candidates",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("course_id", sa.Integer(), nullable=False),
        sa.Column("knowledge_point_id", sa.Integer(), nullable=False),
        sa.Column("search_query", sa.String(length=300), nullable=False),
        sa.Column("source_title", sa.String(length=300), nullable=False),
        sa.Column("source_url", sa.Text(), nullable=False),
        sa.Column("source_domain", sa.String(length=160), nullable=False),
        sa.Column("source_excerpt", sa.Text(), nullable=False),
        sa.Column("source_official", sa.Boolean(), nullable=False),
        sa.Column("extraction_mode", sa.String(length=50), nullable=False),
        sa.Column("stem", sa.Text(), nullable=False),
        sa.Column("options_json", sa.JSON(), nullable=False),
        sa.Column("answer_json", sa.JSON(), nullable=False),
        sa.Column("explanation", sa.Text(), nullable=False),
        sa.Column("option_analysis_json", sa.JSON(), nullable=False),
        sa.Column("difficulty", sa.Float(), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("verification_status", sa.String(length=40), nullable=False),
        sa.Column("ai_model", sa.String(length=80), nullable=False),
        sa.Column("imported_question_id", sa.Integer(), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["course_id"], ["courses.id"]),
        sa.ForeignKeyConstraint(["knowledge_point_id"], ["knowledge_points.id"]),
        sa.ForeignKeyConstraint(["imported_question_id"], ["questions.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_question_candidates_course_id"), "question_candidates", ["course_id"])
    op.create_index(op.f("ix_question_candidates_knowledge_point_id"), "question_candidates", ["knowledge_point_id"])
    op.create_index(op.f("ix_question_candidates_source_domain"), "question_candidates", ["source_domain"])
    op.create_index(op.f("ix_question_candidates_verification_status"), "question_candidates", ["verification_status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_question_candidates_verification_status"), table_name="question_candidates")
    op.drop_index(op.f("ix_question_candidates_source_domain"), table_name="question_candidates")
    op.drop_index(op.f("ix_question_candidates_knowledge_point_id"), table_name="question_candidates")
    op.drop_index(op.f("ix_question_candidates_course_id"), table_name="question_candidates")
    op.drop_table("question_candidates")
