from pydantic import BaseModel, Field


class RecommendationRequest(BaseModel):
    target_regions: list[str] = Field(default_factory=lambda: ["华南"])
    school_keyword: str = ""
    major_code: str = Field(default="085404", pattern=r"^0854(0[1-9]|1[0-2])$")
    major_keyword: str = "计算机技术"
    degree_type: str = "专硕"
    study_mode: str = "全日制"
    requires_408: bool = True
    tuition_limit: int = Field(default=20000, ge=0)
    expected_score: int = Field(default=330, ge=0, le=500)
    risk_preference: str = "均衡"
    exclude_school_ids: list[int] = Field(default_factory=list)
    data_year: int = 2026


class CompareRequest(BaseModel):
    program_ids: list[int] = Field(min_length=1, max_length=4)


class TargetSchoolRequest(BaseModel):
    program_id: int
