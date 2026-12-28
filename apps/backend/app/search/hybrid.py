from __future__ import annotations

from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk
from app.search.fts_index import search_chunks
from app.search.vector_index import search_vector_chunks


RRF_K = 60


def hybrid_search_chunks(
    db: Session, query: str, *, course_id: int | None = None, limit: int = 40
) -> list[tuple[DocumentChunk, Document, float]]:
    lexical = search_chunks(db, query, course_id=course_id, limit=limit)
    try:
        semantic = search_vector_chunks(db, query, course_id=course_id, limit=limit)
    except (RuntimeError, ValueError, OSError):
        semantic = []
    records: dict[int, tuple[DocumentChunk, Document]] = {}
    scores: dict[int, float] = {}
    channels: dict[int, int] = {}
    for rank, (chunk, document, _) in enumerate(lexical, 1):
        records[chunk.id] = (chunk, document)
        scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.12 / (RRF_K + rank)
        channels[chunk.id] = channels.get(chunk.id, 0) | 1
    for rank, (chunk, document, _) in enumerate(semantic, 1):
        records[chunk.id] = (chunk, document)
        scores[chunk.id] = scores.get(chunk.id, 0.0) + 1.0 / (RRF_K + rank)
        channels[chunk.id] = channels.get(chunk.id, 0) | 2
    for chunk_id, channel in channels.items():
        if channel == 3:
            scores[chunk_id] += 0.004
        chunk, _ = records[chunk_id]
        if chunk.page_number is not None or chunk.heading_path_json:
            scores[chunk_id] += 0.001
    ordered = sorted(scores, key=scores.get, reverse=True)[:limit]
    return [(*records[chunk_id], scores[chunk_id]) for chunk_id in ordered]
