from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.local_embeddings import (
    MODEL_DIMENSION, MODEL_FINGERPRINT, MODEL_NAME, local_embedding_available, local_embeddings,
)
from app.models import Document, DocumentChunk


VECTOR_TABLE = "document_chunk_vectors"


def ensure_vector_index(db: Session) -> None:
    db.connection().exec_driver_sql(
        f"""
        CREATE TABLE IF NOT EXISTS {VECTOR_TABLE}(
            chunk_id INTEGER PRIMARY KEY,
            document_id INTEGER NOT NULL,
            course_id INTEGER NOT NULL DEFAULT 0,
            model TEXT NOT NULL,
            dimension INTEGER NOT NULL,
            fingerprint TEXT NOT NULL,
            vector BLOB NOT NULL,
            updated_at TEXT NOT NULL
        )
        """
    )
    db.connection().exec_driver_sql(
        f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_document ON {VECTOR_TABLE}(document_id)"
    )
    db.connection().exec_driver_sql(
        f"CREATE INDEX IF NOT EXISTS ix_{VECTOR_TABLE}_course ON {VECTOR_TABLE}(course_id)"
    )


def delete_document_vectors(db: Session, document_id: int) -> None:
    ensure_vector_index(db)
    db.connection().exec_driver_sql(
        f"DELETE FROM {VECTOR_TABLE} WHERE document_id = ?", (document_id,)
    )


def index_document_vectors(db: Session, document_id: int) -> int:
    ensure_vector_index(db)
    document = db.get(Document, document_id)
    if document is None:
        delete_document_vectors(db, document_id)
        return 0
    chunks = list(db.scalars(
        select(DocumentChunk)
        .where(DocumentChunk.document_id == document_id)
        .order_by(DocumentChunk.chunk_index)
    ).all())
    if not chunks:
        delete_document_vectors(db, document_id)
        return 0
    if not local_embedding_available():
        metadata = dict(document.metadata_json or {})
        metadata["vector_index_status"] = "model_unavailable"
        metadata["embedding_model"] = MODEL_NAME
        document.metadata_json = metadata
        return 0
    vectors = local_embeddings.embed([chunk.text for chunk in chunks])
    timestamp = datetime.now(timezone.utc).isoformat()
    delete_document_vectors(db, document_id)
    for chunk, vector in zip(chunks, vectors, strict=True):
        db.connection().exec_driver_sql(
            f"""
            INSERT INTO {VECTOR_TABLE}(
                chunk_id, document_id, course_id, model, dimension, fingerprint, vector, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                chunk.id, document.id, document.course_id or 0, MODEL_NAME, MODEL_DIMENSION,
                MODEL_FINGERPRINT, vector.astype(np.float32, copy=False).tobytes(), timestamp,
            ),
        )
        chunk.vector_id = f"{MODEL_FINGERPRINT}:{chunk.id}"
    metadata = dict(document.metadata_json or {})
    metadata.update({
        "vector_index_status": "completed",
        "embedding_model": MODEL_NAME,
        "embedding_dimension": MODEL_DIMENSION,
        "embedding_fingerprint": MODEL_FINGERPRINT,
        "vector_count": len(chunks),
    })
    document.metadata_json = metadata
    return len(chunks)


def documents_needing_vector_index(db: Session) -> list[int]:
    ensure_vector_index(db)
    rows = db.connection().exec_driver_sql(
        f"""
        SELECT d.id
        FROM documents d
        LEFT JOIN document_chunks c ON c.document_id = d.id
        LEFT JOIN {VECTOR_TABLE} v
          ON v.chunk_id = c.id AND v.fingerprint = ?
        GROUP BY d.id
        HAVING count(c.id) > 0 AND count(v.chunk_id) != count(c.id)
        ORDER BY d.id
        """,
        (MODEL_FINGERPRINT,),
    ).all()
    return [int(row[0]) for row in rows]


def index_missing_documents(db: Session) -> tuple[int, int]:
    if not local_embedding_available():
        return 0, 0
    document_ids = documents_needing_vector_index(db)
    indexed = 0
    for document_id in document_ids:
        indexed += index_document_vectors(db, document_id)
        db.commit()
    return len(document_ids), indexed


def search_vector_chunks(
    db: Session, query: str, *, course_id: int | None = None, limit: int = 30
) -> list[tuple[DocumentChunk, Document, float]]:
    ensure_vector_index(db)
    count_sql = f"SELECT count(*) FROM {VECTOR_TABLE} WHERE fingerprint = ? AND (? = 0 OR course_id = ?)"
    count = int(db.connection().exec_driver_sql(
        count_sql, (MODEL_FINGERPRINT, course_id or 0, course_id or 0)
    ).scalar_one())
    if count == 0 or not local_embedding_available():
        return []
    rows = db.connection().exec_driver_sql(
        f"""
        SELECT chunk_id, vector FROM {VECTOR_TABLE}
        WHERE fingerprint = ? AND (? = 0 OR course_id = ?)
        """,
        (MODEL_FINGERPRINT, course_id or 0, course_id or 0),
    ).all()
    query_vector = local_embeddings.embed([query])[0]
    chunk_ids = np.fromiter((int(row[0]) for row in rows), dtype=np.int64, count=len(rows))
    matrix = np.vstack([np.frombuffer(row[1], dtype=np.float32) for row in rows])
    scores = matrix @ query_vector
    top_count = min(max(1, limit), len(rows))
    top = np.argpartition(scores, -top_count)[-top_count:]
    ordered = top[np.argsort(scores[top])[::-1]]
    score_by_id = {int(chunk_ids[index]): float(scores[index]) for index in ordered}
    records = db.execute(
        select(DocumentChunk, Document)
        .join(Document, Document.id == DocumentChunk.document_id)
        .where(DocumentChunk.id.in_(score_by_id))
    ).all()
    by_id = {chunk.id: (chunk, document) for chunk, document in records}
    return [
        (*by_id[chunk_id], score_by_id[chunk_id])
        for chunk_id in score_by_id
        if chunk_id in by_id
    ]
