from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class Citation:
    document_name: str
    page_number: int | None
    heading_path: list[str]
    excerpt: str
    source_id: int
    source_type: str = "local_knowledge_base"


@dataclass
class AIResponse:
    content: str
    provider: str
    model: str
    citations: list[Citation] = field(default_factory=list)
    confidence: float = 0.7
    generated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    metadata: dict[str, Any] = field(default_factory=dict)


class AIProvider(ABC):
    name: str
    model: str

    @abstractmethod
    async def chat(self, messages: list[dict[str, str]], **kwargs: Any) -> AIResponse:
        ...

    @abstractmethod
    async def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> AsyncIterator[str]:
        ...

    @abstractmethod
    async def test_connection(self) -> dict[str, Any]:
        ...

