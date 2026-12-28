from __future__ import annotations

import re
from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk


FTS_TABLE = "document_chunks_fts"
INDEX_BACKEND = "sqlite_fts5_cjk_v1"
CHUNKER_VERSION = "structured-cjk-v2"
_CJK_RUN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]+")
_LATIN_TOKEN = re.compile(r"[a-z0-9][a-z0-9_+#.\-]{1,48}", re.I)


def _dedupe(values: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in values:
        normalized = value.strip().casefold()
        if len(normalized) < 2 or normalized in seen:
            continue
        seen.add(normalized)
        result.append(normalized)
    return result


def chinese_search_terms(value: str) -> list[str]:
    """Create deterministic CJK n-grams without requiring a native tokenizer."""
    terms: list[str] = list(_LATIN_TOKEN.findall(value))
    for run in _CJK_RUN.findall(value):
        if len(run) <= 12:
            terms.append(run)
        for width in (2, 3):
            terms.extend(run[index : index + width] for index in range(len(run) - width + 1))
    return _dedupe(terms)


def _term_text(value: str) -> str:
    return " ".join(chinese_search_terms(value))


def _match_expression(query: str) -> str:
    terms = chinese_search_terms(query)
    # Longer terms carry more meaning and keep broad two-character matches bounded.
    selected = sorted(terms, key=lambda item: (-len(item), item))[:24]
    return " OR ".join(f'"{item.replace(chr(34), chr(34) * 2)}"' for item in selected)


def ensure_fts_index(db: Session) -> None:
    db.connection().exec_driver_sql(
        f"""
        CREATE VIRTUAL TABLE IF NOT EXISTS {FTS_TABLE} USING fts5(
            chunk_id UNINDEXED,
            document_id UNINDEXED,
            course_id UNINDEXED,
            title_terms,
            heading_terms,
            body_terms,
            tokenize = 'unicode61'
        )
        """
    )


def delete_document_index(db: Session, document_id: int) -> None:
    ensure_fts_index(db)
    db.connection().exec_driver_sql(
        f"DELETE FROM {FTS_TABLE} WHERE document_id = ?", (document_id,)
    )


def index_document(db: Session, document_id: int) -> int:
    ensure_fts_index(db)
    document = db.get(Document, document_id)
    if document is None:
        delete_document_index(db, document_id)
        return 0
    db.flush()
    chunks = list(
        db.scalars(
            select(DocumentChunk)
            .where(DocumentChunk.document_id == document_id)
            .order_by(DocumentChunk.chunk_index)
        ).all()
    )
    delete_document_index(db, document_id)
    heading_prefix = " ".join([document.title, document.document_type])
    for chunk in chunks:
        headings = " ".join(str(item) for item in (chunk.heading_path_json or []))
        db.connection().exec_driver_sql(
            f"""
            INSERT INTO {FTS_TABLE}(
                chunk_id, document_id, course_id, title_terms, heading_terms, body_terms
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                chunk.id,
                document.id,
                document.course_id or 0,
                _term_text(heading_prefix),
                _term_text(headings),
                _term_text(chunk.text),
            ),
        )
    metadata = dict(document.metadata_json or {})
    metadata.update({
        "search_index_backend": INDEX_BACKEND,
        "chunker_version": CHUNKER_VERSION,
        "lexical_index_status": "completed",
        "indexed_chunk_count": len(chunks),
    })
    metadata.setdefault("vector_index_status", "not_configured")
    document.metadata_json = metadata
    document.index_status = "completed"
    for chunk in chunks:
        # Legacy values only named nonexistent vectors. A real vector provider may set this later.
        if chunk.vector_id and chunk.vector_id.startswith("doc-"):
            chunk.vector_id = None
    return len(chunks)


def rebuild_fts_index(db: Session) -> int:
    ensure_fts_index(db)
    db.connection().exec_driver_sql(f"DELETE FROM {FTS_TABLE}")
    total = 0
    document_ids = list(db.scalars(select(Document.id).order_by(Document.id)).all())
    for document_id in document_ids:
        total += index_document(db, document_id)
    db.commit()
    return total


def search_chunks(
    db: Session, query: str, *, course_id: int | None = None, limit: int = 20
) -> list[tuple[DocumentChunk, Document, float]]:
    ensure_fts_index(db)
    match = _match_expression(query)
    if not match:
        return []
    sql = f"""
        SELECT chunk_id, bm25({FTS_TABLE}, 0.0, 0.0, 0.0, 7.0, 4.0, 1.0) AS rank
        FROM {FTS_TABLE}
        WHERE {FTS_TABLE} MATCH ?
          AND (? = 0 OR course_id = ?)
        ORDER BY rank
        LIMIT ?
    """
    rows = db.connection().exec_driver_sql(
        sql, (match, course_id or 0, course_id or 0, max(1, min(200, limit)))
    ).mappings().all()
    if not rows:
        return []
    rank_by_id = {int(row["chunk_id"]): float(row["rank"]) for row in rows}
    records = db.execute(
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.id.in_(rank_by_id))
    ).all()
    by_id = {chunk.id: (chunk, document) for chunk, document in records}
    return [
        (*by_id[chunk_id], rank_by_id[chunk_id])
        for chunk_id in rank_by_id
        if chunk_id in by_id
    ]


def indexed_chunk_count(db: Session) -> int:
    ensure_fts_index(db)
    return int(
        db.connection().exec_driver_sql(f"SELECT count(*) FROM {FTS_TABLE}").scalar_one()
    )


def source_chunk_count(db: Session) -> int:
    return int(db.scalar(select(func.count(DocumentChunk.id))) or 0)
