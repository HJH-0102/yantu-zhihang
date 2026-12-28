from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.session import get_db
from app.models import ProfileDimension, ProfileEvidence, ProfileHistory, User, UserGoal
from app.schemas.resource_studio import ProfileDialogueRequest
from app.schemas.profile import DimensionResponse, EvidenceResponse, ProfileGoal, ProfileResponse, ProfileUpdate
from app.services.learning_evidence import recent_learning_evidence
from app.services.learning_decisions import recent_learning_decisions, record_learning_decision
from app.services.profile_dialogue import ensure_competition_dimensions, latest_profile_conversation, profile_dialogue

router = APIRouter(prefix="/profile", tags=["profile"])


def _get_user(db: Session) -> User:
    user = db.scalar(select(User).options(selectinload(User.goal)).limit(1))
    if not user or not user.goal:
        raise HTTPException(status_code=404, detail="尚未初始化用户画像")
    return user


@router.get("", response_model=ProfileResponse)
def get_profile(db: Session = Depends(get_db)) -> ProfileResponse:
    user = _get_user(db)
    goal = user.goal
    assert goal is not None
    return ProfileResponse(
        id=user.id,
        nickname=user.nickname,
        demo_mode=user.demo_mode,
        goal=ProfileGoal(
            exam_year=goal.exam_year,
            target_major=goal.target_major,
            target_regions=goal.target_regions_json,
            risk_preference=goal.risk_preference,
            daily_study_hours=goal.daily_study_hours,
            expected_score=goal.expected_score,
        ),
    )


@router.put("", response_model=ProfileResponse)
def update_profile(payload: ProfileUpdate, db: Session = Depends(get_db)) -> ProfileResponse:
    user = _get_user(db)
    goal = user.goal
    assert goal is not None
    values = payload.model_dump(exclude_none=True)
    if "nickname" in values:
        user.nickname = values.pop("nickname")
    mapping = {"target_regions": "target_regions_json"}
    for key, value in values.items():
        setattr(goal, mapping.get(key, key), value)
    db.commit()
    return get_profile(db)


@router.get("/dimensions", response_model=list[DimensionResponse])
def dimensions(db: Session = Depends(get_db)) -> list[DimensionResponse]:
    user = _get_user(db)
    ensure_competition_dimensions(db, user)
    rows = db.scalars(
        select(ProfileDimension)
        .where(ProfileDimension.user_id == user.id)
        .options(selectinload(ProfileDimension.evidences))
        .order_by(ProfileDimension.id)
    ).all()
    return [
        DimensionResponse(
            key=row.key,
            value=row.value_json,
            confidence=row.confidence,
            updated_at=row.updated_at,
            evidence_count=len(row.evidences),
        )
        for row in rows
    ]


@router.get("/dimensions/{key}/evidence", response_model=list[EvidenceResponse])
def dimension_evidence(key: str, db: Session = Depends(get_db)) -> list[EvidenceResponse]:
    user = _get_user(db)
    dimension = db.scalar(
        select(ProfileDimension).where(ProfileDimension.user_id == user.id, ProfileDimension.key == key)
    )
    if not dimension:
        raise HTTPException(status_code=404, detail="画像维度不存在")
    rows = db.scalars(select(ProfileEvidence).where(ProfileEvidence.dimension_id == dimension.id)).all()
    return [EvidenceResponse.model_validate(row, from_attributes=True) for row in rows]


@router.get("/history")
def profile_history(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = _get_user(db)
    rows = db.scalars(
        select(ProfileHistory).where(ProfileHistory.user_id == user.id).order_by(ProfileHistory.created_at.desc())
    ).all()
    return [
        {"key": row.dimension_key, "old": row.old_value_json, "new": row.new_value_json,
         "reason": row.reason, "created_at": row.created_at}
        for row in rows
    ]


@router.get("/evidence-events")
def evidence_events(limit: int = Query(12, ge=1, le=50), db: Session = Depends(get_db)) -> list[dict[str, object]]:
    user = _get_user(db)
    rows = recent_learning_evidence(db, user_id=user.id, limit=limit)
    return [
        {
            "id": row.id,
            "source_type": row.source_type,
            "source_id": row.source_id,
            "course_id": row.course_id,
            "knowledge_point_id": row.knowledge_point_id,
            "task_id": row.task_id,
            "summary": row.summary,
            "payload": row.payload_json,
            "confidence": row.confidence,
            "occurred_at": row.occurred_at,
        }
        for row in rows
    ]


@router.get("/memory")
def memory_snapshot(db: Session = Depends(get_db)) -> dict[str, object]:
    user = _get_user(db)
    dimensions = db.scalars(
        select(ProfileDimension).where(ProfileDimension.user_id == user.id).order_by(ProfileDimension.updated_at.desc()).limit(12)
    ).all()
    history = db.scalars(
        select(ProfileHistory).where(ProfileHistory.user_id == user.id).order_by(ProfileHistory.created_at.desc()).limit(8)
    ).all()
    return {
        "user_id": user.id,
        "dimensions": [
            {"key": row.key, "value": row.value_json, "confidence": row.confidence, "updated_at": row.updated_at}
            for row in dimensions
        ],
        "profile_history": [
            {"key": row.dimension_key, "old": row.old_value_json, "new": row.new_value_json,
             "reason": row.reason, "created_at": row.created_at}
            for row in reversed(history)
        ],
        "evidence_events": [
            {"id": row.id, "source_type": row.source_type, "summary": row.summary,
             "payload": row.payload_json, "confidence": row.confidence, "occurred_at": row.occurred_at}
            for row in recent_learning_evidence(db, user_id=user.id, limit=12)
        ],
        "decisions": [
            {"id": row.id, "type": row.decision_type, "trigger": row.trigger_summary,
             "reason": row.reason, "status": row.status, "created_at": row.created_at}
            for row in reversed(recent_learning_decisions(db, user_id=user.id, limit=8))
        ],
    }


@router.post("/reflections/run")
def run_reflection(db: Session = Depends(get_db)) -> dict[str, object]:
    """Create a reviewable reflection proposal without directly modifying a plan."""
    user = _get_user(db)
    events = recent_learning_evidence(db, user_id=user.id, limit=8)
    if not events:
        return {"status": "needs_evidence", "message": "暂无足够学习证据，完成一次练习、任务或画像对话后再进行反思。"}
    latest = events[-1]
    if latest.source_type == "practice_attempt" and not bool(latest.payload_json.get("correct")):
        suggestions = ["复核本题关联知识点", "完成一组同类练习", "在复测后重新评估掌握度"]
    elif latest.source_type == "profile_dialogue":
        suggestions = ["补充一条具体任务结果", "根据画像薄弱维度进入针对性练习"]
    elif latest.source_type == "task_completion":
        suggestions = ["查看当前计划中的下一项高优先级任务", "记录本次学习结果并继续巩固"]
    else:
        suggestions = ["补充一次可量化练习结果", "检查未完成任务并确认下一步安排"]
    reason = f"基于最近学习证据：{latest.summary}。反思建议仅供确认，不直接修改计划。"
    decision = record_learning_decision(
        db,
        user_id=user.id,
        decision_type="reflection",
        trigger_type=latest.source_type,
        trigger_summary=latest.summary,
        before={"latest_evidence_id": latest.id},
        after={"suggested_actions": suggestions, "writeback_required": True},
        evidence_event_ids=[item.id for item in events],
        reason=reason,
        status="proposed",
    )
    db.commit(); db.refresh(decision)
    return {"status": "proposed", "reflection_id": decision.id, "trigger": latest.summary,
            "suggested_actions": suggestions, "reason": reason,
            "evidence_event_ids": decision.evidence_event_ids_json}


@router.post("/recalculate")
def recalculate_profile(db: Session = Depends(get_db)) -> dict[str, object]:
    user = _get_user(db)
    count = len(db.scalars(select(ProfileDimension).where(ProfileDimension.user_id == user.id)).all())
    return {"status": "completed", "updated_dimensions": count, "method": "deterministic"}


@router.get("/conversation")
def conversation_history(db: Session = Depends(get_db)) -> dict[str, object]:
    return latest_profile_conversation(db, _get_user(db))


@router.post("/conversation")
async def converse(payload: ProfileDialogueRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    try:
        return await profile_dialogue(db, _get_user(db), payload.message.strip(), payload.session_id)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"画像 Agent 调用失败：{type(error).__name__}") from error
