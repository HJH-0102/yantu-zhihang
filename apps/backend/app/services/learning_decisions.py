from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LearningDecision


def record_learning_decision(
    db: Session,
    *,
    user_id: int,
    decision_type: str,
    trigger_type: str,
    trigger_summary: str,
    reason: str,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    plan_id: int | None = None,
    evidence_event_ids: list[int] | None = None,
    status: str = "applied",
    confirmed_at: datetime | None = None,
) -> LearningDecision:
    decision = LearningDecision(
        user_id=user_id,
        plan_id=plan_id,
        decision_type=decision_type[:50],
        trigger_type=trigger_type[:50],
        trigger_summary=trigger_summary[:300],
        before_json=before or {},
        after_json=after or {},
        evidence_event_ids_json=[int(item) for item in (evidence_event_ids or [])[:30]],
        reason=reason[:500],
        status=status[:30],
        confirmed_at=confirmed_at or (datetime.now(timezone.utc) if status == "applied" else None),
    )
    db.add(decision)
    return decision


def recent_learning_decisions(db: Session, *, user_id: int, plan_id: int | None = None, limit: int = 20) -> list[LearningDecision]:
    safe_limit = max(1, min(50, int(limit)))
    query = select(LearningDecision).where(LearningDecision.user_id == user_id)
    if plan_id is not None:
        query = query.where(LearningDecision.plan_id == plan_id)
    return list(db.scalars(query.order_by(LearningDecision.created_at.desc(), LearningDecision.id.desc()).limit(safe_limit)).all())
