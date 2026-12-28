from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Document, DocumentChunk
from app.services.document_artifacts import read_parsed_content


_GREETING = re.compile(r"^(你好|您好|在吗|嗨|hello|hi|谢谢|感谢)[！!。,.，\s]*$", re.I)
_DEEP_READING = re.compile(r"总结|概括|梳理|全文|整篇|整本|这份资料|这个文档|这本书|课件")
_QUERY_SPLIT = re.compile(r"[\s，。！？：；、,.!?:;（）()\[\]【】]+")
_PUBLIC_CITATION_KEYS = {
    "document_name", "page_number", "heading_path", "excerpt",
    "source_id", "source_type", "url", "citation_kind",
}


def retrieval_required(message: str, task_type: str, context_type: str) -> bool:
    normalized = message.strip()
    if not normalized or _GREETING.fullmatch(normalized):
        return False
    if task_type in {"school_recommendation", "interview"} and context_type not in {
        "knowledge_point", "course", "document",
    }:
        return False
    return True


def retrieval_limit(message: str) -> int:
    return 8 if _DEEP_READING.search(message) else 6


def add_reading_context(
    db: Session, message: str, candidates: list[dict[str, Any]], *, max_chars: int = 12_000
) -> list[dict[str, Any]]:
    if not candidates or not _DEEP_READING.search(message):
        return candidates
    remaining = max_chars
    hydrated: list[dict[str, Any]] = []
    expanded_documents: set[int] = set()
    for candidate in candidates:
        item = dict(candidate)
        source_id = int(item.get("source_id") or 0)
        if source_id and source_id not in expanded_documents and remaining > 0:
            document = db.get(Document, source_id)
            full_text = read_parsed_content(document, remaining) if document else ""
            if not full_text:
                chunks = list(db.scalars(
                    select(DocumentChunk)
                    .where(DocumentChunk.document_id == source_id)
                    .order_by(DocumentChunk.chunk_index)
                ).all())
                full_text = "\n\n".join(chunk.text for chunk in chunks).strip()
            if full_text:
                item["context_excerpt"] = full_text[:remaining]
                item["citation_kind"] = "full_document_read"
                remaining -= len(item["context_excerpt"])
                expanded_documents.add(source_id)
        hydrated.append(item)
    return hydrated


def _query_terms(value: str) -> list[str]:
    return [item.casefold() for item in _QUERY_SPLIT.split(value) if len(item.strip()) >= 2][:24]


def select_final_citations(
    candidates: list[dict[str, Any]], *, query: str, content: str, limit: int = 4
) -> list[dict[str, Any]]:
    if not candidates:
        return []
    query_terms = _query_terms(query)
    content_terms = _query_terms(content)
    scored: list[tuple[float, int, dict[str, Any]]] = []
    for index, candidate in enumerate(candidates):
        material = " ".join([
            str(candidate.get("document_name") or ""),
            " ".join(str(item) for item in candidate.get("heading_path") or []),
            str(candidate.get("excerpt") or ""),
        ]).casefold()
        score = sum(4 for term in query_terms if term in material)
        score += sum(1 for term in content_terms if term in material)
        if candidate.get("page_number") is not None:
            score += 1
        if candidate.get("citation_kind") == "full_document_read":
            score += 2
        scored.append((float(score), -index, candidate))
    scored.sort(reverse=True, key=lambda item: (item[0], item[1]))
    final: list[dict[str, Any]] = []
    seen: set[tuple[object, object, tuple[str, ...]]] = set()
    per_document: dict[int, int] = {}
    for _, _, candidate in scored:
        source_id = int(candidate.get("source_id") or 0)
        heading_path = tuple(str(item) for item in candidate.get("heading_path") or [])
        key = (source_id, candidate.get("page_number"), heading_path)
        if key in seen or per_document.get(source_id, 0) >= 2:
            continue
        public = {key: value for key, value in candidate.items() if key in _PUBLIC_CITATION_KEYS}
        public.setdefault("citation_kind", "retrieved_excerpt")
        final.append(public)
        seen.add(key)
        per_document[source_id] = per_document.get(source_id, 0) + 1
        if len(final) >= limit:
            break
    return final
