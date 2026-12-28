"""Idempotently index the vendored open textbook into the local database."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.importers.parser import chunk_blocks, parse_file
from app.models import Course, Document, DocumentChunk


@dataclass(frozen=True)
class TextbookSpec:
    filename: str
    title: str
    source_name: str
    source_url: str
    license: str
    license_url: str
    index_version: int


TEXTBOOKS = (
    TextbookSpec(
        filename="408数据结构_开源教材.md",
        title="408 数据结构开源教材（Hello 算法节选）",
        source_name="Hello 算法",
        source_url="https://github.com/krahets/hello-algo",
        license="CC BY-NC-SA 4.0",
        license_url="https://creativecommons.org/licenses/by-nc-sa/4.0/",
        index_version=2,
    ),
    TextbookSpec(
        filename="408数据结构_OIWiki专题.md",
        title="408 数据结构补充教材（OI Wiki 专题）",
        source_name="OI Wiki",
        source_url="https://github.com/OI-wiki/OI-wiki",
        license="CC BY-SA 4.0 + SATA",
        license_url="https://creativecommons.org/licenses/by-sa/4.0/deed.zh",
        index_version=1,
    ),
)


def textbook_path(filename: str = TEXTBOOKS[0].filename) -> Path:
    return Path(__file__).resolve().parents[1] / "data" / filename


def _ensure_textbook(db: Session, course: Course, spec: TextbookSpec) -> Document | None:
    path = textbook_path(spec.filename)
    if not path.exists():
        return None

    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    document = db.scalar(select(Document).where(Document.title == spec.title))
    if not document:
        document = db.scalar(select(Document).where(Document.hash == digest))
    if not document:
        document = Document(
            title=spec.title,
            document_type="开源教材",
            file_path=str(path),
            mime_type="text/markdown",
            size=len(content),
            hash=digest,
            course_id=course.id,
        )
        db.add(document)
        db.flush()

    metadata = {
        "source_name": spec.source_name,
        "source_url": spec.source_url,
        "license": spec.license,
        "license_url": spec.license_url,
        "usage": "本地学习与检索",
        "index_version": spec.index_version,
    }
    chunk_count = db.scalar(
        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document.id)
    ) or 0
    current_metadata = document.metadata_json or {}
    needs_index = (
        document.hash != digest
        or chunk_count == 0
        or current_metadata.get("index_version") != spec.index_version
    )
    document.file_path = str(path)
    document.size = len(content)
    document.hash = digest
    document.course_id = course.id
    document.metadata_json = metadata
    document.parse_status = "completed"
    document.index_status = "completed"
    if needs_index:
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        for index, (text, page, headings) in enumerate(chunk_blocks(parse_file(path))):
            search_text = "\n".join([*headings, text]).strip()
            db.add(DocumentChunk(
                document_id=document.id,
                chunk_index=index,
                text=search_text,
                page_number=page,
                heading_path_json=headings,
                vector_id=None,
                token_count=max(1, len(text) // 2),
            ))
    db.flush()
    return document


def ensure_open_textbook(db: Session) -> Document | None:
    course = db.scalar(select(Course).where(Course.name == "数据结构"))
    if not course:
        return None
    documents = [_ensure_textbook(db, course, spec) for spec in TEXTBOOKS]
    return next((document for document in documents if document is not None), None)
