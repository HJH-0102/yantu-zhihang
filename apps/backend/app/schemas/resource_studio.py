from pydantic import BaseModel, Field, field_validator


RESOURCE_TYPES = (
    "explanation", "pitfall_analysis", "practice", "reading", "code_lab", "mind_map",
    "audio_review", "review_deck",
)

# New bundles focus on six materially different learning experiences.  The
# complete list above stays valid so historical demo bundles remain readable.
CORE_RESOURCE_TYPES = (
    "review_deck", "mind_map", "audio_review", "pitfall_analysis", "practice", "code_lab",
)


class ProfileDialogueRequest(BaseModel):
    message: str = Field(min_length=2, max_length=1200)
    session_id: int | None = None


class ResourceBundleCreate(BaseModel):
    course_id: int
    knowledge_point_id: int | None = None
    goal: str = Field(min_length=4, max_length=500)
    resource_types: list[str] = Field(default_factory=lambda: list(CORE_RESOURCE_TYPES))
    question_routing_mode: str = "auto"
    question_target_lesson_id: int | None = None
    question_import_mode: str = "review"

    @field_validator("question_routing_mode")
    @classmethod
    def validate_routing_mode(cls, value: str) -> str:
        if value not in {"auto", "manual"}:
            raise ValueError("题目归属方式只能是自动分类或手动指定")
        return value

    @field_validator("question_import_mode")
    @classmethod
    def validate_import_mode(cls, value: str) -> str:
        if value not in {"review", "auto"}:
            raise ValueError("题目入库方式只能是生成后确认或自动入库")
        return value

    @field_validator("resource_types")
    @classmethod
    def validate_resource_types(cls, value: list[str]) -> list[str]:
        unique = list(dict.fromkeys(value))
        if not unique:
            raise ValueError("至少选择 1 类个性化资源")
        if any(item not in RESOURCE_TYPES for item in unique):
            raise ValueError("包含不支持的资源类型")
        return unique


class ResourceQuestionImportRequest(BaseModel):
    lesson_id: int | None = None
    question_indexes: list[int] | None = None


class ResourceFeedbackRequest(BaseModel):
    helpful: bool
    difficulty_match: int = Field(ge=1, le=5)
    note: str = Field(default="", max_length=500)


class ResourceCompletionRequest(BaseModel):
    completion_percent: int = Field(ge=10, le=100)
    self_rating: int = Field(ge=1, le=5)
    quiz_score: int | None = Field(default=None, ge=0, le=100)
