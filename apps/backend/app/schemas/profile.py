from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ProfileGoal(BaseModel):
    exam_year: int
    target_major: str
    target_regions: list[str]
    risk_preference: str
    daily_study_hours: float
    expected_score: int


class ProfileResponse(BaseModel):
    id: int
    nickname: str
    demo_mode: bool
    goal: ProfileGoal


class ProfileUpdate(BaseModel):
    nickname: str | None = Field(default=None, max_length=80)
    target_major: str | None = Field(default=None, max_length=120)
    target_regions: list[str] | None = None
    risk_preference: str | None = None
    daily_study_hours: float | None = Field(default=None, ge=0.5, le=16)
    expected_score: int | None = Field(default=None, ge=0, le=500)


class EvidenceResponse(BaseModel):
    id: int
    source_type: str
    source_id: str | None
    description: str
    weight: float
    created_at: datetime


class DimensionResponse(BaseModel):
    key: str
    value: Any
    confidence: float
    updated_at: datetime
    evidence_count: int

