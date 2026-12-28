from typing import Any

from pydantic import BaseModel, Field, SecretStr, field_validator


class QuestionCreate(BaseModel):
    course_id: int
    chapter_id: int | None = None
    type: str
    stem: str
    options: list[str] = Field(default_factory=list)
    answer: Any
    explanation: str
    difficulty: float = Field(default=0.5, ge=0, le=1)
    knowledge_point_ids: list[int] = Field(default_factory=list)
    source_type: str = "manual"
    source_year: int | None = None


class GenerateQuestionsRequest(BaseModel):
    course_id: int
    knowledge_point_id: int
    type: str = "single_choice"
    count: int = Field(default=3, ge=1, le=20)
    difficulty: float = Field(default=0.5, ge=0, le=1)


class SmartQuestionSearchRequest(BaseModel):
    course_id: int | None = None
    knowledge_point_id: int | None = None
    count: int = Field(default=3, ge=1, le=5)
    difficulty: float = Field(default=0.6, ge=0, le=1)
    api_key: SecretStr
    model: str = "deepseek-v4-flash"


class PracticeCreate(BaseModel):
    mode: str = "sequential"
    course_id: int | None = None
    unit_id: int | None = None
    lesson_id: int | None = None
    question_ids: list[int] = Field(default_factory=list)
    count: int = Field(default=10, ge=1, le=100)


class AnswerPayload(BaseModel):
    question_id: int
    answer: Any
    duration_seconds: int = Field(default=0, ge=0)
    hint_level: int = Field(default=0, ge=0, le=4)

    @field_validator("answer")
    @classmethod
    def answer_must_not_be_empty(cls, value: Any) -> Any:
        if value is None or isinstance(value, str) and not value.strip() or isinstance(value, list) and not value:
            raise ValueError("请先选择或填写答案")
        return value


class ReviewPayload(BaseModel):
    passed: bool


class ExamGenerateRequest(BaseModel):
    course_ids: list[int] = Field(default_factory=list)
    question_count: int = Field(default=20, ge=1, le=100)
    duration_minutes: int = Field(default=180, ge=5, le=600)


class ExamAutosave(BaseModel):
    attempt_id: int
    answers: dict[str, Any] = Field(default_factory=dict)


class ExamSubmit(ExamAutosave):
    pass
