from typing import Any

from sqlalchemy import Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class ResourceBundle(TimestampMixin, Base):
    __tablename__ = "resource_bundles"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    knowledge_point_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_points.id"), nullable=True, index=True)
    run_id: Mapped[int | None] = mapped_column(ForeignKey("ai_runs.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(240))
    request_text: Mapped[str] = mapped_column(Text)
    goal: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(40), default="queued", index=True)
    progress: Mapped[int] = mapped_column(Integer, default=0)
    current_stage: Mapped[str] = mapped_column(String(120), default="等待开始")
    requested_types_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    profile_snapshot_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    learning_path_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    verification_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    resources: Mapped[list["LearningResource"]] = relationship(
        back_populates="bundle", cascade="all, delete-orphan"
    )


class LearningResource(TimestampMixin, Base):
    __tablename__ = "learning_resources"
    __table_args__ = (UniqueConstraint("bundle_id", "resource_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    bundle_id: Mapped[int] = mapped_column(ForeignKey("resource_bundles.id"), index=True)
    resource_type: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(260))
    format: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(40), default="completed", index=True)
    agent_name: Mapped[str] = mapped_column(String(100))
    content_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    citations_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    verification_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    feedback_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    usage_status: Mapped[str] = mapped_column(String(40), default="unread", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    bundle: Mapped[ResourceBundle] = relationship(back_populates="resources")
