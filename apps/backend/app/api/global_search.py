from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import Course, Document, KnowledgePoint, PlanTask, Question, School, SchoolProgram

router = APIRouter(tags=["global-search"])

KIND_ORDER = {
    "school": 0,
    "program": 1,
    "course": 2,
    "knowledge": 3,
    "question": 4,
    "document": 5,
    "task": 6,
}


def _score(query: str, title: str, supporting: str = "") -> int:
    needle = query.casefold()
    primary = title.casefold()
    secondary = supporting.casefold()
    if primary == needle:
        return 100
    if primary.startswith(needle):
        return 92
    if needle in primary:
        return 82
    if needle in secondary:
        return 65
    return 40


def _item(
    *, kind: str, entity_id: int, title: str, subtitle: str, description: str,
    route: str, badge: str, score: int,
) -> dict[str, object]:
    return {
        "key": f"{kind}:{entity_id}",
        "kind": kind,
        "entity_id": entity_id,
        "title": title,
        "subtitle": subtitle,
        "description": description[:180],
        "route": route,
        "badge": badge,
        "score": score,
    }


@router.get("/global-search")
def global_search(
    q: str = Query(min_length=1, max_length=100),
    limit: int = Query(default=30, ge=5, le=50),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    query = q.strip()
    if not query:
        return {"query": q, "total": 0, "items": []}
    items: list[dict[str, object]] = []

    schools = db.scalars(
        select(School).where(or_(
            School.name.contains(query), School.province.contains(query), School.city.contains(query),
        )).order_by(School.name).limit(8)
    ).all()
    for school in schools:
        program = db.scalar(select(SchoolProgram).where(SchoolProgram.school_id == school.id).order_by(SchoolProgram.id))
        route = f"/schools/{school.id}/programs/{program.id}" if program else f"/schools?search={quote(school.name)}"
        supporting = f"{school.province} {school.city} {school.level} {' '.join(school.tags_json)}"
        items.append(_item(
            kind="school", entity_id=school.id, title=school.name,
            subtitle=f"{school.province} · {school.city}", description=" · ".join(school.tags_json[:4]) or school.level,
            route=route, badge=school.level, score=_score(query, school.name, supporting),
        ))

    programs = db.execute(
        select(SchoolProgram, School).join(School, School.id == SchoolProgram.school_id).where(or_(
            SchoolProgram.program_name.contains(query), SchoolProgram.program_code.contains(query),
            SchoolProgram.college.contains(query), School.name.contains(query),
        )).order_by(School.name, SchoolProgram.program_name).limit(8)
    ).all()
    for program, school in programs:
        supporting = f"{school.name} {program.college} {program.program_code} {program.study_mode}"
        items.append(_item(
            kind="program", entity_id=program.id, title=program.program_name,
            subtitle=f"{school.name} · {program.college}",
            description=f"{program.program_code} · {program.degree_type} · {program.study_mode}",
            route=f"/schools/{school.id}/programs/{program.id}", badge=program.program_code,
            score=_score(query, program.program_name, supporting),
        ))

    courses = db.scalars(
        select(Course).where(Course.archived.is_(False), or_(
            Course.name.contains(query), Course.category.contains(query), Course.exam_subject_code.contains(query),
        )).order_by(Course.name).limit(6)
    ).all()
    for course in courses:
        supporting = f"{course.category} {course.exam_subject_code or ''}"
        items.append(_item(
            kind="course", entity_id=course.id, title=course.name, subtitle=course.category,
            description=f"考试科目代码 {course.exam_subject_code}" if course.exam_subject_code else "课程、资料、题库与学习记录",
            route=f"/courses/{course.id}/workspace", badge="课程", score=_score(query, course.name, supporting),
        ))

    points = db.execute(
        select(KnowledgePoint, Course).join(Course, Course.id == KnowledgePoint.course_id).where(
            KnowledgePoint.status == "active",
            or_(KnowledgePoint.name.contains(query), KnowledgePoint.definition.contains(query)),
        ).order_by(KnowledgePoint.importance.desc(), KnowledgePoint.name).limit(10)
    ).all()
    for point, course in points:
        items.append(_item(
            kind="knowledge", entity_id=point.id, title=point.name, subtitle=f"{course.name} · 知识点",
            description=point.definition, route=f"/courses/{course.id}/workspace?point={point.id}&tab=lecture",
            badge=f"重要度 {round(point.importance * 100)}", score=_score(query, point.name, point.definition) + round(point.importance * 5),
        ))

    questions = db.execute(
        select(Question, Course).join(Course, Course.id == Question.course_id).where(
            Question.verification_status == "verified", Question.stem.contains(query),
        ).order_by(Question.confidence.desc(), Question.id).limit(8)
    ).all()
    for question, course in questions:
        items.append(_item(
            kind="question", entity_id=question.id, title=question.stem, subtitle=f"{course.name} · {question.type}",
            description=f"难度 {round(question.difficulty * 100)} · {question.source_year or '本地题库'}",
            route=f"/questions?search={quote(question.stem[:80])}", badge="已验证",
            score=_score(query, question.stem) + round(question.confidence * 4),
        ))

    documents = db.scalars(
        select(Document).where(or_(Document.title.contains(query), Document.document_type.contains(query)))
        .order_by(Document.updated_at.desc()).limit(8)
    ).all()
    for document in documents:
        items.append(_item(
            kind="document", entity_id=document.id, title=document.title,
            subtitle=f"{document.document_type} · {max(1, round(document.size / 1024))} KB",
            description=f"解析 {document.parse_status} · 索引 {document.index_status}",
            route=f"/data-center?search={quote(document.title)}", badge=document.mime_type.split("/")[-1].upper(),
            score=_score(query, document.title, document.document_type),
        ))

    tasks = db.scalars(
        select(PlanTask).where(or_(PlanTask.title.contains(query), PlanTask.notes.contains(query)))
        .order_by(PlanTask.status, PlanTask.priority.desc()).limit(6)
    ).all()
    for task in tasks:
        items.append(_item(
            kind="task", entity_id=task.id, title=task.title, subtitle=f"计划任务 · {task.estimated_minutes} 分钟",
            description=task.completion_criteria, route="/plan", badge="已完成" if task.status == "done" else "待完成",
            score=_score(query, task.title, task.notes),
        ))

    items.sort(key=lambda item: (-int(item["score"]), KIND_ORDER[str(item["kind"])], str(item["title"])))
    unique: list[dict[str, object]] = []
    seen: set[str] = set()
    for item in items:
        key = str(item["key"])
        if key not in seen:
            seen.add(key)
            unique.append(item)
    return {"query": query, "total": len(unique), "items": unique[:limit]}
