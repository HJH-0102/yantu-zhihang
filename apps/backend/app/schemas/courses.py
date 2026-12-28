from pydantic import BaseModel, Field


class CourseCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    category: str = "自定义专业课"
    exam_subject_code: str | None = None
    color: str = "#5b8cff"
    icon: str = "book"


class CourseUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    category: str | None = None
    color: str | None = None
    icon: str | None = None
    archived: bool | None = None


class NotePayload(BaseModel):
    title: str = "学习笔记"
    content_markdown: str = ""


class FormulaPayload(BaseModel):
    course_id: int
    chapter_id: int | None = None
    knowledge_point_id: int | None = None
    title: str
    latex: str
    explanation: str = ""
    conditions: str = ""
    common_mistakes: str = ""

