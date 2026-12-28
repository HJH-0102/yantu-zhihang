from datetime import date, datetime
from typing import Any

from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class School(TimestampMixin, Base):
    __tablename__ = "schools"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160), unique=True, index=True)
    province: Mapped[str] = mapped_column(String(80))
    city: Mapped[str] = mapped_column(String(80))
    level: Mapped[str] = mapped_column(String(80))
    tags_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    demo_data: Mapped[bool] = mapped_column(Boolean, default=True)
    programs: Mapped[list["SchoolProgram"]] = relationship(back_populates="school")


class SchoolProgram(TimestampMixin, Base):
    __tablename__ = "school_programs"

    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey("schools.id"), index=True)
    college: Mapped[str] = mapped_column(String(160))
    program_code: Mapped[str] = mapped_column(String(30), index=True)
    program_name: Mapped[str] = mapped_column(String(160), index=True)
    degree_type: Mapped[str] = mapped_column(String(30))
    study_mode: Mapped[str] = mapped_column(String(30), default="全日制")
    region_group: Mapped[str] = mapped_column(String(50), default="华南")
    school: Mapped[School] = relationship(back_populates="programs")
    yearly_records: Mapped[list["AdmissionYearRecord"]] = relationship(back_populates="program")


class AdmissionYearRecord(TimestampMixin, Base):
    __tablename__ = "admission_year_records"
    __table_args__ = (UniqueConstraint("program_id", "year"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("school_programs.id"), index=True)
    year: Mapped[int] = mapped_column(Integer, index=True)
    exam_subjects_json: Mapped[list[str]] = mapped_column(JSON)
    planned_enrollment: Mapped[int] = mapped_column(Integer)
    actual_enrollment: Mapped[int] = mapped_column(Integer)
    recommendation_exemption_count: Mapped[int] = mapped_column(Integer, default=0)
    transfer_count: Mapped[int] = mapped_column(Integer, default=0)
    tuition: Mapped[int] = mapped_column(Integer)
    duration_years: Mapped[float] = mapped_column(Float)
    interview_weight: Mapped[float] = mapped_column(Float)
    machine_test_required: Mapped[bool] = mapped_column(Boolean, default=False)
    score_line: Mapped[int] = mapped_column(Integer)
    admitted_min_score: Mapped[int] = mapped_column(Integer)
    admitted_avg_score: Mapped[int] = mapped_column(Integer)
    admitted_max_score: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(40), default="demo")
    completeness_score: Mapped[float] = mapped_column(Float, default=0.9)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("data_sources.id"), nullable=True)
    program: Mapped[SchoolProgram] = relationship(back_populates="yearly_records")


class DataSource(TimestampMixin, Base):
    __tablename__ = "data_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(240))
    source_type: Mapped[str] = mapped_column(String(60))
    file_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    url: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    hash: Mapped[str] = mapped_column(String(128), unique=True)
    official_level: Mapped[str] = mapped_column(String(40), default="demo")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class FieldEvidence(TimestampMixin, Base):
    __tablename__ = "field_evidences"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"), index=True)
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    field_name: Mapped[str] = mapped_column(String(100))
    value_json: Mapped[Any] = mapped_column(JSON)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    text_excerpt: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)


class DataChangeEvent(TimestampMixin, Base):
    __tablename__ = "data_change_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(60))
    entity_id: Mapped[int] = mapped_column(Integer, index=True)
    field_name: Mapped[str] = mapped_column(String(100))
    old_value_json: Mapped[Any] = mapped_column(JSON)
    new_value_json: Mapped[Any] = mapped_column(JSON)
    source_id: Mapped[int] = mapped_column(ForeignKey("data_sources.id"))
    impact_level: Mapped[str] = mapped_column(String(30), default="low")
    confirmed: Mapped[bool] = mapped_column(Boolean, default=False)

