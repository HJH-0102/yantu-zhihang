import json
import re
from dataclasses import asdict
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.openai_compatible import DeepSeekProvider
from app.models import Course, KnowledgePoint, MasteryState, Question, QuestionCandidate, QuestionKnowledgePoint, User
from app.search.providers import BingRssSearchProvider, SearchResult, SoSearchProvider, SogouSearchProvider, source_authority


SYSTEM_PROMPT = """你是考研题目校验 Agent。你只输出 JSON，不输出 Markdown 或思维链。
根据给定知识点和公开网页搜索摘要，生成或规范化单项选择题，并独立校验唯一答案。
要求：每题恰好四个选项；answer 只能是 A/B/C/D；逐项说明每个选项为什么正确或错误；
不把 AI 生成题伪装成历年真题；资料不足或答案不唯一时不要输出该题。
输出格式：{"questions":[{"stem":"...","options":["...","...","...","..."],"answer":"A",
"option_analysis":{"A":"...","B":"...","C":"...","D":"..."},"summary":"...",
"difficulty":0.6,"confidence":0.9,"source_index":0,"extraction_mode":"extracted|generated_from_source"}]}"""


def _extract_json(content: str) -> dict[str, Any]:
    value = content.strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.IGNORECASE)
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        start, end = value.find("{"), value.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("题库 Agent 未返回可解析的题目结果")
        return json.loads(value[start:end + 1])


def _target_point(db: Session, course_id: int | None, knowledge_point_id: int | None) -> tuple[Course, KnowledgePoint, float]:
    if knowledge_point_id:
        point = db.get(KnowledgePoint, knowledge_point_id)
        if not point or course_id and point.course_id != course_id:
            raise ValueError("知识点不存在或不属于所选课程")
        course = db.get(Course, point.course_id)
        state = db.scalar(select(MasteryState).where(MasteryState.knowledge_point_id == point.id).order_by(MasteryState.mastery))
        return course, point, state.mastery if state else 0.1

    user = db.scalar(select(User).limit(1))
    query = (
        select(MasteryState, KnowledgePoint, Course)
        .join(KnowledgePoint, KnowledgePoint.id == MasteryState.knowledge_point_id)
        .join(Course, Course.id == KnowledgePoint.course_id)
        .order_by(MasteryState.mastery.asc(), KnowledgePoint.importance.desc())
    )
    if user:
        query = query.where(MasteryState.user_id == user.id)
    if course_id:
        query = query.where(KnowledgePoint.course_id == course_id)
    row = db.execute(query.limit(1)).first()
    if row:
        state, point, course = row
        return course, point, state.mastery
    point_query = select(KnowledgePoint).order_by(KnowledgePoint.importance.desc())
    if course_id:
        point_query = point_query.where(KnowledgePoint.course_id == course_id)
    point = db.scalar(point_query.limit(1))
    if not point:
        raise ValueError("当前课程没有可用知识点")
    return db.get(Course, point.course_id), point, 0.1


def _queries(course: Course, point: KnowledgePoint) -> list[str]:
    subject = course.exam_subject_code or course.name
    return [
        f'"{point.name}" {subject} 考研 试题 答案 site:edu.cn',
        f'"{point.name}" {subject} 考试大纲 样题',
        f'"{point.name}" 研究生招生 计算机 题目',
    ]


async def discover_question_candidates(
    db: Session,
    *,
    api_key: str,
    model: str,
    course_id: int | None,
    knowledge_point_id: int | None,
    count: int,
    difficulty: float,
) -> dict[str, Any]:
    if not api_key or not api_key.startswith("sk-") or not api_key.isascii():
        raise ValueError("Agent 服务凭据不可用")
    course, point, mastery = _target_point(db, course_id, knowledge_point_id)
    sources: list[SearchResult] = []
    used_query = ""
    for query in _queries(course, point):
        found: list[SearchResult] = []
        for provider in (SoSearchProvider(), SogouSearchProvider(), BingRssSearchProvider()):
            try:
                found = await provider.search(query, limit=8)
            except (httpx.HTTPError, TimeoutError, OSError, ValueError):
                continue
            if found:
                break
        if found:
            used_query = query
            known = {item.url for item in sources}
            sources.extend(
                item for item in found
                if item.url not in known and source_authority(item.url or "")[1]
            )
        if len(sources) >= 5:
            break
    if not sources:
        raise ValueError("未检索到可用的权威或高校公开资料，请稍后重试或更换知识点")

    context = "\n\n".join(
        f"[{index}] 标题：{item.title}\nURL：{item.url}\n摘要：{item.excerpt}"
        for index, item in enumerate(sources[:8])
    )
    prompt = (
        f"课程：{course.name}（{course.exam_subject_code or '无科目代码'}）\n"
        f"薄弱知识点：{point.name}\n当前掌握度：{mastery:.0%}\n"
        f"目标难度：{difficulty:.2f}\n需要题数：{count}\n\n公开来源：\n{context}"
    )
    response = await DeepSeekProvider(api_key=api_key, model=model).chat(
        [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        temperature=0.15,
        max_tokens=3600,
    )
    parsed = _extract_json(response.content)
    created: list[QuestionCandidate] = []
    for item in parsed.get("questions", [])[:count]:
        options = item.get("options")
        answer = str(item.get("answer", "")).upper()
        analysis = item.get("option_analysis")
        source_index = item.get("source_index", 0)
        if not isinstance(options, list) or len(options) != 4 or answer not in {"A", "B", "C", "D"}:
            continue
        if not isinstance(analysis, dict) or any(not str(analysis.get(key, "")).strip() for key in "ABCD"):
            continue
        if not isinstance(source_index, int) or not 0 <= source_index < len(sources):
            source_index = 0
        source = sources[source_index]
        confidence = max(0.0, min(1.0, float(item.get("confidence", 0))))
        if confidence < 0.72:
            continue
        explanation = str(item.get("summary", "")).strip() + "\n\n" + "\n".join(
            f"{key}：{analysis[key]}" for key in "ABCD"
        )
        candidate = QuestionCandidate(
            course_id=course.id,
            knowledge_point_id=point.id,
            search_query=used_query,
            source_title=source.title[:300],
            source_url=source.url or "",
            source_domain=(urlparse(source.url or "").hostname or "")[:160],
            source_excerpt=source.excerpt,
            source_official=source.official,
            extraction_mode=str(item.get("extraction_mode", "generated_from_source"))[:50],
            stem=str(item.get("stem", "")).strip(),
            options_json=[str(option).strip() for option in options],
            answer_json=answer,
            explanation=explanation.strip(),
            option_analysis_json={key: str(analysis[key]).strip() for key in "ABCD"},
            difficulty=max(0.0, min(1.0, float(item.get("difficulty", difficulty)))),
            confidence=confidence,
            verification_status="ai_verified",
            ai_model=response.model,
            metadata_json={"searched_sources": [asdict(source) for source in sources[:8]], "mastery": mastery},
        )
        if candidate.stem:
            db.add(candidate)
            created.append(candidate)
    if not created:
        raise ValueError("题库 Agent 未生成通过唯一答案校验的候选题")
    db.commit()
    for candidate in created:
        db.refresh(candidate)
    return {
        "course": {"id": course.id, "name": course.name},
        "knowledge_point": {"id": point.id, "name": point.name, "mastery": round(mastery, 4)},
        "searched_source_count": len(sources),
        "candidates": [candidate_payload(candidate) for candidate in created],
    }


def candidate_payload(candidate: QuestionCandidate) -> dict[str, Any]:
    return {
        "id": candidate.id,
        "course_id": candidate.course_id,
        "knowledge_point_id": candidate.knowledge_point_id,
        "stem": candidate.stem,
        "options": candidate.options_json,
        "answer": candidate.answer_json,
        "explanation": candidate.explanation,
        "option_analysis": candidate.option_analysis_json,
        "difficulty": candidate.difficulty,
        "confidence": candidate.confidence,
        "verification_status": candidate.verification_status,
        "source": {
            "title": candidate.source_title,
            "url": candidate.source_url,
            "domain": candidate.source_domain,
            "official": candidate.source_official,
            "excerpt": candidate.source_excerpt,
        },
        "extraction_mode": candidate.extraction_mode,
        "imported_question_id": candidate.imported_question_id,
    }


def import_candidate(db: Session, candidate_id: int) -> Question:
    candidate = db.get(QuestionCandidate, candidate_id)
    if not candidate:
        raise ValueError("候选题不存在")
    if candidate.imported_question_id:
        question = db.get(Question, candidate.imported_question_id)
        if question:
            return question
    question = Question(
        course_id=candidate.course_id,
        type="single_choice",
        stem=candidate.stem,
        options_json=candidate.options_json,
        answer_json=candidate.answer_json,
        explanation=candidate.explanation,
        difficulty=candidate.difficulty,
        source_type="official_web" if candidate.source_official else "academic_web",
        source_id=candidate.id,
        generated_by_ai=candidate.extraction_mode != "extracted",
        verification_status="verified",
        confidence=candidate.confidence,
    )
    db.add(question)
    db.flush()
    db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=candidate.knowledge_point_id, weight=1.0))
    candidate.imported_question_id = question.id
    candidate.verification_status = "imported"
    db.commit()
    db.refresh(question)
    return question
