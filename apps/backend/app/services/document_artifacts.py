from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.models import Document


PARSER_VERSION = "local-structured-v1"
ARTIFACT_SCHEMA_VERSION = 1


def _atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(f"{path.suffix}.tmp")
    temporary.write_text(content, encoding="utf-8")
    os.replace(temporary, path)


def _relative_to_data(path: Path) -> str:
    data_dir = get_settings().data_dir.resolve()
    return path.resolve().relative_to(data_dir).as_posix()


def _artifact_directory(document: Document) -> Path:
    return get_settings().data_dir / "parsed" / str(document.id) / document.hash[:16]


def persist_parsed_artifacts(
    document: Document, blocks: list[tuple[str, int | None, list[str]]]
) -> dict[str, Any]:
    directory = _artifact_directory(document)
    directory.mkdir(parents=True, exist_ok=True)
    semantic_units: list[dict[str, Any]] = []
    markdown_parts: list[str] = []
    pages: set[int] = set()
    for index, (text, page, headings) in enumerate(blocks):
        clean = text.strip()
        if not clean:
            continue
        if page is not None:
            pages.add(page)
        title = str(headings[-1]) if headings else ""
        source_label = f"第 {page} 页" if page is not None else title or f"语义段 {index + 1}"
        semantic_units.append(
            {
                "id": f"unit-{index + 1}",
                "kind": "section" if headings else "page" if page is not None else "paragraph",
                "text": clean,
                "markdown": clean,
                "heading_path": [str(item) for item in headings],
                "source_label": source_label,
                "page": page,
                "locator": {"page": page, "heading_path": [str(item) for item in headings]},
            }
        )
        if headings:
            markdown_parts.append("\n".join(f"{'#' * min(level + 1, 6)} {heading}" for level, heading in enumerate(headings)))
        if page is not None:
            markdown_parts.append(f"<!-- source-page: {page} -->")
        markdown_parts.append(clean)
    content = "\n\n".join(markdown_parts).strip() + "\n"
    used_ocr = any("Windows OCR" in headings for _, _, headings in blocks)
    coverage_status = "complete" if semantic_units else "skipped"
    created_at = datetime.now(timezone.utc).isoformat()
    metadata = {
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "parser_version": PARSER_VERSION,
        "document_id": document.id,
        "source_hash": document.hash,
        "source_name": document.title,
        "mime_type": document.mime_type,
        "coverage_status": coverage_status,
        "semantic_unit_count": len(semantic_units),
        "page_count": max(pages) if pages else None,
        "ocr_applied": used_ocr,
        "created_at": created_at,
    }
    artifact = {
        "id": f"document-{document.id}-{document.hash[:12]}",
        "schema_version": ARTIFACT_SCHEMA_VERSION,
        "kind": Path(document.file_path).suffix.lower().lstrip(".") or "text",
        "title": document.title,
        "coverage": {
            "status": coverage_status,
            "unit": "page" if pages else "semantic_unit",
            "indexed": len(semantic_units),
        },
        "elements": [
            {
                "id": unit["id"],
                "type": unit["kind"],
                "source_label": unit["source_label"],
                "location": unit["locator"],
            }
            for unit in semantic_units
        ],
    }
    _atomic_write(directory / "content.md", content)
    _atomic_write(directory / "metadata.json", json.dumps(metadata, ensure_ascii=False, indent=2))
    _atomic_write(directory / "artifact.json", json.dumps(artifact, ensure_ascii=False, indent=2))
    _atomic_write(
        directory / "semantic-units.jsonl",
        "".join(json.dumps(unit, ensure_ascii=False) + "\n" for unit in semantic_units),
    )
    return {
        "parsed_artifact_dir": _relative_to_data(directory),
        "parsed_content_path": _relative_to_data(directory / "content.md"),
        "parser_version": PARSER_VERSION,
        "artifact_schema_version": ARTIFACT_SCHEMA_VERSION,
        "coverage_status": coverage_status,
        "semantic_unit_count": len(semantic_units),
        "ocr_applied": used_ocr,
    }


def read_parsed_content(document: Document, max_chars: int) -> str:
    relative = str((document.metadata_json or {}).get("parsed_content_path") or "")
    if not relative:
        return ""
    data_dir = get_settings().data_dir.resolve()
    path = (data_dir / relative).resolve()
    if not path.is_relative_to(data_dir) or not path.is_file():
        return ""
    with path.open("r", encoding="utf-8") as stream:
        return stream.read(max_chars)


def remove_parsed_artifacts(document: Document) -> None:
    relative = str((document.metadata_json or {}).get("parsed_artifact_dir") or "")
    if not relative:
        return
    data_dir = get_settings().data_dir.resolve()
    directory = (data_dir / relative).resolve()
    parsed_root = (data_dir / "parsed").resolve()
    if not directory.is_relative_to(parsed_root) or not directory.is_dir():
        return
    for child in directory.iterdir():
        if child.is_file():
            child.unlink(missing_ok=True)
    directory.rmdir()
    parent = directory.parent
    if parent != parsed_root and parent.is_dir() and not any(parent.iterdir()):
        parent.rmdir()
