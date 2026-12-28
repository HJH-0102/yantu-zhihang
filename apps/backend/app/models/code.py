from typing import Any

from sqlalchemy import Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class CodeLab(TimestampMixin, Base):
    __tablename__ = "code_labs"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    knowledge_point_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_points.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    language: Mapped[str] = mapped_column(String(30))
    starter_files_json: Mapped[dict[str, str]] = mapped_column(JSON)
    test_cases_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON)
    expected_complexity: Mapped[str] = mapped_column(String(80))
    difficulty: Mapped[float] = mapped_column(Float, default=0.5)


class CodeSubmission(TimestampMixin, Base):
    __tablename__ = "code_submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    lab_id: Mapped[int | None] = mapped_column(ForeignKey("code_labs.id"), nullable=True, index=True)
    source_files_json: Mapped[dict[str, str]] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(40))
    compile_output: Mapped[str] = mapped_column(Text, default="")
    run_output: Mapped[str] = mapped_column(Text, default="")
    test_results_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)


class SimulatorRecord(TimestampMixin, Base):
    __tablename__ = "simulator_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    simulator_type: Mapped[str] = mapped_column(String(80), index=True)
    input_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    result_json: Mapped[dict[str, Any]] = mapped_column(JSON)
    duration_seconds: Mapped[int] = mapped_column(Integer, default=0)

