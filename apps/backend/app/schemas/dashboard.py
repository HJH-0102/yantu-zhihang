from datetime import date, datetime

from pydantic import BaseModel, Field


class DashboardTask(BaseModel):
    id: int
    title: str
    course: str | None
    course_id: int | None
    knowledge_point_id: int | None
    task_type: str
    estimated_minutes: int
    actual_minutes: int
    priority: float
    status: str
    due_at: datetime | None


class TrendPoint(BaseModel):
    date: str
    minutes: int


class MasterySummary(BaseModel):
    course_id: int
    course: str
    mastery: int


class ExamTarget(BaseModel):
    stage: str
    label: str
    date: date
    days_remaining: int
    custom: bool


class ActiveStudyTimer(BaseModel):
    session_id: int
    task_id: int | None
    task_title: str | None
    started_at: datetime
    elapsed_seconds: int


class ExamTargetUpdate(BaseModel):
    exam_year: int = Field(ge=2024, le=2035)
    stage: str
    date: date


class StudyTimerStart(BaseModel):
    task_id: int | None = None


class DashboardAdvice(BaseModel):
    title: str
    summary: str
    knowledge_point_id: int
    knowledge_point_name: str
    mastery_percent: int
    wrong_count: int
    evidence: list[str]
    task_title: str
    estimated_minutes: int


class LearningEffect(BaseModel):
    study_minutes_7d: int
    practice_attempts_7d: int
    practice_correct_7d: int
    mastery_average: int
    profile_evidence_count: int
    completed_tasks_7d: int


class DashboardResponse(BaseModel):
    nickname: str
    exam_year: int
    target_major: str
    target_school: str
    target_regions: list[str]
    daily_goal_minutes: int
    today_minutes: int
    today_seconds: int
    exam_target: ExamTarget
    exam_defaults: dict[str, date]
    active_timer: ActiveStudyTimer | None
    completion_rate: int
    correct_rate: int
    learning_effect: LearningEffect
    tasks: list[DashboardTask]
    mastery: list[MasterySummary]
    study_trend: list[TrendPoint]
    risks: list[str]
    advice: DashboardAdvice
