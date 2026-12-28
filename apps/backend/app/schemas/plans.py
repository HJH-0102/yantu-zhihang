from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class GeneratePlanRequest(BaseModel):
    available_minutes: int = Field(default=2100, ge=30, le=10080)
    preview: bool = True
    reserve_rest_day: bool = True
    strategy: Literal["balanced", "recovery", "sprint"] = "balanced"


class AdjustPlanRequest(BaseModel):
    trigger: str = "target_school_changed"
    preview: bool = True
    accept_ids: list[str] = Field(default_factory=list)


class TaskCreate(BaseModel):
    plan_id: int
    title: str = Field(min_length=1, max_length=220)
    task_type: str = "study"
    course_id: int | None = None
    estimated_minutes: int = Field(default=30, ge=5, le=600)
    due_at: datetime | None = None
    priority: float = Field(default=0.5, ge=0, le=1)
    completion_criteria: str = "完成学习并记录结果"


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=220)
    status: str | None = None
    order_index: int | None = Field(default=None, ge=0)
    due_at: datetime | None = None
    estimated_minutes: int | None = Field(default=None, ge=5, le=600)
    priority: float | None = Field(default=None, ge=0, le=1)
    locked_from_ai: bool | None = None
    notes: str | None = None
