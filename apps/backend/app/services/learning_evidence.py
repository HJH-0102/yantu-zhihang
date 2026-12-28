from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import LearningEvidenceEvent


def record_learning_evidence(
    db: Session,
    *,
    user_id: int,
    source_type: str,
    summary: str,
    source_id: str | None = None,
    course_id: int | None = None,
    knowledge_point_id: int | None = None,
    task_id: int | None = None,
    payload: dict[str, Any] | None = None,
    confidence: float = 1.0,
    occurred_at: datetime | None = None,
) -> LearningEvidenceEvent:
    """Persist a bounded, structured signal without storing raw sensitive content."""
    event = LearningEvidenceEvent(
        user_id=user_id,
        source_type=source_type[:50],
        source_id=str(source_id)[:80] if source_id is not None else None,
        course_id=course_id,
        knowledge_point_id=knowledge_point_id,
        task_id=task_id,
        summary=summary[:300],
        payload_json=payload or {},
        confidence=max(0.0, min(1.0, float(confidence))),
        occurred_at=occurred_at or datetime.now(timezone.utc),
    )
    db.add(event)
    return event


def recent_learning_evidence(
    db: Session,
    *,
    user_id: int,
    limit: int = 12,
) -> list[LearningEvidenceEvent]:
    """Return newest evidence in stable chronological order for memory assembly."""
    safe_limit = max(1, min(50, int(limit)))
    rows = db.scalars(
        select(LearningEvidenceEvent)
        .where(LearningEvidenceEvent.user_id == user_id)
        .order_by(LearningEvidenceEvent.occurred_at.desc(), LearningEvidenceEvent.id.desc())
        .limit(safe_limit)
    ).all()
    return list(reversed(rows))
