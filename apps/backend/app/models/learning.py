from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class ProfileDimension(TimestampMixin, Base):
    __tablename__ = "profile_dimensions"
    __table_args__ = (UniqueConstraint("user_id", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    key: Mapped[str] = mapped_column(String(80), index=True)
    value_json: Mapped[Any] = mapped_column(JSON)
    confidence: Mapped[float] = mapped_column(Float, default=0.5)
    evidences: Mapped[list["ProfileEvidence"]] = relationship(
        back_populates="dimension", cascade="all, delete-orphan"
    )


class ProfileEvidence(TimestampMixin, Base):
    __tablename__ = "profile_evidence"

    id: Mapped[int] = mapped_column(primary_key=True)
    dimension_id: Mapped[int] = mapped_column(ForeignKey("profile_dimensions.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(50))
    source_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    description: Mapped[str] = mapped_column(Text)
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    dimension: Mapped[ProfileDimension] = relationship(back_populates="evidences")


class ProfileHistory(TimestampMixin, Base):
    __tablename__ = "profile_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    dimension_key: Mapped[str] = mapped_column(String(80), index=True)
    old_value_json: Mapped[Any] = mapped_column(JSON)
    new_value_json: Mapped[Any] = mapped_column(JSON)
    reason: Mapped[str] = mapped_column(String(240))
    source_type: Mapped[str] = mapped_column(String(50), default="system")


class LearningEvidenceEvent(TimestampMixin, Base):
    """A normalized learning signal consumed by diagnosis and planning."""

    __tablename__ = "learning_evidence_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    source_type: Mapped[str] = mapped_column(String(50), index=True)
    source_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True, index=True)
    knowledge_point_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_points.id"), nullable=True, index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("plan_tasks.id"), nullable=True, index=True)
    summary: Mapped[str] = mapped_column(String(300))
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), index=True)


class LearningDecision(TimestampMixin, Base):
    """Auditable before/after record for an adaptive planning decision."""

    __tablename__ = "learning_decisions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    plan_id: Mapped[int | None] = mapped_column(ForeignKey("plans.id"), nullable=True, index=True)
    decision_type: Mapped[str] = mapped_column(String(50), index=True)
    trigger_type: Mapped[str] = mapped_column(String(50), index=True)
    trigger_summary: Mapped[str] = mapped_column(String(300))
    before_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    after_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    evidence_event_ids_json: Mapped[list[int]] = mapped_column(JSON, default=list)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(30), default="proposed", index=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Course(TimestampMixin, Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    category: Mapped[str] = mapped_column(String(60), default="专业课")
    exam_subject_code: Mapped[str | None] = mapped_column(String(30), nullable=True)
    color: Mapped[str] = mapped_column(String(20), default="#5b8cff")
    icon: Mapped[str] = mapped_column(String(40), default="book")
    archived: Mapped[bool] = mapped_column(Boolean, default=False)
    chapters: Mapped[list["Chapter"]] = relationship(back_populates="course")


class Chapter(TimestampMixin, Base):
    __tablename__ = "chapters"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("chapters.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(180))
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    course: Mapped[Course] = relationship(back_populates="chapters")


class KnowledgePoint(TimestampMixin, Base):
    __tablename__ = "knowledge_points"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id"), index=True)
    name: Mapped[str] = mapped_column(String(180), index=True)
    definition: Mapped[str] = mapped_column(Text)
    importance: Mapped[float] = mapped_column(Float, default=0.5)
    difficulty: Mapped[float] = mapped_column(Float, default=0.5)
    exam_frequency: Mapped[float] = mapped_column(Float, default=0.5)
    source_summary: Mapped[str] = mapped_column(String(300), default="本地课程资料")
    status: Mapped[str] = mapped_column(String(30), default="active")


class KnowledgeEdge(TimestampMixin, Base):
    __tablename__ = "knowledge_edges"
    __table_args__ = (UniqueConstraint("source_point_id", "target_point_id", "relation_type"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    source_point_id: Mapped[int] = mapped_column(ForeignKey("knowledge_points.id"), index=True)
    target_point_id: Mapped[int] = mapped_column(ForeignKey("knowledge_points.id"), index=True)
    relation_type: Mapped[str] = mapped_column(String(40))
    weight: Mapped[float] = mapped_column(Float, default=1.0)
    source_type: Mapped[str] = mapped_column(String(40), default="demo")


class MasteryState(TimestampMixin, Base):
    __tablename__ = "mastery_states"
    __table_args__ = (UniqueConstraint("user_id", "knowledge_point_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    knowledge_point_id: Mapped[int] = mapped_column(ForeignKey("knowledge_points.id"), index=True)
    mastery: Mapped[float] = mapped_column(Float, default=0.1)
    confidence: Mapped[float] = mapped_column(Float, default=0.2)
    last_practiced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    correct_count: Mapped[int] = mapped_column(Integer, default=0)


class Plan(TimestampMixin, Base):
    __tablename__ = "plans"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(30), default="active")
    source_type: Mapped[str] = mapped_column(String(40), default="manual")
    target_goal_id: Mapped[int | None] = mapped_column(ForeignKey("user_goals.id"), nullable=True)
    tasks: Mapped[list["PlanTask"]] = relationship(back_populates="plan")


class PlanTask(TimestampMixin, Base):
    __tablename__ = "plan_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey("plans.id"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("plan_tasks.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(220))
    task_type: Mapped[str] = mapped_column(String(50), default="study")
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True)
    chapter_id: Mapped[int | None] = mapped_column(ForeignKey("chapters.id"), nullable=True)
    knowledge_point_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_points.id"), nullable=True)
    estimated_minutes: Mapped[int] = mapped_column(Integer, default=30)
    actual_minutes: Mapped[int] = mapped_column(Integer, default=0)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    priority: Mapped[float] = mapped_column(Float, default=0.5)
    status: Mapped[str] = mapped_column(String(30), default="todo")
    completion_criteria: Mapped[str] = mapped_column(String(260), default="完成学习并记录结果")
    order_index: Mapped[int] = mapped_column(Integer, default=0)
    locked_from_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str] = mapped_column(Text, default="")
    plan: Mapped[Plan] = relationship(back_populates="tasks")


class StudySession(TimestampMixin, Base):
    __tablename__ = "study_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    task_id: Mapped[int | None] = mapped_column(ForeignKey("plan_tasks.id"), nullable=True)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    activity_type: Mapped[str] = mapped_column(String(50), default="study")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
