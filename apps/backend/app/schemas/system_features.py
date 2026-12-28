from typing import Any
from pydantic import BaseModel,Field


class InterviewStart(BaseModel):
    program_id:int|None=None;mode:str="专业知识";duration_minutes:int=Field(default=15,ge=5,le=120)
class InterviewAnswer(BaseModel):answer:str=Field(min_length=1,max_length=10000)
class InterviewFinish(BaseModel):speech_metrics:list[dict[str,Any]]=Field(default_factory=list)
class DemoInterviewReportInput(BaseModel):answer:str=Field(min_length=1,max_length=10000)
class ChangeCompare(BaseModel):
    entity_type:str="school_program";entity_id:int;field_name:str;old_value:Any;new_value:Any
    source_id:int;impact_level:str="medium"
class RestoreRequest(BaseModel):backup_path:str
