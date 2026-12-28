from typing import Any

from sqlalchemy import Boolean, Float, ForeignKey, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


class Document(TimestampMixin, Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(260), index=True)
    document_type: Mapped[str] = mapped_column(String(80), default="其他")
    file_path: Mapped[str] = mapped_column(String(600))
    mime_type: Mapped[str] = mapped_column(String(120))
    size: Mapped[int] = mapped_column(Integer)
    hash: Mapped[str] = mapped_column(String(128), unique=True)
    parse_status: Mapped[str] = mapped_column(String(40), default="pending")
    index_status: Mapped[str] = mapped_column(String(40), default="pending")
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True, index=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("data_sources.id"), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    chunks: Mapped[list["DocumentChunk"]] = relationship(back_populates="document", cascade="all, delete-orphan")


class DocumentChunk(TimestampMixin, Base):
    __tablename__ = "document_chunks"
    __table_args__ = (UniqueConstraint("document_id", "chunk_index"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id"), index=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    page_number: Mapped[int | None] = mapped_column(Integer, nullable=True)
    heading_path_json: Mapped[list[str]] = mapped_column(JSON, default=list)
    vector_id: Mapped[str | None] = mapped_column(String(160), nullable=True)
    token_count: Mapped[int] = mapped_column(Integer, default=0)
    document: Mapped[Document] = relationship(back_populates="chunks")


class ImportTask(TimestampMixin, Base):
    __tablename__ = "import_tasks"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int | None] = mapped_column(ForeignKey("documents.id"), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(260))
    status: Mapped[str] = mapped_column(String(40), default="pending", index=True)
    stage: Mapped[str] = mapped_column(String(80), default="文件接收")
    parse_progress: Mapped[int] = mapped_column(Integer, default=0)
    index_progress: Mapped[int] = mapped_column(Integer, default=0)
    extraction_progress: Mapped[int] = mapped_column(Integer, default=0)
    extraction_status: Mapped[str] = mapped_column(String(40), default="pending")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0)
    cancelled: Mapped[bool] = mapped_column(Boolean, default=False)
    stages_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)


class FormulaCard(TimestampMixin, Base):
    __tablename__ = "formula_cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    chapter_id: Mapped[int | None] = mapped_column(ForeignKey("chapters.id"), nullable=True)
    knowledge_point_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_points.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(180))
    latex: Mapped[str] = mapped_column(Text)
    explanation: Mapped[str] = mapped_column(Text)
    variables_json: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    conditions: Mapped[str] = mapped_column(Text, default="")
    common_mistakes: Mapped[str] = mapped_column(Text, default="")
    source_id: Mapped[int | None] = mapped_column(ForeignKey("data_sources.id"), nullable=True)
    memory_state: Mapped[str] = mapped_column(String(40), default="learning")
    next_review_at: Mapped[str | None] = mapped_column(String(40), nullable=True)


class StudyNote(TimestampMixin, Base):
    __tablename__ = "study_notes"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), index=True)
    knowledge_point_id: Mapped[int | None] = mapped_column(ForeignKey("knowledge_points.id"), nullable=True)
    title: Mapped[str] = mapped_column(String(200))
    content_markdown: Mapped[str] = mapped_column(Text, default="")
    source_type: Mapped[str] = mapped_column(String(50), default="manual")
    source_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    pinned: Mapped[bool] = mapped_column(Boolean, default=False)
