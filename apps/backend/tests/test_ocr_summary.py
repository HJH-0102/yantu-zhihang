import os
from pathlib import Path

import fitz
import pytest

from app.importers.parser import normalize_ocr_text, parse_file
from app.models import DocumentChunk
from app.services.document_summarizer import build_semantic_sections


def test_normalize_ocr_text_removes_artificial_cjk_spaces() -> None:
    assert normalize_ocr_text("数 据 结 构 ， 栈 与 队 列") == "数据结构，栈与队列"
    assert normalize_ocr_text("时间复杂度 O(n log n)") == "时间复杂度 O(n log n)"


def test_semantic_sections_follow_heading_boundaries_instead_of_whole_document_pages() -> None:
    chunks = [
        DocumentChunk(document_id=1, chunk_index=0, text="Cache 命中率", page_number=20, heading_path_json=["Cache"]),
        DocumentChunk(document_id=1, chunk_index=1, text="组相联映射", page_number=21, heading_path_json=["Cache"]),
        DocumentChunk(document_id=1, chunk_index=2, text="TCP 超时重传", page_number=45, heading_path_json=["TCP"]),
    ]
    sections = build_semantic_sections(chunks)
    assert [(item.title, item.start_chunk, item.end_chunk) for item in sections] == [
        ("Cache", 0, 1),
        ("TCP", 2, 2),
    ]
    assert sections[0].page_numbers == (20, 21)


@pytest.mark.skipif(os.name != "nt", reason="Windows Media OCR is Windows-only")
def test_image_only_pdf_uses_windows_ocr(tmp_path: Path) -> None:
    ocr = pytest.importorskip("winrt.windows.media.ocr")
    if not any(
        language.language_tag.lower().startswith("zh")
        for language in ocr.OcrEngine.available_recognizer_languages
    ):
        pytest.skip("Windows Chinese OCR language pack is not installed")
    source = fitz.open()
    page = source.new_page(width=720, height=480)
    page.insert_text((80, 220), "DATA STRUCTURE 408", fontsize=44)
    pixmap = page.get_pixmap(matrix=fitz.Matrix(2, 2), colorspace=fitz.csRGB, alpha=False)
    source.close()

    scanned = fitz.open()
    scanned_page = scanned.new_page(width=720, height=480)
    scanned_page.insert_image(scanned_page.rect, pixmap=pixmap)
    path = tmp_path / "image-only.pdf"
    scanned.save(path)
    scanned.close()

    blocks = parse_file(path)
    text = "".join(block[0] for block in blocks).replace(" ", "")
    assert "DATASTRUCTURE408" in text.upper()
    assert blocks[0][2] == ["Windows OCR"]
