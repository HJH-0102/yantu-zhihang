from typing import Any, Literal
from pydantic import BaseModel,Field,SecretStr


class ProviderConfig(BaseModel):
    provider:Literal["deepseek","xfyun_spark"]|None=None
    base_url:str=""
    api_key:SecretStr|None=None
    model:str=""


class ProviderTestRequest(ProviderConfig):pass


class ChatRequest(ProviderConfig):
    message:str=Field(min_length=1,max_length=20000);task_type:str="chat";session_id:int|None=None
    display_message:str|None=Field(default=None,max_length=4000)
    attachment_preview:str|None=Field(default=None,max_length=2_500_000)
    context_type:str="global";context_id:str|None=None;use_local_search:bool=True
    response_mode:Literal["text","diagram","code","practice","scaffold"]="text"
    page_context:str|None=Field(default=None,max_length=6000)


class ChatActionRequest(BaseModel):
    action:str;payload:dict[str,Any]=Field(default_factory=dict)


class ServiceTraceRequest(BaseModel):
    service:str=Field(min_length=1,max_length=80)
    operation:str=Field(min_length=1,max_length=80)
    summary:str=Field(min_length=1,max_length=300)
    status:Literal["completed","failed"]="completed"
    duration_ms:int=Field(default=0,ge=0,le=3_600_000)
    metadata:dict[str,Any]=Field(default_factory=dict)
