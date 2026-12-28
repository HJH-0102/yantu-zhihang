from typing import Any, Literal
from pydantic import BaseModel,Field


class RouterInput(BaseModel):query:str;context_type:str="global"
class RouterOutput(BaseModel):task_type:str;agent_name:str;reason_summary:str
class ProfileInput(BaseModel):user_id:int;evidence_ids:list[int]=Field(default_factory=list)
class ProfileOutput(BaseModel):suggestions:list[dict[str,Any]];preserve_user_input:bool=True
class SchoolDataInput(BaseModel):document_id:int
class SchoolDataOutput(BaseModel):fields:list[dict[str,Any]];missing:list[str];conflicts:list[str]
class SchoolRecommendationInput(BaseModel):program_ids:list[int];score_payloads:list[dict[str,Any]]
class SchoolRecommendationOutput(BaseModel):explanations:list[str];data_gaps:list[str]
class PlanningInput(BaseModel):available_minutes:int;current_mastery:dict[str,float]
class PlanningOutput(BaseModel):stages:list[dict[str,Any]];buffer_minutes:int;diff:list[dict[str,Any]]
class DocumentInput(BaseModel):document_id:int;text_excerpt:str
class DocumentOutput(BaseModel):classification:str;summary:str;entities:list[dict[str,Any]]
class KnowledgeGraphInput(BaseModel):course_id:int;document_ids:list[int]=Field(default_factory=list)
class KnowledgeGraphOutput(BaseModel):nodes:list[dict[str,Any]];edges:list[dict[str,Any]];cycles:list[list[str]]
class TutorInput(BaseModel):query:str;citations:list[dict[str,Any]]=Field(default_factory=list);hint_level:int=1
class TutorOutput(BaseModel):content:str;citations:list[dict[str,Any]];confidence:float
class QuestionInput(BaseModel):knowledge_point_id:int;count:int=1;question_type:str="single_choice"
class QuestionOutput(BaseModel):questions:list[dict[str,Any]];verification_status:str="pending_review"
class EvaluatorInput(BaseModel):question_id:int;answer:Any
class EvaluatorOutput(BaseModel):error_type:str;recommendations:list[str];mastery_write_allowed:bool=False
class CodeMentorInput(BaseModel):language:str;source:str;hint_level:int=1
class CodeMentorOutput(BaseModel):hints:list[str];complexity:str;reference_code:str|None=None
class VerificationInput(BaseModel):content:str;citations:list[dict[str,Any]]=Field(default_factory=list)
class VerificationOutput(BaseModel):status:Literal["passed","warning","failed"];warnings:list[str]
class InterviewInput(BaseModel):mode:str;answer:str|None=None
class InterviewOutput(BaseModel):question:str;follow_up:str|None=None;scores:dict[str,float]=Field(default_factory=dict)

