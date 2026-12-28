from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    version: str
    database: str
    runtime: str
    timestamp: datetime


class SystemStatus(BaseModel):
    backend: str
    database: str
    ai_provider: str
    index: str
    data_dir: str
    demo_user: str


class SettingsPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)


class UserPreferencesPayload(BaseModel):
    daily_study_hours: float = Field(ge=.5, le=16)
    expected_score: int = Field(ge=0, le=500)
    target_major: str = Field(min_length=1, max_length=120)
    target_regions: list[str] = Field(min_length=1, max_length=12)
    risk_preference: str = Field(pattern="^(保守|均衡|进取)$")
