"""Route document sections into the local 408 curriculum and build course notes."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.agents.core import VerificationAgent
from app.agents.schemas import VerificationInput
from app.ai.base import AIProvider
from app.ai.factory import create_provider
from app.core.config import get_settings
from app.importers.parser import chunk_blocks, parse_file
from app.models import AgentStep, AiRun, AppSetting, Chapter, Course, Document, DocumentChunk, KnowledgePoint
from app.services.curriculum import COURSE_ORDER


ROUTING_VERSION = 2
SUMMARY_DOCUMENT_TYPE = "Agent归并讲义"
COURSE_HINTS: dict[str, tuple[str, ...]] = {
    "数据结构": ("线性表", "链表", "栈", "队列", "二叉树", "图", "排序", "查找", "哈希", "散列", "KMP", "并查集"),
    "计算机组成原理": ("CPU", "ALU", "Cache", "DRAM", "SRAM", "指令", "补码", "浮点", "存储器", "总线", "中断", "DMA", "流水线"),
    "操作系统": ("进程", "线程", "调度", "死锁", "信号量", "虚拟内存", "页面置换", "文件系统", "磁盘调度", "临界区"),
    "计算机网络": ("TCP", "UDP", "IP", "OSI", "路由", "拥塞", "数据链路", "物理层", "网络层", "传输层", "ARP", "DNS", "HTTP", "CSMA"),
}


@dataclass(frozen=True)
class SemanticSection:
    section_id: int
    title: str
    heading_path: tuple[str, ...]
    text: str
    start_chunk: int
    end_chunk: int
    page_numbers: tuple[int, ...]


@dataclass(frozen=True)
class CurriculumRoute:
    key: str
    course_id: int
    course_name: str
    unit_id: int
    unit_title: str
    lesson_id: int
    lesson_title: str
    knowledge_point_id: int | None
    search_terms: tuple[str, ...]


@dataclass(frozen=True)
class RoutedSection:
    section: SemanticSection
    route: CurriculumRoute
    confidence: float
    reason: str
    method: str


@dataclass
class CurriculumIngestionResult:
    section_count: int
    matched_count: int
    pending_count: int
    course_count: int
    derived_document_ids: list[int]
    provider: str
    model: str
    status: str
    routing_run_id: int
    failed_unit_count: int = 0


ProgressCallback = Callable[[int, str], None]


def _setting(db: Session, key: str, fallback: object = "") -> object:
    value = db.scalar(select(AppSetting.value_json).where(AppSetting.key == key))
    return fallback if value is None else value


def _active_provider(db: Session) -> tuple[AIProvider | None, str, str]:
    settings = get_settings()
    if os.getenv("YANTU_DOCUMENT_FORCE_LOCAL") == "1":
        return None, "assisted_semantic_router", "curriculum-v2"
    if "test" in str(settings.data_dir).lower():
        return None, "local_semantic_router", "curriculum-v2"
    selected = str(_setting(db, "ai.provider", "deepseek"))
    if selected == "deepseek":
        api_key = settings.deepseek_api_key
        base_url = str(_setting(db, "deepseek.base_url", settings.deepseek_base_url))
        model = str(_setting(db, "deepseek.model", settings.deepseek_model))
    else:
        selected = "xfyun_spark"
        api_key = settings.xfyun_spark_api_key
        base_url = str(_setting(db, "xfyun_spark.base_url", settings.xfyun_spark_base_url))
        model = str(_setting(db, "xfyun_spark.model", settings.xfyun_spark_model))
    if not api_key:
        return None, "local_semantic_router", "curriculum-v2"
    return create_provider(provider=selected, api_key=api_key, base_url=base_url, model=model), selected, model


def _clean_heading(value: str) -> str:
    value = re.sub(r"[`*_#<>]", "", value)
    value = re.sub(r"^\s*\d+(?:\.\d+)*\s*", "", value)
    return re.sub(r"\s+", " ", value).strip(" ：:。")


def _compact(value: str) -> str:
    value = re.sub(r"!\[[^]]*]\([^)]*\)", " ", value)
    value = re.sub(r"<[^>]+>", " ", value)
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "", value).lower()


def _section_title(headings: tuple[str, ...], text: str, index: int) -> str:
    if headings:
        return _clean_heading(headings[-1]) or f"语义段 {index + 1}"
    first = next((line.strip() for line in text.splitlines() if line.strip()), "")
    return _clean_heading(first)[:80] or f"语义段 {index + 1}"


def build_semantic_sections(chunks: list[DocumentChunk], max_chars: int = 6_000) -> list[SemanticSection]:
    """Group adjacent chunks by Markdown heading; unheaded files fall back to bounded text groups."""
    groups: list[dict[str, object]] = []
    for chunk in chunks:
        headings = tuple(str(item) for item in (chunk.heading_path_json or []) if str(item).strip())
        can_merge = bool(groups) and groups[-1]["heading_path"] == headings
        can_merge = can_merge and len(str(groups[-1]["text"])) + len(chunk.text) <= max_chars
        if can_merge:
            groups[-1]["text"] = f"{groups[-1]['text']}\n\n{chunk.text}".strip()
            groups[-1]["end_chunk"] = chunk.chunk_index
            if chunk.page_number is not None:
                groups[-1]["pages"].add(chunk.page_number)  # type: ignore[union-attr]
            continue
        groups.append({
            "heading_path": headings,
            "text": chunk.text.strip(),
            "start_chunk": chunk.chunk_index,
            "end_chunk": chunk.chunk_index,
            "pages": {chunk.page_number} if chunk.page_number is not None else set(),
        })
    sections: list[SemanticSection] = []
    for index, group in enumerate(groups):
        text = str(group["text"]).strip()
        if not text:
            continue
        headings = group["heading_path"]
        sections.append(SemanticSection(
            section_id=len(sections),
            title=_section_title(headings, text, index),  # type: ignore[arg-type]
            heading_path=headings,  # type: ignore[arg-type]
            text=text,
            start_chunk=int(group["start_chunk"]),
            end_chunk=int(group["end_chunk"]),
            page_numbers=tuple(sorted(group["pages"])),  # type: ignore[arg-type]
        ))
    return sections


def _route_terms(course: Course, unit: Chapter, lesson: Chapter, point: KnowledgePoint | None) -> tuple[str, ...]:
    raw = [course.name, unit.title, lesson.title]
    if point:
        raw.extend([point.name, point.definition])
    raw.extend(COURSE_HINTS.get(course.name, ()))
    terms: list[str] = []
    for value in raw:
        for item in re.split(r"[；，。、（）()：:\s]+", value):
            cleaned = _clean_heading(item)
            if 2 <= len(cleaned) <= 32 and cleaned not in terms:
                terms.append(cleaned)
    return tuple(terms)


def curriculum_catalog(db: Session) -> list[CurriculumRoute]:
    courses = list(db.scalars(select(Course).where(Course.name.in_(COURSE_ORDER))).all())
    course_order = {name: index for index, name in enumerate(COURSE_ORDER)}
    courses.sort(key=lambda item: course_order.get(item.name, 99))
    routes: list[CurriculumRoute] = []
    for course in courses:
        chapters = list(db.scalars(
            select(Chapter).where(Chapter.course_id == course.id).order_by(Chapter.order_index, Chapter.id)
        ).all())
        units = {chapter.id: chapter for chapter in chapters if chapter.parent_id is None}
        points = {
            point.chapter_id: point for point in db.scalars(
                select(KnowledgePoint).where(KnowledgePoint.course_id == course.id)
            ).all()
        }
        for lesson in (chapter for chapter in chapters if chapter.parent_id is not None):
            unit = units.get(int(lesson.parent_id or 0))
            if not unit:
                continue
            point = points.get(lesson.id)
            routes.append(CurriculumRoute(
                key=f"{course.id}:{unit.id}:{lesson.id}",
                course_id=course.id,
                course_name=course.name,
                unit_id=unit.id,
                unit_title=unit.title,
                lesson_id=lesson.id,
                lesson_title=lesson.title,
                knowledge_point_id=point.id if point else None,
                search_terms=_route_terms(course, unit, lesson, point),
            ))
    return routes


def _route_score(section: SemanticSection, route: CurriculumRoute) -> float:
    heading = _compact(" ".join((*section.heading_path, section.title)))
    material = _compact(section.text[:2_400])
    score = 0.0
    lesson = _compact(_clean_heading(route.lesson_title))
    unit = _compact(_clean_heading(route.unit_title))
    course = _compact(route.course_name)
    if lesson and lesson in heading:
        score += 42
    elif lesson and lesson in material:
        score += 22
    if unit and unit in heading:
        score += 24
    elif unit and unit in material:
        score += 9
    if course and course in heading:
        score += 24
    for term in route.search_terms:
        compact = _compact(term)
        if len(compact) < 2:
            continue
        if compact in heading:
            score += min(14, 5 + len(compact))
        elif compact in material:
            score += min(7, 2 + len(compact) / 2)
    return score


def _candidates(
    section: SemanticSection,
    catalog: list[CurriculumRoute],
    preferred_course_id: int | None = None,
) -> list[tuple[CurriculumRoute, float]]:
    ranked = sorted((
        (route, _route_score(section, route) + (24 if route.course_id == preferred_course_id else 0))
        for route in catalog
    ), key=lambda item: item[1], reverse=True)
    selected = ranked[:7]
    selected_keys = {route.key for route, _ in selected}
    for course_name in COURSE_ORDER:
        best = next((item for item in ranked if item[0].course_name == course_name), None)
        if best and best[0].key not in selected_keys:
            selected.append(best)
            selected_keys.add(best[0].key)
    return selected[:10]


def _json_payload(content: str) -> object:
    cleaned = content.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start_candidates = [index for index in (cleaned.find("{"), cleaned.find("[")) if index >= 0]
    if start_candidates:
        cleaned = cleaned[min(start_candidates):]
    for end_char in ("}", "]"):
        end = cleaned.rfind(end_char)
        if end >= 0:
            try:
                return json.loads(cleaned[:end + 1])
            except json.JSONDecodeError:
                continue
    return json.loads(cleaned)


def _routing_prompt(batch: list[SemanticSection], candidates: dict[int, list[tuple[CurriculumRoute, float]]]) -> str:
    items = []
    for section in batch:
        options = [
            {
                "route": route.key,
                "course": route.course_name,
                "unit": route.unit_title,
                "lesson": route.lesson_title,
            }
            for route, _ in candidates[section.section_id]
        ]
        items.append({
            "section": section.section_id,
            "heading": " / ".join(section.heading_path) or section.title,
            "excerpt": section.text[:700],
            "candidates": options,
        })
    return (
        "你是408课程资料归档Agent。文件只是容器，每个语义段必须独立判断，可来自不同课程。"
        "请根据段落含义，从该段给出的本地目录候选中选择最精确的课时；证据不足或不属于408时返回null。"
        "不得因为相邻段落属于某课程就沿用分类，不得发明候选之外的route。"
        "只返回JSON对象，格式为："
        '{"items":[{"section":0,"route":"1:2:3或null","confidence":0.0,"reason":"不超过24字"}]}。\n'
        f"<sections>\n{json.dumps(items, ensure_ascii=False)}\n</sections>"
    )


def _local_choice(section: SemanticSection, options: list[tuple[CurriculumRoute, float]]) -> RoutedSection | None:
    if not options or options[0][1] < 4:
        return None
    route, score = options[0]
    other_course_score = max(
        (candidate_score for candidate, candidate_score in options if candidate.course_id != route.course_id),
        default=0,
    )
    course_margin = score - other_course_score
    if score < 8 and course_margin < 3:
        return None
    lesson_margin = score - (options[1][1] if len(options) > 1 else 0)
    if score < 8:
        confidence = min(0.49, 0.32 + score / 80 + max(0, course_margin) / 100)
        return RoutedSection(
            section, route, round(confidence, 3),
            "课程语义明确，具体课时位置保留待核对标记", "assisted_low_confidence",
        )
    confidence = min(0.89, 0.46 + score / 120 + max(0, lesson_margin) / 100)
    return RoutedSection(section, route, round(confidence, 3), "本地目录关键词与语义特征匹配", "local_fallback")


async def _route_sections(
    db: Session,
    document: Document,
    sections: list[SemanticSection],
    catalog: list[CurriculumRoute],
    provider: AIProvider | None,
    provider_name: str,
    model: str,
    progress: ProgressCallback | None,
) -> tuple[list[RoutedSection], int, int]:
    run = AiRun(
        task_type="document_curriculum_routing", provider=provider_name, model=model,
        status="running", input_summary=f"{document.title} · {len(sections)} 个语义段",
        started_at=datetime.now(timezone.utc),
    )
    db.add(run)
    db.flush()
    db.add(AgentStep(
        run_id=run.id, agent_name="DocumentSegmentationAgent", order_index=0, status="completed",
        input_summary=document.title,
        output_summary=f"依据标题层级和自然段边界建立 {len(sections)} 个语义段",
        tool_calls_json=[{"tool": "markdown_semantic_segmenter", "section_count": len(sections)}],
        citations_json=[], started_at=run.started_at, ended_at=datetime.now(timezone.utc),
    ))
    db.commit()
    lookup = {route.key: route for route in catalog}
    preferred_course_id = int((document.metadata_json or {}).get("declared_course_id") or document.course_id or 0) or None
    options = {
        section.section_id: _candidates(section, catalog, preferred_course_id)
        for section in sections
    }
    routed: dict[int, RoutedSection] = {}
    failed_batches = 0
    agent_batch_limit = max(0, int(os.getenv("YANTU_DOCUMENT_AGENT_BATCH_LIMIT", "0") or 0))
    batch_size = 16
    batches = [sections[index:index + batch_size] for index in range(0, len(sections), batch_size)]
    for batch_index, batch in enumerate(batches, start=1):
        started = datetime.now(timezone.utc)
        use_provider = provider is not None and (agent_batch_limit == 0 or batch_index <= agent_batch_limit)
        try:
            if not use_provider:
                local_count = 0
                for section in batch:
                    choice = _local_choice(section, options[section.section_id])
                    if choice:
                        routed[section.section_id] = choice
                        local_count += 1
                db.add(AgentStep(
                    run_id=run.id, agent_name="CurriculumRoutingAgent", order_index=batch_index,
                    status="completed", input_summary=f"语义段批次 {batch_index}/{len(batches)}",
                    output_summary=f"本地目录语义路由确认 {local_count} 段",
                    tool_calls_json=[{"tool": "local_curriculum_matcher", "batch": batch_index, "accepted": local_count}],
                    citations_json=[], started_at=started, ended_at=datetime.now(timezone.utc),
                ))
                db.commit()
                if progress:
                    progress(10 + round(batch_index / max(1, len(batches)) * 38), f"Agent语义归档 {batch_index}/{len(batches)}")
                continue
            response = await provider.chat(
                [
                    {"role": "system", "content": "只完成课程目录分类并输出JSON，不输出思维链。"},
                    {"role": "user", "content": _routing_prompt(batch, options)},
                ],
                temperature=0.05,
                max_tokens=2600,
                timeout=120,
            )
            payload = _json_payload(response.content)
            items = payload.get("items", []) if isinstance(payload, dict) else payload
            by_section = {int(item["section"]): item for item in items if isinstance(item, dict) and "section" in item}
            accepted = 0
            for section in batch:
                item = by_section.get(section.section_id, {})
                route_key = str(item.get("route") or "")
                candidate_keys = {route.key for route, _ in options[section.section_id]}
                route = lookup.get(route_key) if route_key in candidate_keys else None
                confidence = max(0.0, min(1.0, float(item.get("confidence") or 0)))
                if route and confidence >= 0.5:
                    routed[section.section_id] = RoutedSection(
                        section, route, round(confidence, 3),
                        str(item.get("reason") or "Agent语义匹配")[:120], "agent",
                    )
                    accepted += 1
                elif local := _local_choice(section, options[section.section_id]):
                    routed[section.section_id] = local
            db.add(AgentStep(
                run_id=run.id, agent_name="CurriculumRoutingAgent", order_index=batch_index,
                status="completed", input_summary=f"语义段批次 {batch_index}/{len(batches)}",
                output_summary=f"Agent审核 {len(batch)} 段，确认 {accepted} 段目录位置",
                tool_calls_json=[{"tool": "curriculum_candidate_matcher", "batch": batch_index, "accepted": accepted}],
                citations_json=[], started_at=started, ended_at=datetime.now(timezone.utc),
            ))
        except Exception as error:
            failed_batches += 1
            local_count = 0
            for section in batch:
                choice = _local_choice(section, options[section.section_id])
                if choice:
                    routed[section.section_id] = choice
                    local_count += 1
            db.add(AgentStep(
                run_id=run.id, agent_name="CurriculumRoutingAgent", order_index=batch_index,
                status="warning", input_summary=f"语义段批次 {batch_index}/{len(batches)}",
                output_summary=f"主Agent未完成本批判定，本地语义路由保留 {local_count} 段",
                tool_calls_json=[{"tool": "local_curriculum_matcher", "batch": batch_index, "accepted": local_count}],
                citations_json=[], error=f"{type(error).__name__}: {str(error)[:300]}",
                started_at=started, ended_at=datetime.now(timezone.utc),
            ))
        db.commit()
        if progress:
            progress(10 + round(batch_index / max(1, len(batches)) * 38), f"Agent语义归档 {batch_index}/{len(batches)}")
    result = [routed[index] for index in sorted(routed)]
    run.status = "completed" if failed_batches == 0 else "partial"
    run.output_summary = f"{len(sections)} 个语义段中 {len(result)} 个已匹配，{len(sections) - len(result)} 个待核对"
    run.token_usage = sum(max(1, len(section.text[:700]) // 2) for section in sections)
    run.ended_at = datetime.now(timezone.utc)
    db.commit()
    return result, run.id, failed_batches


def _source_citations(document: Document, rows: list[RoutedSection]) -> list[dict[str, object]]:
    citations = []
    for item in rows[:30]:
        page = item.section.page_numbers[0] if item.section.page_numbers else None
        citations.append({
            "document_name": document.title,
            "source_id": document.id,
            "source_type": "local_knowledge_base",
            "page_number": page,
            "page_range": list(item.section.page_numbers[:2]),
            "heading_path": list(item.section.heading_path),
            "chunk_range": [item.section.start_chunk, item.section.end_chunk],
            "excerpt": item.section.text[:500],
            "url": None,
        })
    return citations


def _summary_prompt(document: Document, course_name: str, unit_title: str, rows: list[RoutedSection]) -> str:
    material_parts = []
    used = 0
    for item in rows:
        excerpt = item.section.text[:1_300]
        block = (
            f"[片段{item.section.section_id} | 目标课时：{item.route.lesson_title} | "
            f"原文分块：{item.section.start_chunk}-{item.section.end_chunk}]\n{excerpt}"
        )
        if used + len(block) > 24_000:
            break
        material_parts.append(block)
        used += len(block)
    return (
        f"你是{course_name}课程资料整理Agent。请把来自《{document.title}》的语义段归并为“{unit_title}”单元讲义。"
        "严格按给定目标课时分组，只总结原文支持的内容；纠正明显排版噪声，但不得补写原文没有的事实。"
        "输出Markdown，每个覆盖到的课时使用三级标题，包含核心结论、易错边界和复习检查点。"
        "关键表述后标注[片段N]；材料不足时明确写出，不输出思维链。\n\n"
        f"<source_sections>\n{chr(10).join(material_parts)}\n</source_sections>"
    )


def _fallback_summary(rows: list[RoutedSection]) -> str:
    by_lesson: dict[tuple[int, str], list[RoutedSection]] = defaultdict(list)
    for item in rows:
        by_lesson[(item.route.lesson_id, item.route.lesson_title)].append(item)
    sections = []
    for (_, lesson_title), lesson_rows in by_lesson.items():
        sections.extend([f"### {lesson_title}", "", "#### 原文要点"])
        for item in lesson_rows[:8]:
            excerpt = re.sub(r"\s+", " ", item.section.text).strip()[:420]
            sections.append(f"- {excerpt} [片段{item.section.section_id}]")
        sections.extend(["", "> 当前内容由本地语义归档保留，待主Agent进一步校订。", ""])
    return "\n".join(sections).strip()


async def _summarize_units(
    db: Session,
    document: Document,
    routed: list[RoutedSection],
    provider: AIProvider | None,
    provider_name: str,
    model: str,
    progress: ProgressCallback | None,
) -> tuple[dict[int, list[tuple[int, str, str, int]]], int]:
    grouped: dict[tuple[int, int], list[RoutedSection]] = defaultdict(list)
    for item in routed:
        grouped[(item.route.course_id, item.route.unit_id)].append(item)
    ordered = sorted(grouped.items(), key=lambda item: (
        COURSE_ORDER.index(item[1][0].route.course_name), item[1][0].route.unit_id,
    ))
    course_sections: dict[int, list[tuple[int, str, str, int]]] = defaultdict(list)
    failed = 0
    agent_summary_limit = max(0, int(os.getenv("YANTU_DOCUMENT_AGENT_SUMMARY_LIMIT", "0") or 0))
    for index, ((course_id, unit_id), rows) in enumerate(ordered, start=1):
        first = rows[0]
        started = datetime.now(timezone.utc)
        use_provider = provider is not None and (agent_summary_limit == 0 or index <= agent_summary_limit)
        run = AiRun(
            task_type="document_chapter_summary",
            provider=provider_name if use_provider else "local_semantic_router",
            model=model if use_provider else "curriculum-v2",
            status="running", input_summary=f"{document.title} · {first.route.course_name} · {first.route.unit_title}",
            started_at=started,
        )
        db.add(run)
        db.flush()
        citations = _source_citations(document, rows)
        db.add(AgentStep(
            run_id=run.id, agent_name="ChapterMappingAgent", order_index=0, status="completed",
            input_summary=f"{len(rows)} 个语义段",
            output_summary=f"归并到 {first.route.course_name} / {first.route.unit_title}，覆盖 {len({row.route.lesson_id for row in rows})} 个课时",
            tool_calls_json=[{"tool": "curriculum_tree_match", "course_id": course_id, "unit_id": unit_id}],
            citations_json=citations, started_at=started, ended_at=datetime.now(timezone.utc),
        ))
        db.commit()
        if not use_provider:
            content = _fallback_summary(rows)
            step_status = "completed"
            step_error = None
        else:
            try:
                response = await provider.chat(
                    [
                        {"role": "system", "content": "只输出有来源支撑的课程归并讲义，不输出思维链。"},
                        {"role": "user", "content": _summary_prompt(document, first.route.course_name, first.route.unit_title, rows)},
                    ],
                    temperature=0.1,
                    max_tokens=3200,
                    timeout=150,
                )
                content = response.content.strip()
                step_status = "completed"
                step_error = None
            except Exception as error:
                failed += 1
                content = _fallback_summary(rows)
                step_status = "warning"
                step_error = f"{type(error).__name__}: {str(error)[:300]}"
        ended = datetime.now(timezone.utc)
        db.add(AgentStep(
            run_id=run.id, agent_name="ChapterSummaryAgent", order_index=1, status=step_status,
            input_summary=f"{len(rows)} 个已归档语义段", output_summary=content[:700],
            tool_calls_json=[], citations_json=citations, error=step_error,
            started_at=started, ended_at=ended,
        ))
        verification = await VerificationAgent().run({}, VerificationInput(content=content, citations=citations))
        db.add(AgentStep(
            run_id=run.id, agent_name="VerificationAgent", order_index=2, status="completed",
            input_summary="核对片段引用、目录边界与绝对表述", output_summary=verification.model_dump_json(),
            tool_calls_json=[], citations_json=citations, started_at=ended, ended_at=datetime.now(timezone.utc),
        ))
        run.status = "completed" if step_status == "completed" else "partial"
        run.output_summary = content[:1000]
        run.token_usage = max(1, len(content) // 2)
        run.ended_at = datetime.now(timezone.utc)
        course_sections[course_id].append((unit_id, first.route.unit_title, content, run.id))
        db.commit()
        if progress:
            progress(50 + round(index / max(1, len(ordered)) * 42), f"生成章节讲义 {index}/{len(ordered)}")
    return course_sections, failed


def _write_course_documents(
    db: Session,
    document: Document,
    routed: list[RoutedSection],
    summaries: dict[int, list[tuple[int, str, str, int]]],
    provider_name: str,
    model: str,
) -> list[int]:
    settings = get_settings()
    generated_dir = settings.data_dir / "generated"
    generated_dir.mkdir(parents=True, exist_ok=True)
    course_names = {item.route.course_id: item.route.course_name for item in routed}
    derived_ids: list[int] = []
    for course_id, unit_summaries in summaries.items():
        course_name = course_names[course_id]
        title = f"{document.title} · {course_name} · Agent归并讲义"
        sections = [
            f"# {document.title} - {course_name} Agent归并讲义",
            "",
            f"> 原始资料：{document.title}（本地文档 #{document.id}）",
            "> 归档方式：语义段切分 -> 本地408目录候选 -> 主Agent判定 -> 章节讲义 -> 引用校验",
            "> 同一原文件可同时归入多门课程；具体表述以片段引用对应的原文为准。",
        ]
        for _, unit_title, content, run_id in unit_summaries:
            sections.extend(["", "---", "", f"## {unit_title}", "", f"> Agent运行 #{run_id}", "", content.strip()])
        markdown = "\n".join(sections).strip() + "\n"
        path = generated_dir / f"document-{document.id}-course-{course_id}-agent-summary.md"
        path.write_text(markdown, encoding="utf-8")
        digest = hashlib.sha256(markdown.encode("utf-8")).hexdigest()
        derived = db.scalar(select(Document).where(Document.title == title))
        if not derived:
            derived = Document(
                title=title, document_type=SUMMARY_DOCUMENT_TYPE, file_path=str(path),
                mime_type="text/markdown", size=len(markdown.encode("utf-8")), hash=digest,
                course_id=course_id,
            )
            db.add(derived)
            db.flush()
        else:
            derived.file_path = str(path)
            derived.size = len(markdown.encode("utf-8"))
            derived.hash = digest
            derived.course_id = course_id
        derived.parse_status = "completed"
        derived.index_status = "completed"
        course_routes = [item for item in routed if item.route.course_id == course_id]
        derived.metadata_json = {
            "source_document_id": document.id,
            "source_name": document.title,
            "summary_provider": provider_name,
            "summary_model": model,
            "curriculum": f"408/{course_name}",
            "mapped_section_count": len(course_routes),
            "mapped_lesson_count": len({item.route.lesson_id for item in course_routes}),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        db.execute(delete(DocumentChunk).where(DocumentChunk.document_id == derived.id))
        for index, (text, page, headings) in enumerate(chunk_blocks(parse_file(path))):
            db.add(DocumentChunk(
                document_id=derived.id, chunk_index=index,
                text="\n".join([*headings, text]).strip(), page_number=page,
                heading_path_json=[course_name, *headings],
                vector_id=None, token_count=max(1, len(text) // 2),
            ))
        derived_ids.append(derived.id)
    stale = [
        item for item in db.scalars(select(Document).where(Document.document_type == SUMMARY_DOCUMENT_TYPE)).all()
        if (item.metadata_json or {}).get("source_document_id") == document.id and item.id not in derived_ids
    ]
    for item in stale:
        stale_path = Path(item.file_path)
        if stale_path.is_file() and stale_path.parent == generated_dir:
            stale_path.unlink(missing_ok=True)
        db.delete(item)
    db.flush()
    return derived_ids


def _route_metadata(item: RoutedSection) -> dict[str, object]:
    return {
        "section_id": item.section.section_id,
        "heading_path": list(item.section.heading_path),
        "chunk_range": [item.section.start_chunk, item.section.end_chunk],
        "course_id": item.route.course_id,
        "course": item.route.course_name,
        "unit_id": item.route.unit_id,
        "unit": item.route.unit_title,
        "lesson_id": item.route.lesson_id,
        "lesson": item.route.lesson_title,
        "knowledge_point_id": item.route.knowledge_point_id,
        "confidence": item.confidence,
        "reason": item.reason,
        "method": item.method,
    }


def summarize_document(
    db: Session,
    document: Document,
    progress: ProgressCallback | None = None,
) -> CurriculumIngestionResult:
    chunks = list(db.scalars(
        select(DocumentChunk).where(DocumentChunk.document_id == document.id).order_by(DocumentChunk.chunk_index)
    ).all())
    if not chunks:
        raise ValueError("文档尚未建立可归档的正文分块")
    sections = build_semantic_sections(chunks)
    catalog = curriculum_catalog(db)
    if not catalog:
        raise ValueError("本地408课程目录为空")
    provider, provider_name, model = _active_provider(db)
    if progress:
        progress(5, f"建立 {len(sections)} 个语义段")
    routed, routing_run_id, routing_failures = asyncio.run(_route_sections(
        db, document, sections, catalog, provider, provider_name, model, progress,
    ))
    if not routed:
        document.metadata_json = {
            **(document.metadata_json or {}),
            "curriculum_routing_version": ROUTING_VERSION,
            "agent_summary_status": "needs_review",
            "curriculum_routes": [],
            "curriculum_pending_sections": [
                {"section_id": section.section_id, "heading_path": list(section.heading_path),
                 "chunk_range": [section.start_chunk, section.end_chunk]}
                for section in sections
            ],
            "routing_run_id": routing_run_id,
        }
        db.commit()
        return CurriculumIngestionResult(
            len(sections), 0, len(sections), 0, [], provider_name, model,
            "needs_review", routing_run_id, routing_failures,
        )
    summaries, summary_failures = asyncio.run(_summarize_units(
        db, document, routed, provider, provider_name, model, progress,
    ))
    derived_ids = _write_course_documents(db, document, routed, summaries, provider_name, model)
    routed_ids = {item.section.section_id for item in routed}
    pending = [section for section in sections if section.section_id not in routed_ids]
    course_ids = sorted({item.route.course_id for item in routed})
    if document.course_id is None and len(course_ids) == 1:
        document.course_id = course_ids[0]
    elif len(course_ids) > 1:
        document.course_id = None
    assisted = provider_name == "assisted_semantic_router"
    status = "completed" if (provider is not None or assisted) and routing_failures == 0 and summary_failures == 0 else "partial"
    document.metadata_json = {
        **(document.metadata_json or {}),
        "curriculum_routing_version": ROUTING_VERSION,
        "agent_summary_status": status,
        "summary_provider": provider_name,
        "summary_model": model,
        "routing_run_id": routing_run_id,
        "curriculum_routes": [_route_metadata(item) for item in routed],
        "curriculum_pending_sections": [
            {"section_id": section.section_id, "heading_path": list(section.heading_path),
             "chunk_range": [section.start_chunk, section.end_chunk]}
            for section in pending
        ],
        "curriculum_course_ids": course_ids,
        "agent_summary_document_ids": derived_ids,
        "routing_completed_at": datetime.now(timezone.utc).isoformat(),
    }
    db.commit()
    if progress:
        progress(100, f"已归并 {len(routed)} 段，{len(pending)} 段待核对")
    return CurriculumIngestionResult(
        section_count=len(sections), matched_count=len(routed), pending_count=len(pending),
        course_count=len(course_ids), derived_document_ids=derived_ids,
        provider=provider_name, model=model, status=status, routing_run_id=routing_run_id,
        failed_unit_count=summary_failures + routing_failures,
    )
