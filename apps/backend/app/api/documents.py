import json
import re
import hashlib
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.db.session import SessionLocal, get_db
from app.importers.parser import SUPPORTED_SUFFIXES
from app.models import AiRun, Document, DocumentChunk, ImportTask
from app.services.document_service import process_document
from app.search.fts_index import delete_document_index
from app.search.vector_index import delete_document_vectors
from app.services.document_artifacts import remove_parsed_artifacts

router = APIRouter(tags=["documents"])
UPLOAD_CHUNK_BYTES = 1024 * 1024
DISK_RESERVE_BYTES = 256 * 1024 * 1024
DISK_CHECK_INTERVAL_BYTES = 64 * 1024 * 1024


def _process_background(task_id: int) -> None:
    with SessionLocal() as db:
        process_document(db, task_id)


def _queue_reprocessing(document: Document, db: Session, background_tasks: BackgroundTasks, stage: str) -> ImportTask:
    task = ImportTask(
        document_id=document.id,
        filename=Path(document.file_path).name,
        status="pending",
        stage=stage,
        retry_count=1,
    )
    document.parse_status = "pending"
    document.index_status = "pending"
    db.add(task)
    db.commit()
    db.refresh(task)
    background_tasks.add_task(_process_background, task.id)
    return task


def _safe_filename(name: str) -> str:
    cleaned = re.sub(r"[^\w.\-\u4e00-\u9fff]", "_", Path(name).name)
    return cleaned[:180] or "document.txt"


@router.post("/documents/import")
async def import_document(
    background_tasks: BackgroundTasks, file: UploadFile = File(...),
    document_type: str = Form("其他"), course_id: int | None = Form(None), db: Session = Depends(get_db),
) -> dict[str, object]:
    filename = _safe_filename(file.filename or "document")
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise HTTPException(status_code=422, detail=f"不支持的文件类型：{suffix}")
    upload_dir = get_settings().data_dir / "uploads"; upload_dir.mkdir(parents=True, exist_ok=True)
    target = upload_dir / f"{uuid4().hex[:12]}-{filename}"
    digest_builder = hashlib.sha256()
    size = 0
    next_disk_check = 0
    try:
        with target.open("wb") as stream:
            while chunk := await file.read(UPLOAD_CHUNK_BYTES):
                size += len(chunk)
                if size >= next_disk_check:
                    if shutil.disk_usage(upload_dir).free < DISK_RESERVE_BYTES + len(chunk):
                        raise HTTPException(status_code=507, detail="本机剩余磁盘空间不足，已停止导入")
                    next_disk_check = size + DISK_CHECK_INTERVAL_BYTES
                digest_builder.update(chunk)
                stream.write(chunk)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    digest = digest_builder.hexdigest()
    existing = db.scalar(select(Document).where(Document.hash == digest))
    if existing:
        target.unlink(missing_ok=True)
        metadata = existing.metadata_json or {}
        routing_version = int(metadata.get("curriculum_routing_version") or 0)
        ingestion_run_id = int(metadata.get("ingestion_run_id") or 0)
        if routing_version < 2 or not ingestion_run_id or db.get(AiRun, ingestion_run_id) is None:
            task = ImportTask(
                document_id=existing.id, filename=filename, status="pending", stage="复用原文并重新执行语义归并",
                parse_progress=0, index_progress=0, extraction_progress=0, extraction_status="pending",
            )
            db.add(task); db.commit(); db.refresh(task)
            background_tasks.add_task(_process_background, task.id)
        else:
            task = ImportTask(
                document_id=existing.id, filename=filename, status="completed", stage="重复文件已复用",
                parse_progress=100, index_progress=100, extraction_progress=100,
                extraction_status=str((existing.metadata_json or {}).get("agent_summary_status") or "completed"),
            )
            db.add(task); db.commit(); db.refresh(task)
        return {"task_id": task.id, "document_id": existing.id, "status": task.status, "duplicate": True}
    document = Document(
        title=Path(filename).stem, document_type=document_type, file_path=str(target),
        mime_type=file.content_type or "application/octet-stream", size=size, hash=digest,
        course_id=course_id, metadata_json={"original_filename": file.filename},
    )
    db.add(document); db.flush()
    task = ImportTask(document_id=document.id, filename=filename, status="pending", stage="文件接收",
                      stages_json=[{"stage": "文件接收", "status": "completed"}])
    db.add(task); db.commit(); db.refresh(task)
    background_tasks.add_task(_process_background, task.id)
    return {"task_id": task.id, "document_id": document.id, "status": task.status, "duplicate": False}


@router.get("/documents")
def documents(db: Session = Depends(get_db), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=1000), search: str = "") -> dict[str, object]:
    query = select(Document); count = select(func.count(Document.id))
    if search:
        query, count = query.where(Document.title.contains(search)), count.where(Document.title.contains(search))
    rows = db.scalars(query.order_by(Document.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [{"id": row.id, "title": row.title, "document_type": row.document_type,
        "mime_type": row.mime_type, "size": row.size, "parse_status": row.parse_status,
        "index_status": row.index_status, "course_id": row.course_id, "created_at": row.created_at}
        for row in rows], "total": db.scalar(count) or 0, "page": page, "page_size": page_size}


@router.get("/documents/{document_id}")
def document(document_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    row = db.get(Document, document_id)
    if not row:
        raise HTTPException(status_code=404, detail="文档不存在")
    return {"id": row.id, "title": row.title, "document_type": row.document_type,
            "mime_type": row.mime_type, "size": row.size, "parse_status": row.parse_status,
            "index_status": row.index_status, "metadata": row.metadata_json}


@router.delete("/documents/{document_id}")
def delete_document(document_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    row = db.get(Document, document_id)
    if not row:
        raise HTTPException(status_code=404, detail="文档不存在")
    path = Path(row.file_path)
    delete_document_index(db, row.id)
    delete_document_vectors(db, row.id)
    remove_parsed_artifacts(row)
    db.execute(delete(ImportTask).where(ImportTask.document_id == row.id))
    db.delete(row)
    db.commit()
    try:
        data_dir = get_settings().data_dir.resolve()
        resolved = path.resolve()
        if resolved.is_relative_to(data_dir):
            resolved.unlink(missing_ok=True)
    except OSError:
        # The database deletion is authoritative. A later maintenance pass can
        # remove files that are temporarily locked by OCR or antivirus tools.
        pass
    return {"status": "deleted"}


@router.get("/documents/{document_id}/chunks")
def chunks(document_id: int, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    rows = db.scalars(select(DocumentChunk).where(DocumentChunk.document_id == document_id).order_by(DocumentChunk.chunk_index)).all()
    return [{"id": row.id, "chunk_index": row.chunk_index, "text": row.text, "page_number": row.page_number,
             "heading_path": row.heading_path_json, "source_id": row.document_id} for row in rows]


@router.post("/documents/{document_id}/parse")
def parse_again(
    document_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db),
) -> dict[str, object]:
    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    task = _queue_reprocessing(document, db, background_tasks, "等待重新解析与语义归并")
    return {"task_id": task.id, "status": task.status}


@router.post("/documents/{document_id}/index")
def index_document(document_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, object]:
    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    task = _queue_reprocessing(document, db, background_tasks, "等待重建本地索引")
    return {"status": "pending", "task_id": task.id}


@router.post("/documents/{document_id}/extract")
def extract_document(document_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, object]:
    document = db.get(Document, document_id)
    if not document:
        raise HTTPException(status_code=404, detail="文档不存在")
    task = _queue_reprocessing(document, db, background_tasks, "等待重新抽取与语义归并")
    return {"status": "pending", "task_id": task.id, "provider": "local_parser"}


@router.get("/import-tasks")
def import_tasks(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    # The renderer consumes a compact activity list; bound it so old import
    # history cannot make every data-center refresh grow without limit.
    rows = db.scalars(select(ImportTask).order_by(ImportTask.created_at.desc()).limit(200)).all()
    documents = {
        document.id: document for document in db.scalars(
            select(Document).where(Document.id.in_([row.document_id for row in rows if row.document_id]))
        ).all()
    } if rows else {}
    return [{"id": row.id, "document_id": row.document_id, "filename": row.filename, "status": row.status,
             "stage": row.stage, "parse_progress": row.parse_progress, "index_progress": row.index_progress,
             "extraction_progress": row.extraction_progress,
             "extraction_status": row.extraction_status, "error": row.error, "retry_count": row.retry_count,
             "agent_run_id": (documents.get(row.document_id).metadata_json or {}).get("ingestion_run_id")
             if documents.get(row.document_id) else None,
             "stages": row.stages_json} for row in rows]


@router.post("/import-tasks/{task_id}/cancel")
def cancel_import(task_id: int, db: Session = Depends(get_db)) -> dict[str, str]:
    task = db.get(ImportTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="导入任务不存在")
    task.cancelled = True; task.status = "cancelled"; db.commit()
    return {"status": "cancelled"}


@router.get("/tasks/{task_id}/events")
def task_events(task_id: int, db: Session = Depends(get_db)) -> StreamingResponse:
    task = db.get(ImportTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="导入任务不存在")
    def events():
        yield f"event: progress\ndata: {json.dumps({'stage': task.stage, 'parse': task.parse_progress, 'index': task.index_progress}, ensure_ascii=False)}\n\n"
        event = "complete" if task.status == "completed" else ("error" if task.status == "failed" else "progress")
        yield f"event: {event}\ndata: {json.dumps({'status': task.status, 'error': task.error}, ensure_ascii=False)}\n\n"
    return StreamingResponse(events(), media_type="text/event-stream")


@router.get("/search")
async def local_search(
    q: str = Query(min_length=1), limit: int = Query(5, ge=1, le=20),
    course_id: int | None = None, db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    from app.search.providers import LocalSearchProvider

    rows = await LocalSearchProvider(db, course_id=course_id).search(q, limit)
    return [{
        "title": row.title, "document_id": row.source_id, "page_number": row.page_number,
        "heading_path": row.heading_path, "excerpt": row.excerpt, "source_id": row.source_id,
        "source_type": row.source_type, "source_url": row.url,
    } for row in rows]
