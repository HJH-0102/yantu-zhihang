from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.base import AIProvider, AIResponse


class OllamaProvider(AIProvider):
    name="ollama"
    def __init__(self,base_url:str="http://127.0.0.1:11434",model:str="qwen2.5:7b"):
        self.base_url=base_url.rstrip("/");self.model=model
    async def chat(self,messages:list[dict[str,str]],**kwargs:Any)->AIResponse:
        async with httpx.AsyncClient(timeout=60) as client:
            response=await client.post(f"{self.base_url}/api/chat",json={"model":self.model,"messages":messages,"stream":False});response.raise_for_status();data=response.json()
        return AIResponse(content=data["message"]["content"],provider=self.name,model=self.model,confidence=.75)
    async def stream(self,messages:list[dict[str,str]],**kwargs:Any)->AsyncIterator[str]:
        response=await self.chat(messages,**kwargs)
        yield response.content
    async def test_connection(self)->dict[str,Any]:
        async with httpx.AsyncClient(timeout=5) as client:response=await client.get(f"{self.base_url}/api/tags");response.raise_for_status()
        return {"status":"success","provider":self.name,"model":self.model,"message":"Ollama 可用"}

