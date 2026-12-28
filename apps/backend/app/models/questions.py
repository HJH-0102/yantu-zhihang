from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class Question(TimestampMixin, Base):
    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    chapter_id: Mapped[int | None] = mapped_column(ForeignKey("chapters.id"), nullable=True, index=True)
    type: Mapped[str] = mapped_column(String(50), index=True)
    stem: Mapped[str] = mapped_column(Text)
    options_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    answer_json: Mapped[Any] = mapped_column(JSON)
    explanation: Mapped[str] = mapped_column(Text)
    difficulty: Mapped[float] = mapped_column(Float, default=0.5, index=True)
    source_type: Mapped[str] = mapped_column(String(60), default="manual")
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    source_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    generated_by_ai: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_status: Mapped[str] = mapped_column(String(40), default="verified", index=True)
    confidence: Mapped[float] = mapped_column(Float, default=1.0)


class QuestionKnowledgePoint(Base):
    __tablename__ = "question_knowledge_points"

    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    knowledge_point_id: Mapped[int] = mapped_column(ForeignKey("knowledge_points.id"), primary_key=True)
    weight: Mapped[float] = mapped_column(Float, default=1.0)


class QuestionCandidate(TimestampMixin, Base):
    __tablename__ = "question_candidates"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    knowledge_point_id: Mapped[int] = mapped_column(ForeignKey("knowledge_points.id"), index=True)
    search_query: Mapped[str] = mapped_column(String(300))
    source_title: Mapped[str] = mapped_column(String(300))
    source_url: Mapped[str] = mapped_column(Text)
    source_domain: Mapped[str] = mapped_column(String(160), index=True)
    source_excerpt: Mapped[str] = mapped_column(Text)
    source_official: Mapped[bool] = mapped_column(Boolean, default=False)
    extraction_mode: Mapped[str] = mapped_column(String(50), default="generated_from_source")
    stem: Mapped[str] = mapped_column(Text)
    options_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    answer_json: Mapped[Any] = mapped_column(JSON)
    explanation: Mapped[str] = mapped_column(Text)
    option_analysis_json: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    difficulty: Mapped[float] = mapped_column(Float, default=0.5)
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    verification_status: Mapped[str] = mapped_column(String(40), default="ai_verified", index=True)
    ai_model: Mapped[str] = mapped_column(String(80), default="deepseek-v4-flash")
    imported_question_id: Mapped[int | None] = mapped_column(ForeignKey("questions.id"), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class PracticeSession(TimestampMixin, Base):
    __tablename__ = "practice_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    mode: Mapped[str] = mapped_column(String(50))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(30), default="active")
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Attempt(TimestampMixin, Base):
    __tablename__ = "attempts"
    __table_args__ = (UniqueConstraint("session_id", "question_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey("practice_sessions.id"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), index=True)
    answer_json: Mapped[Any] = mapped_column(JSON)
    correct: Mapped[bool] = mapped_column(Boolean)
    score: Mapped[float] = mapped_column(Float)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)
    hint_level: Mapped[int] = mapped_column(Integer, default=0)
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WrongRecord(TimestampMixin, Base):
    __tablename__ = "wrong_records"
    __table_args__ = (UniqueConstraint("user_id", "question_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), index=True)
    attempt_id: Mapped[int | None] = mapped_column(ForeignKey("attempts.id"), nullable=True)
    error_type: Mapped[str] = mapped_column(String(60), default="未分类", index=True)
    root_cause: Mapped[str] = mapped_column(Text, default="待诊断")
    review_status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    next_review_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    wrong_count: Mapped[int] = mapped_column(Integer, default=1)


class Exam(TimestampMixin, Base):
    __tablename__ = "exams"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    course_scope_json: Mapped[list[int]] = mapped_column(JSON, default=list)
    duration_minutes: Mapped[int] = mapped_column(Integer)
    total_score: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(40), default="published")
    settings_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class ExamQuestion(Base):
    __tablename__ = "exam_questions"

    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), primary_key=True)
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id"), primary_key=True)
    score: Mapped[float] = mapped_column(Float)
    order_index: Mapped[int] = mapped_column(Integer)


class ExamAttempt(TimestampMixin, Base):
    __tablename__ = "exam_attempts"

    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    answers_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    report_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
