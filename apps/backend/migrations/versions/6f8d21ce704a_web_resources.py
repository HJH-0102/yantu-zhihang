"""web resources evidence ledger

Revision ID: 6f8d21ce704a
Revises: eb361f35ab7a
Create Date: 2026-07-18 12:00:00
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "6f8d21ce704a"
down_revision: Union[str, None] = "eb361f35ab7a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "web_resources",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("title", sa.String(length=400), nullable=False),
        sa.Column("excerpt", sa.Text(), nullable=False),
        sa.Column("source_name", sa.String(length=120), nullable=False),
        sa.Column("source_domain", sa.String(length=180), nullable=False),
        sa.Column("source_type", sa.String(length=60), nullable=False),
        sa.Column("official", sa.Boolean(), nullable=False),
        sa.Column("safety_status", sa.String(length=40), nullable=False),
        sa.Column("verification_status", sa.String(length=50), nullable=False),
        sa.Column("credibility_score", sa.Float(), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("content_hash", sa.String(length=128), nullable=False),
        sa.Column("search_query", sa.String(length=300), nullable=False),
        sa.Column("intent", sa.String(length=40), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("url"),
    )
    op.create_index(op.f("ix_web_resources_source_domain"), "web_resources", ["source_domain"])
    op.create_index(op.f("ix_web_resources_source_type"), "web_resources", ["source_type"])
    op.create_index(op.f("ix_web_resources_official"), "web_resources", ["official"])
    op.create_index(op.f("ix_web_resources_safety_status"), "web_resources", ["safety_status"])
    op.create_index(op.f("ix_web_resources_verification_status"), "web_resources", ["verification_status"])


def downgrade() -> None:
    op.drop_index(op.f("ix_web_resources_verification_status"), table_name="web_resources")
    op.drop_index(op.f("ix_web_resources_safety_status"), table_name="web_resources")
    op.drop_index(op.f("ix_web_resources_official"), table_name="web_resources")
    op.drop_index(op.f("ix_web_resources_source_type"), table_name="web_resources")
    op.drop_index(op.f("ix_web_resources_source_domain"), table_name="web_resources")
    op.drop_table("web_resources")
