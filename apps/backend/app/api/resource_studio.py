from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import LearningResource, ResourceBundle
from app.schemas.resource_studio import (
    ResourceBundleCreate, ResourceCompletionRequest, ResourceFeedbackRequest, ResourceQuestionImportRequest,
)
from app.services.personalized_resources import (
    bundle_payload, complete_learning_resource, create_resource_bundle, generate_resource_bundle,
    cancel_resource_bundle, import_practice_questions, record_resource_feedback, schedule_bundle,
    start_resource_learning, stop_resource_learning,
)

router = APIRouter(tags=["personalized-resources", "multi-agent"])


@router.get("/resource-bundles")
def list_bundles(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    rows = db.scalars(select(ResourceBundle).order_by(ResourceBundle.created_at.desc()).limit(30)).all()
    return [bundle_payload(db, row) for row in rows]


@router.post("/resource-bundles", status_code=status.HTTP_202_ACCEPTED)
def create_bundle(
    payload: ResourceBundleCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        bundle = create_resource_bundle(
            db,
            course_id=payload.course_id,
            point_id=payload.knowledge_point_id,
            goal=payload.goal.strip(),
            resource_types=payload.resource_types,
            question_routing_mode=payload.question_routing_mode,
            question_target_lesson_id=payload.question_target_lesson_id,
            question_import_mode=payload.question_import_mode,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    background_tasks.add_task(generate_resource_bundle, bundle.id)
    return bundle_payload(db, bundle)


@router.post("/resource-bundles/{bundle_id}/practice/import")
def import_bundle_practice(
    bundle_id: int,
    payload: ResourceQuestionImportRequest,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    bundle = db.get(ResourceBundle, bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="资源包不存在")
    try:
        question_ids = import_practice_questions(
            db, bundle, lesson_id=payload.lesson_id, question_indexes=payload.question_indexes,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"status": "pending_review", "question_ids": question_ids, "count": len(question_ids), "bundle": bundle_payload(db, bundle)}


@router.get("/resource-bundles/{bundle_id}")
def get_bundle(bundle_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    bundle = db.get(ResourceBundle, bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="资源包不存在")
    return bundle_payload(db, bundle)


@router.post("/resource-bundles/{bundle_id}/retry", status_code=status.HTTP_202_ACCEPTED)
def retry_bundle(bundle_id: int, background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict[str, object]:
    bundle = db.get(ResourceBundle, bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="资源包不存在")
    if bundle.status in {"queued", "running"}:
        raise HTTPException(status_code=409, detail="资源包正在生成")
    bundle.status = "queued"
    bundle.progress = 2
    bundle.current_stage = "等待重新生成"
    bundle.error = None
    db.commit()
    background_tasks.add_task(generate_resource_bundle, bundle.id)
    return bundle_payload(db, bundle)


@router.post("/resource-bundles/{bundle_id}/cancel")
def cancel_bundle(bundle_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    bundle = db.get(ResourceBundle, bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="资源包不存在")
    try:
        cancel_resource_bundle(db, bundle)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    return bundle_payload(db, bundle)


@router.post("/resource-bundles/{bundle_id}/schedule")
def add_bundle_to_plan(bundle_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    bundle = db.get(ResourceBundle, bundle_id)
    if not bundle:
        raise HTTPException(status_code=404, detail="资源包不存在")
    try:
        return schedule_bundle(db, bundle)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/learning-resources/{resource_id}/opened")
def mark_resource_opened(resource_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="学习资源不存在")
    if resource.usage_status == "unread":
        resource.usage_status = "viewing"
        db.commit()
    return {"id": resource.id, "usage_status": resource.usage_status}


@router.post("/learning-resources/{resource_id}/feedback")
def submit_resource_feedback(
    resource_id: int,
    payload: ResourceFeedbackRequest,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="学习资源不存在")
    try:
        return record_resource_feedback(
            db,
            resource,
            helpful=payload.helpful,
            difficulty_match=payload.difficulty_match,
            note=payload.note.strip(),
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/learning-resources/{resource_id}/study/start")
def start_resource_study(resource_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="学习资源不存在")
    try:
        return start_resource_learning(db, resource)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error


@router.post("/learning-resources/{resource_id}/study/stop")
def stop_resource_study(resource_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="学习资源不存在")
    try:
        return stop_resource_learning(db, resource)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@router.post("/learning-resources/{resource_id}/complete")
def complete_resource(
    resource_id: int,
    payload: ResourceCompletionRequest,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    resource = db.get(LearningResource, resource_id)
    if not resource:
        raise HTTPException(status_code=404, detail="学习资源不存在")
    try:
        return complete_learning_resource(
            db,
            resource,
            completion_percent=payload.completion_percent,
            self_rating=payload.self_rating,
            quiz_score=payload.quiz_score,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
