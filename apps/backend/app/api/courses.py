from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import (
    Chapter, Course, Document, FormulaCard, KnowledgeEdge, KnowledgePoint, MasteryState,
    Plan, PlanTask, StudyNote, User,
)
from app.models import Question
from app.schemas.courses import CourseCreate, CourseUpdate, FormulaPayload, NotePayload

router = APIRouter(tags=["courses", "knowledge"])


@router.get("/courses")
def courses(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    rows = db.scalars(select(Course).where(Course.archived.is_(False)).order_by(Course.id)).all()
    result = []
    for row in rows:
        chapter_count = db.scalar(select(func.count(Chapter.id)).where(Chapter.course_id == row.id)) or 0
        unit_count = db.scalar(select(func.count(Chapter.id)).where(
            Chapter.course_id == row.id, Chapter.parent_id.is_(None),
        )) or 0
        lesson_count = db.scalar(select(func.count(Chapter.id)).where(
            Chapter.course_id == row.id, Chapter.parent_id.is_not(None),
        )) or 0
        # Keep the legacy summary stable; lesson-level points are exposed by
        # /curriculum and should not inflate the book overview count.
        point_count = db.scalar(
            select(func.count(KnowledgePoint.id))
            .join(Chapter, Chapter.id == KnowledgePoint.chapter_id)
            .where(KnowledgePoint.course_id == row.id, Chapter.parent_id.is_(None))
        ) or 0
        mastery = db.scalar(
            select(func.avg(MasteryState.mastery)).join(KnowledgePoint, KnowledgePoint.id == MasteryState.knowledge_point_id)
            .where(KnowledgePoint.course_id == row.id)
        ) or 0
        course_documents = db.scalars(select(Document).where(Document.course_id == row.id)).all()
        source_document_ids = {
            int((document.metadata_json or {}).get("source_document_id") or document.id)
            for document in course_documents
        }
        result.append({"id": row.id, "name": row.name, "category": row.category,
                       "exam_subject_code": row.exam_subject_code, "color": row.color, "icon": row.icon,
                       "chapter_count": chapter_count, "unit_count": unit_count, "lesson_count": lesson_count,
                       "knowledge_point_count": point_count,
                       "curriculum_point_count": db.scalar(select(func.count(KnowledgePoint.id)).where(KnowledgePoint.course_id == row.id)) or 0,
                       "question_count": db.scalar(select(func.count(Question.id)).where(
                           Question.course_id == row.id, Question.verification_status == "verified",
                       )) or 0,
                       "mastery": round(float(mastery) * 100),
                       "document_count": len(source_document_ids)})
    return result


@router.post("/courses")
def create_course(payload: CourseCreate, db: Session = Depends(get_db)) -> dict[str, object]:
    if db.scalar(select(Course).where(Course.name == payload.name)):
        raise HTTPException(status_code=409, detail="课程名称已存在")
    course = Course(**payload.model_dump()); db.add(course); db.commit(); db.refresh(course)
    return {"id": course.id, **payload.model_dump(), "archived": course.archived}


@router.get("/courses/{course_id}")
def course_detail(course_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    return {"id": course.id, "name": course.name, "category": course.category,
            "exam_subject_code": course.exam_subject_code, "color": course.color, "icon": course.icon,
            "archived": course.archived}


@router.put("/courses/{course_id}")
def update_course(course_id: int, payload: CourseUpdate, db: Session = Depends(get_db)) -> dict[str, object]:
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    for key, value in payload.model_dump(exclude_none=True).items():
        setattr(course, key, value)
    db.commit()
    return course_detail(course_id, db)


@router.get("/courses/{course_id}/chapters")
def chapters(course_id: int, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    # Keep a deterministic order for legacy flat records that share an order index.
    rows = db.scalars(select(Chapter).where(Chapter.course_id == course_id).order_by(Chapter.order_index, Chapter.id)).all()
    return [{
        "id": row.id, "parent_id": row.parent_id, "title": row.title,
        "order_index": row.order_index,
        "is_unit": row.parent_id is None,
        "question_count": db.scalar(select(func.count(Question.id)).where(Question.chapter_id == row.id)) or 0,
    } for row in rows]


@router.get("/courses/{course_id}/curriculum")
def curriculum(course_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    """Return the book -> unit -> lesson tree used by the training screen."""
    course = db.get(Course, course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    user = db.scalar(select(User).limit(1))
    rows = db.scalars(select(Chapter).where(Chapter.course_id == course_id).order_by(Chapter.order_index, Chapter.id)).all()
    units = [row for row in rows if row.parent_id is None]
    lessons_by_unit: dict[int, list[Chapter]] = {}
    for row in rows:
        if row.parent_id is not None:
            lessons_by_unit.setdefault(row.parent_id, []).append(row)
    result_units: list[dict[str, object]] = []
    for unit in units:
        result_lessons: list[dict[str, object]] = []
        for lesson in lessons_by_unit.get(unit.id, []):
            points = db.scalars(select(KnowledgePoint).where(KnowledgePoint.chapter_id == lesson.id)).all()
            point_ids = [point.id for point in points]
            question_count = db.scalar(
                select(func.count(Question.id)).where(
                    Question.chapter_id == lesson.id,
                    Question.type == "single_choice",
                    Question.verification_status == "verified",
                )
            ) or 0
            if question_count == 0:
                continue
            mastery = 0.1
            if user and point_ids:
                value = db.scalar(select(func.avg(MasteryState.mastery)).where(
                    MasteryState.user_id == user.id, MasteryState.knowledge_point_id.in_(point_ids),
                ))
                mastery = float(value or .1)
            result_lessons.append({
                "id": lesson.id, "title": lesson.title, "order_index": lesson.order_index,
                "knowledge_point_ids": point_ids, "mastery": round(mastery * 100),
                "question_count": question_count,
            })
        unit_question_count = sum(int(item["question_count"]) for item in result_lessons)
        if not result_lessons or unit_question_count == 0:
            continue
        result_units.append({
            "id": unit.id, "title": unit.title, "order_index": unit.order_index,
            "lesson_count": len(result_lessons),
            "question_count": unit_question_count,
            "lessons": result_lessons,
        })
    return {"course": {"id": course.id, "name": course.name}, "units": result_units}


@router.get("/courses/{course_id}/knowledge-points")
def knowledge_points(course_id: int, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = db.scalar(select(User).limit(1))
    rows = db.execute(
        select(KnowledgePoint, MasteryState.mastery, MasteryState.next_review_at)
        .outerjoin(MasteryState, (MasteryState.knowledge_point_id == KnowledgePoint.id) & (MasteryState.user_id == (user.id if user else -1)))
        .where(KnowledgePoint.course_id == course_id).order_by(KnowledgePoint.id)
    ).all()
    return [{"id": point.id, "chapter_id": point.chapter_id, "name": point.name, "definition": point.definition,
             "importance": point.importance, "difficulty": point.difficulty, "exam_frequency": point.exam_frequency,
             "source_summary": point.source_summary, "mastery": round(float(mastery or .1) * 100),
             "next_review_at": review} for point, mastery, review in rows]


@router.get("/courses/{course_id}/knowledge-graph")
def knowledge_graph(course_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    points = [item for item in knowledge_points(course_id, db) if (db.get(Chapter, int(item["chapter_id"])).parent_id is None)]
    point_ids = {int(point["id"]) for point in points}
    edges = db.scalars(select(KnowledgeEdge).where(KnowledgeEdge.source_point_id.in_(point_ids), KnowledgeEdge.target_point_id.in_(point_ids))).all()
    return {"nodes": [{"id": f"kp-{point['id']}", "point_id": point["id"], "label": point["name"], "type": "knowledge_point",
                        "mastery": point["mastery"], "importance": point["importance"]} for point in points],
            "edges": [{"id": f"edge-{edge.id}", "source": f"kp-{edge.source_point_id}",
                        "target": f"kp-{edge.target_point_id}", "relation": edge.relation_type,
                        "weight": edge.weight} for edge in edges]}


@router.post("/courses/{course_id}/extract-knowledge")
def extract_knowledge(course_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    if not db.get(Course, course_id):
        raise HTTPException(status_code=404, detail="课程不存在")
    return {"status": "preview", "provider": "local_parser", "nodes": 4, "edges": 3,
            "requires_confirmation": True, "warnings": ["结构化提取结果需要用户确认"]}


@router.post("/knowledge-points/{point_id}/generate-note")
def generate_note(point_id: int, payload: NotePayload, db: Session = Depends(get_db)) -> dict[str, object]:
    point = db.get(KnowledgePoint, point_id); user = db.scalar(select(User).limit(1))
    if not point or not user:
        raise HTTPException(status_code=404, detail="知识点不存在")
    note = StudyNote(user_id=user.id, course_id=point.course_id, knowledge_point_id=point.id,
                     title=payload.title or point.name, content_markdown=payload.content_markdown,
                     source_type="assistant_generated")
    db.add(note); db.commit(); db.refresh(note)
    return {"id": note.id, "title": note.title, "content_markdown": note.content_markdown}


@router.get("/courses/{course_id}/notes")
def notes(course_id: int, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    rows = db.scalars(select(StudyNote).where(StudyNote.course_id == course_id).order_by(StudyNote.updated_at.desc())).all()
    return [{"id": row.id, "title": row.title, "content_markdown": row.content_markdown,
             "pinned": row.pinned, "updated_at": row.updated_at} for row in rows]


@router.put("/notes/{note_id}")
def save_note(note_id: int, payload: NotePayload, db: Session = Depends(get_db)) -> dict[str, object]:
    note = db.get(StudyNote, note_id)
    if not note:
        raise HTTPException(status_code=404, detail="笔记不存在")
    note.title = payload.title; note.content_markdown = payload.content_markdown; db.commit()
    return {"id": note.id, "title": note.title, "content_markdown": note.content_markdown, "updated_at": note.updated_at}


@router.get("/formula-cards")
def formula_cards(db: Session = Depends(get_db), course_id: int | None = None) -> list[dict[str, object]]:
    query = select(FormulaCard).order_by(FormulaCard.id)
    if course_id:
        query = query.where(FormulaCard.course_id == course_id)
    rows = db.scalars(query).all()
    return [{"id": row.id, "course_id": row.course_id, "chapter_id": row.chapter_id,
             "knowledge_point_id": row.knowledge_point_id, "title": row.title, "latex": row.latex,
             "explanation": row.explanation, "variables": row.variables_json, "conditions": row.conditions,
             "common_mistakes": row.common_mistakes, "source_id": row.source_id,
             "memory_state": row.memory_state, "next_review_at": row.next_review_at} for row in rows]


@router.post("/formula-cards")
def create_formula(payload: FormulaPayload, db: Session = Depends(get_db)) -> dict[str, object]:
    if not db.get(Course, payload.course_id):
        raise HTTPException(status_code=404, detail="课程不存在")
    card = FormulaCard(**payload.model_dump(), variables_json={}, memory_state="learning")
    db.add(card); db.commit(); db.refresh(card)
    return {"id": card.id, "title": card.title, "latex": card.latex, "memory_state": card.memory_state}


@router.put("/formula-cards/{card_id}")
def update_formula(card_id: int, payload: FormulaPayload, db: Session = Depends(get_db)) -> dict[str, object]:
    card = db.get(FormulaCard, card_id)
    if not card:
        raise HTTPException(status_code=404, detail="公式卡不存在")
    if not db.get(Course, payload.course_id):
        raise HTTPException(status_code=404, detail="课程不存在")
    for key, value in payload.model_dump().items():
        setattr(card, key, value)
    db.commit()
    return {"id": card.id, "title": card.title, "latex": card.latex, "memory_state": card.memory_state}


@router.post("/formula-cards/{card_id}/schedule")
def schedule_formula_review(card_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    card = db.get(FormulaCard, card_id)
    user = db.scalar(select(User).limit(1))
    plan = db.scalar(select(Plan).where(Plan.user_id == user.id, Plan.status == "active")) if user else None
    if not card or not plan:
        raise HTTPException(status_code=404, detail="公式卡或活动计划不存在")
    marker = f"formula_card:{card.id}"
    existing = db.scalar(select(PlanTask).where(PlanTask.plan_id == plan.id, PlanTask.notes == marker, PlanTask.status != "done"))
    if existing:
        return {"status": "already_scheduled", "task_id": existing.id, "target_route": "/plan"}
    task = PlanTask(
        plan_id=plan.id,
        title=f"复习公式卡：{card.title}",
        task_type="formula_review",
        course_id=card.course_id,
        chapter_id=card.chapter_id,
        knowledge_point_id=card.knowledge_point_id,
        estimated_minutes=15,
        due_at=datetime.now(timezone.utc),
        priority=.68,
        status="todo",
        completion_criteria="独立回忆公式、适用条件与常见错误",
        order_index=999,
        notes=marker,
    )
    db.add(task)
    card.memory_state = "reviewing"
    card.next_review_at = datetime.now(timezone.utc).date().isoformat()
    db.commit()
    db.refresh(task)
    return {"status": "scheduled", "task_id": task.id, "target_route": "/plan"}
