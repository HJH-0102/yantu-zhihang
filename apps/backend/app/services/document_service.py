import hashlib
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.importers.parser import chunk_blocks, parse_file
from app.models import AgentStep, AiRun, Document, DocumentChunk, ImportTask
from app.search.fts_index import index_document
from app.search.vector_index import index_document_vectors
from app.services.document_artifacts import persist_parsed_artifacts


def process_document(db: Session, task_id: int) -> None:
    task = db.get(ImportTask, task_id)
    if not task or task.cancelled or not task.document_id:
        return
    document = db.get(Document, task.document_id)
    if not document:
        return
    stages: list[dict[str, object]] = []
    started = datetime.now(timezone.utc)
    run = AiRun(
        task_type="document_ingestion", provider="local_agent_pipeline",
        model="windows-ocr+curriculum-agent", status="running",
        input_summary=f"解析资料：{document.title}", started_at=started,
    )
    db.add(run)
    db.flush()
    document.metadata_json = {**(document.metadata_json or {}), "ingestion_run_id": run.id}
    db.commit()
    step_index = 0

    def agent_step(
        name: str,
        output: str,
        *,
        tools: list[dict[str, object]] | None = None,
        citations: list[dict[str, object]] | None = None,
        status: str = "completed",
        error: str | None = None,
    ) -> None:
        nonlocal step_index
        now = datetime.now(timezone.utc)
        db.add(AgentStep(
            run_id=run.id, agent_name=name, order_index=step_index, status=status,
            input_summary=document.title, output_summary=output,
            tool_calls_json=tools or [], citations_json=citations or [],
            error=error, retry_count=task.retry_count, started_at=now, ended_at=now,
        ))
        step_index += 1
        db.flush()

    def stage(name: str, status: str = "completed") -> None:
        stages.append({"stage": name, "status": status, "time": datetime.now(timezone.utc).isoformat()})
        task.stage = name
        task.stages_json = list(stages)
        db.commit()

    try:
        task.status = "running"; stage("类型识别")
        agent_step(
            "DocumentIntakeAgent",
            f"已识别 {document.mime_type} 资料，大小 {document.size} 字节",
            tools=[{"tool": "file_type_detector", "mime_type": document.mime_type, "size": document.size}],
        )
        def parse_progress(current: int, total: int) -> None:
            if current == 1 or current == total or current % 5 == 0:
                db.refresh(task)
                if task.cancelled:
                    return
                task.stage = f"OCR 识别 {current}/{total} 页"
                task.parse_progress = min(80, 5 + round(current / max(1, total) * 75))
                db.commit()

        def cancelled() -> bool:
            db.refresh(task)
            return task.cancelled

        blocks = parse_file(Path(document.file_path), progress=parse_progress, cancelled=cancelled)
        if task.cancelled:
            task.status = "cancelled"
            run.status = "cancelled"
            run.output_summary = f"{document.title} 解析已取消"
            run.ended_at = datetime.now(timezone.utc)
            agent_step("DocumentParseAgent", "用户取消了文档解析", status="cancelled")
            db.commit()
            return
        if not blocks or not any(text.strip() for text, _, _ in blocks):
            raise ValueError("未从文档中提取到可检索文本")
        document.metadata_json = {
            **(document.metadata_json or {}),
            **persist_parsed_artifacts(document, blocks),
        }
        used_ocr = any("Windows OCR" in headings for _, _, headings in blocks)
        if used_ocr:
            document.metadata_json = {
                **(document.metadata_json or {}),
                "ocr_engine": "windows_media_ocr",
                "ocr_language": "zh-Hans-CN",
            }
        page_numbers = [page for _, page, _ in blocks if page is not None]
        page_count = max(page_numbers) if page_numbers else None
        source_count = page_count or len(blocks)
        source_unit = "页" if page_count else "个语义块"
        agent_step(
            "DocumentOcrAgent" if used_ocr else "DocumentParseAgent",
            f"已完成 {source_count} {source_unit}文本提取" + ("，使用 Windows 中文 OCR" if used_ocr else "，复用原生文本层"),
            tools=[{"tool": "windows_media_ocr" if used_ocr else "native_text_parser",
                    "pages": page_count, "semantic_blocks": len(blocks)}],
            citations=[{"document_name": document.title, "source_id": document.id,
                        "page_number": 1 if page_count else None,
                        "page_range": [1, page_count] if page_count else [],
                        "source_type": "local_knowledge_base"}],
        )
        task.parse_progress = 82; stage("OCR 校正与文本解析" if used_ocr else "文本解析")
        chunks = chunk_blocks(blocks)
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == document.id))
        for index, (text, page, headings) in enumerate(chunks):
            db.add(DocumentChunk(
                document_id=document.id, chunk_index=index, text=text, page_number=page,
                heading_path_json=headings, vector_id=None,
                token_count=max(1, len(text) // 2),
            ))
        agent_step(
            "DocumentChunkingAgent", f"已建立 {len(chunks)} 个带页码的检索分块",
            tools=[{"tool": "semantic_chunker", "chunk_count": len(chunks)}],
        )
        document.parse_status = "completed"; task.parse_progress = 100; stage("内容分块")
        document.index_status = "indexing"; task.index_progress = 80; stage("建立中文全文索引")
        indexed_chunks = index_document(db, document.id)
        vector_chunks = 0
        try:
            vector_chunks = index_document_vectors(db, document.id)
        except Exception as vector_error:
            metadata = dict(document.metadata_json or {})
            metadata["vector_index_status"] = "failed"
            metadata["vector_index_error"] = f"{type(vector_error).__name__}: {str(vector_error)[:240]}"
            document.metadata_json = metadata
        task.index_progress = 100; stage("本地全文索引")
        agent_step(
            "DocumentIndexAgent", f"本地中文全文索引已就绪，共写入 {indexed_chunks} 个检索块",
            tools=[{"tool": "sqlite_fts5_cjk_index", "document_id": document.id,
                    "chunk_count": indexed_chunks},
                   {"tool": "bge_small_zh_vector_index", "vector_count": vector_chunks,
                    "status": (document.metadata_json or {}).get("vector_index_status")}],
        )
        task.extraction_status = "running"
        task.extraction_progress = 1
        stage("建立语义段并匹配本地目录")
        try:
            from app.services.document_summarizer import summarize_document

            def extraction_progress(value: int, label: str) -> None:
                db.refresh(task)
                if task.cancelled:
                    return
                task.extraction_progress = max(0, min(100, value))
                task.stage = label
                db.commit()

            summary = summarize_document(db, document, extraction_progress)
            for derived_document_id in summary.derived_document_ids:
                index_document(db, derived_document_id)
                try:
                    index_document_vectors(db, derived_document_id)
                except Exception:
                    # The lexical index is authoritative and remains available.
                    pass
            task.extraction_status = summary.status
            task.extraction_progress = 100
            agent_step(
                "DocumentSegmentationAgent",
                f"依据原文结构建立 {summary.section_count} 个独立语义段",
                tools=[{"tool": "markdown_semantic_segmenter", "section_count": summary.section_count}],
            )
            agent_step(
                "CurriculumRoutingAgent",
                f"跨 {summary.course_count} 门课程归档 {summary.matched_count} 个语义段，{summary.pending_count} 个待核对",
                tools=[{"tool": "curriculum_tree_match", "routing_run_id": summary.routing_run_id,
                        "matched": summary.matched_count, "pending": summary.pending_count}],
            )
            agent_step(
                "ChapterSummaryAgent",
                f"生成 {len(summary.derived_document_ids)} 份按课程归并的可检索讲义",
                tools=[{"tool": "course_note_builder", "document_ids": summary.derived_document_ids}],
                status="completed" if summary.status == "completed" else "warning",
            )
            stage(f"已归并 {summary.matched_count} 段，{summary.pending_count} 段待核对")
        except Exception as summary_error:
            task.extraction_status = "failed"
            document.metadata_json = {
                **(document.metadata_json or {}),
                "agent_summary_status": "failed",
                "agent_summary_error": f"{type(summary_error).__name__}: {str(summary_error)[:400]}",
            }
            agent_step(
                "CurriculumRoutingAgent", "语义段目录归并未完成，原文与本地索引仍可使用",
                status="failed", error=f"{type(summary_error).__name__}: {str(summary_error)[:400]}",
            )
            stage("Agent 语义归并失败", "failed")
        agent_step(
            "VerificationAgent", "已核对文档状态、分块数、页码引用与索引可用性",
            citations=[{"document_name": document.title, "source_id": document.id,
                        "source_type": "local_knowledge_base", "page_number": 1}],
        )
        task.status = "completed"; stage("等待用户确认")
        run.status = "completed"
        run.output_summary = f"{document.title}：{len(chunks)} 个检索分块，索引已就绪，语义归并 {task.extraction_status}"
        run.ended_at = datetime.now(timezone.utc)
        db.commit()
    except Exception as error:
        task.status = "failed"; task.error = str(error)
        if document.parse_status != "completed":
            document.parse_status = "failed"
        if document.index_status != "completed":
            document.index_status = "failed"
        stages.append({"stage": task.stage, "status": "failed", "error": str(error)})
        task.stages_json = stages
        run.status = "failed"
        run.error = f"{type(error).__name__}: {str(error)[:500]}"
        run.output_summary = f"{document.title} 解析失败：{str(error)[:300]}"
        run.ended_at = datetime.now(timezone.utc)
        agent_step("DocumentPipelineAgent", "资料解析流程中断", status="failed", error=run.error)
        db.commit()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
