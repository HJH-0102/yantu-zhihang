import json
import time
from collections.abc import AsyncIterator
from typing import Any

import httpx

from app.ai.base import AIProvider, AIResponse


class OpenAICompatibleProvider(AIProvider):
    name = "openai_compatible"

    def __init__(self, *, base_url: str, api_key: str, model: str, provider_name: str | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        if provider_name:
            self.name = provider_name

    @property
    def endpoint(self) -> str:
        return f"{self.base_url}/chat/completions"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}

    async def chat(self, messages: list[dict[str, str]], **kwargs: Any) -> AIResponse:
        payload = {"model": self.model, "messages": messages, "temperature": kwargs.get("temperature", .3),
                   "max_tokens": kwargs.get("max_tokens", 1200), "stream": False}
        # DeepSeek's OpenAI-compatible endpoint can guarantee a JSON object when
        # structured resources are requested. Keep this opt-in for normal chat.
        if kwargs.get("response_format"):
            payload["response_format"] = kwargs["response_format"]
        async with httpx.AsyncClient(timeout=kwargs.get("timeout", 30)) as client:
            response = await client.post(self.endpoint, headers=self._headers(), json=payload)
            response.raise_for_status(); data = response.json()
        content = data["choices"][0]["message"]["content"]
        return AIResponse(content=content, provider=self.name, model=self.model, confidence=.75,
                          metadata={"usage": data.get("usage", {})})

    async def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> AsyncIterator[str]:
        payload = {"model": self.model, "messages": messages, "temperature": kwargs.get("temperature", .3),
                   "max_tokens": kwargs.get("max_tokens", 4096), "stream": True}
        # Let the desktop client keep waiting for a valid slow provider stream rather than cutting off
        # a valid slow stream. User cancellation/disconnect still closes the task.
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream("POST", self.endpoint, headers=self._headers(), json=payload) as response:
                response.raise_for_status()
                async for line in response.aiter_lines():
                    if not line.startswith("data: "): continue
                    value=line[6:]
                    if value=="[DONE]": break
                    data=json.loads(value);choice=data.get("choices",[{}])[0]
                    token=choice.get("delta",{}).get("content") or choice.get("message",{}).get("content")
                    if token: yield token

    async def test_connection(self) -> dict[str, Any]:
        started=time.perf_counter()
        response=await self.chat([{"role":"user","content":"只回复 OK"}],max_tokens=8)
        return {"status":"success","provider":self.name,"model":self.model,
                "latency_ms":round((time.perf_counter()-started)*1000),"message":response.content[:80]}


class DeepSeekProvider(OpenAICompatibleProvider):
    def __init__(self, *, api_key: str, model: str = "deepseek-v4-flash", base_url: str = "https://api.deepseek.com"):
        super().__init__(base_url=base_url, api_key=api_key, model=model, provider_name="deepseek")
