import csv
import asyncio
from io import StringIO
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Callable

from bs4 import BeautifulSoup
from docx import Document as DocxDocument
import fitz
from openpyxl import load_workbook

SUPPORTED_SUFFIXES = {".pdf", ".docx", ".txt", ".md", ".markdown", ".html", ".htm", ".csv", ".xlsx"}
ProgressCallback = Callable[[int, int], None]
CancelCallback = Callable[[], bool]


_CJK = r"\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff"
_CJK_PUNCTUATION = "，。！？；：、）】》”’"
_CJK_OPENING = "（【《“‘"


def normalize_ocr_text(value: str) -> str:
    """Remove artificial spaces between Chinese glyphs without joining Latin words."""
    value = value.replace("\x00", " ").replace("\r\n", "\n")
    value = re.sub(fr"(?<=[{_CJK}{_CJK_PUNCTUATION}])\s+(?=[{_CJK}{_CJK_PUNCTUATION}])", "", value)
    value = re.sub(fr"(?<=[{_CJK_OPENING}])\s+(?=[{_CJK}])", "", value)
    value = re.sub(fr"(?<=[{_CJK}])\s+(?=[{_CJK_PUNCTUATION}])", "", value)
    value = re.sub(r"[ \t]{2,}", " ", value)
    value = re.sub(r"\n{3,}", "\n\n", value)
    return value.strip()


async def _ocr_pdf_pages(
    path: Path,
    text_pages: list[str],
    progress: ProgressCallback | None,
    cancelled: CancelCallback | None,
) -> list[tuple[str, int | None, list[str]]]:
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.graphics.imaging import BitmapDecoder
        from winrt.windows.media.ocr import OcrEngine
        from winrt.windows.storage import FileAccessMode, StorageFile
    except ImportError as error:
        raise RuntimeError("该 PDF 没有文本层，且 Windows OCR 组件未安装") from error

    languages = list(OcrEngine.available_recognizer_languages)
    language = next((item for item in languages if item.language_tag.lower().startswith("zh-hans")), None)
    language = language or next((item for item in languages if item.language_tag.lower().startswith("zh")), None)
    engine = OcrEngine.try_create_from_language(language) if language else None
    if engine is None:
        raise RuntimeError("未找到 Windows 简体中文 OCR 语言包")

    pdf = fitz.open(path)
    blocks: list[tuple[str, int | None, list[str]]] = []
    try:
        with TemporaryDirectory(prefix="yantu-ocr-") as temporary:
            temporary_path = Path(temporary)
            for index, page in enumerate(pdf):
                if cancelled and cancelled():
                    raise RuntimeError("OCR 任务已取消")
                native_text = text_pages[index].strip()
                if len(re.sub(r"\s+", "", native_text)) >= 20:
                    text = native_text
                    headings = []
                else:
                    max_dimension = max(page.rect.width, page.rect.height)
                    scale = min(2.0, (float(OcrEngine.max_image_dimension) * 0.9) / max_dimension)
                    image_path = temporary_path / f"page-{index + 1:04d}.png"
                    pixmap = page.get_pixmap(matrix=fitz.Matrix(scale, scale), colorspace=fitz.csRGB, alpha=False)
                    pixmap.save(image_path)
                    storage_file = await StorageFile.get_file_from_path_async(str(image_path.resolve()))
                    stream = await storage_file.open_async(FileAccessMode.READ)
                    try:
                        decoder = await BitmapDecoder.create_async(stream)
                        bitmap = await decoder.get_software_bitmap_async()
                        result = await engine.recognize_async(bitmap)
                        text = normalize_ocr_text(result.text)
                    finally:
                        stream.close()
                    image_path.unlink(missing_ok=True)
                    headings = ["Windows OCR"]
                if text:
                    blocks.append((text, index + 1, headings))
                if progress:
                    progress(index + 1, len(pdf))
    finally:
        pdf.close()
    return blocks


def parse_pdf(
    path: Path,
    progress: ProgressCallback | None = None,
    cancelled: CancelCallback | None = None,
) -> list[tuple[str, int | None, list[str]]]:
    pdf = fitz.open(path)
    try:
        text_pages = [page.get_text("text") for page in pdf]
    finally:
        pdf.close()
    if all(len(re.sub(r"\s+", "", text)) >= 20 for text in text_pages):
        if progress:
            progress(len(text_pages), len(text_pages))
        return [(text, index + 1, []) for index, text in enumerate(text_pages) if text.strip()]
    return asyncio.run(_ocr_pdf_pages(path, text_pages, progress, cancelled))


def parse_file(
    path: Path,
    *,
    progress: ProgressCallback | None = None,
    cancelled: CancelCallback | None = None,
) -> list[tuple[str, int | None, list[str]]]:
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ValueError(f"不支持的文件类型：{suffix or '无扩展名'}")
    if suffix == ".pdf":
        return parse_pdf(path, progress, cancelled)
    if suffix == ".docx":
        doc = DocxDocument(path)
        blocks: list[tuple[str, int | None, list[str]]] = []
        heading: list[str] = []
        buffer: list[str] = []
        for paragraph in doc.paragraphs:
            text = paragraph.text.strip()
            if not text:
                continue
            if paragraph.style.name.lower().startswith("heading"):
                if buffer:
                    blocks.append(("\n".join(buffer), None, heading.copy()))
                    buffer = []
                heading = [text]
            else:
                buffer.append(text)
        if buffer:
            blocks.append(("\n".join(buffer), None, heading.copy()))
        return blocks
    if suffix == ".xlsx":
        workbook = load_workbook(path, read_only=True, data_only=True)
        blocks = []
        for sheet in workbook.worksheets:
            rows = ["\t".join("" if value is None else str(value) for value in row) for row in sheet.iter_rows(values_only=True)]
            blocks.append(("\n".join(rows), None, [sheet.title]))
        workbook.close()
        return blocks
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if suffix in {".html", ".htm"}:
        soup = BeautifulSoup(text, "html.parser")
        title = soup.title.string.strip() if soup.title and soup.title.string else path.stem
        return [(soup.get_text("\n", strip=True), None, [title])]
    if suffix == ".csv":
        rows = list(csv.reader(StringIO(text)))
        return [("\n".join("\t".join(row) for row in rows), None, [path.stem])]
    if suffix in {".md", ".markdown"}:
        blocks = []
        heading: list[str] = []
        buffer: list[str] = []
        for line in text.splitlines():
            if line.startswith("#"):
                if buffer:
                    blocks.append(("\n".join(buffer).strip(), None, heading.copy()))
                    buffer = []
                heading = [line.lstrip("# ")]
            else:
                buffer.append(line)
        if buffer:
            blocks.append(("\n".join(buffer).strip(), None, heading.copy()))
        return [block for block in blocks if block[0]]
    return [(text, None, [path.stem])]


def _soft_chunk_end(text: str, start: int, hard_end: int, max_chars: int) -> int:
    if hard_end >= len(text):
        return len(text)
    window = text[start:hard_end]
    boundaries = (
        ("\n\n", 0.48),
        ("\n", 0.60),
        ("。", 0.66),
        ("！", 0.66),
        ("？", 0.66),
        ("；", 0.72),
        (". ", 0.72),
    )
    for marker, minimum_ratio in boundaries:
        position = window.rfind(marker)
        if position >= int(max_chars * minimum_ratio):
            return start + position + len(marker)
    return hard_end


def chunk_blocks(
    blocks: list[tuple[str, int | None, list[str]]],
    max_chars: int = 1600,
    overlap: int | None = None,
) -> list[tuple[str, int | None, list[str]]]:
    """Split within semantic blocks using Chinese-aware soft boundaries and overlap."""
    if max_chars < 40:
        raise ValueError("max_chars must be at least 40")
    overlap = min(overlap if overlap is not None else min(160, max_chars // 10), max_chars // 3)
    chunks: list[tuple[str, int | None, list[str]]] = []
    for text, page, headings in blocks:
        clean = text.strip()
        start = 0
        while start < len(clean):
            hard_end = min(len(clean), start + max_chars)
            end = _soft_chunk_end(clean, start, hard_end, max_chars)
            part = clean[start:end].strip()
            if part:
                chunks.append((part, page, headings.copy()))
            if end >= len(clean):
                break
            next_start = max(start + 1, end - overlap)
            # Do not begin a continuation with whitespace left by a soft boundary.
            while next_start < end and (clean[next_start].isspace() or clean[next_start] in "，。！？；：、,.!?:;"):
                next_start += 1
            start = next_start
    return chunks
