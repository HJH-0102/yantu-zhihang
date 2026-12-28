from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import AppSetting, SchoolProgram, User, UserGoal
from app.schemas.system import SettingsPayload, UserPreferencesPayload

router = APIRouter(prefix="/settings", tags=["settings"])


@router.get("")
def get_all_settings(db: Session = Depends(get_db)) -> dict[str, Any]:
    rows = db.scalars(select(AppSetting).order_by(AppSetting.key)).all()
    return {row.key: row.value_json for row in rows if not row.encrypted}


@router.put("")
def update_settings(payload: SettingsPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    for key, value in payload.values.items():
        if "api_key" in key.lower() or "secret" in key.lower():
            continue
        row = db.scalar(select(AppSetting).where(AppSetting.key == key))
        if row:
            row.value_json = value
        else:
            db.add(AppSetting(key=key, value_json=value))
    db.commit()
    return get_all_settings(db)


def _preferences(db: Session) -> dict[str, Any]:
    user = db.scalar(select(User).limit(1))
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id)) if user else None
    if not goal:
        return {}
    return {
        "daily_study_hours": goal.daily_study_hours,
        "expected_score": goal.expected_score,
        "target_major": goal.target_major,
        "target_regions": goal.target_regions_json,
        "risk_preference": goal.risk_preference,
        "exam_year": goal.exam_year,
        "target_school_program_id": goal.target_school_program_id,
    }


@router.get("/preferences")
def get_user_preferences(db: Session = Depends(get_db)) -> dict[str, Any]:
    return _preferences(db)


@router.put("/preferences")
def update_user_preferences(payload: UserPreferencesPayload, db: Session = Depends(get_db)) -> dict[str, Any]:
    user = db.scalar(select(User).limit(1))
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id)) if user else None
    if not goal:
        from fastapi import HTTPException
        raise HTTPException(status_code=404, detail="用户目标不存在")
    target_major = payload.target_major.strip()
    target_program = db.get(SchoolProgram, goal.target_school_program_id) if goal.target_school_program_id else None
    if target_program and target_program.program_name != target_major:
        goal.target_school_program_id = None
    goal.daily_study_hours = payload.daily_study_hours
    goal.expected_score = payload.expected_score
    goal.target_major = target_major
    goal.target_regions_json = [item.strip() for item in payload.target_regions if item.strip()]
    goal.risk_preference = payload.risk_preference
    db.commit()
    return _preferences(db)
