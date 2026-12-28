from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AgentStep, AiRun


class AgentTraceRecorder:
    """Persist display-safe execution summaries without storing prompts or secrets."""

    def __init__(
        self,
        db: Session,
        *,
        task_type: str,
        provider: str,
        model: str,
        input_summary: str,
    ) -> None:
        self.db = db
        self.run = AiRun(
            task_type=task_type[:80],
            provider=provider[:80],
            model=(model or "default")[:120],
            status="running",
            input_summary=input_summary[:500],
            output_summary="",
            started_at=datetime.now(timezone.utc),
        )
        db.add(self.run)
        db.flush()
        db.commit()
        db.refresh(self.run)
        self.order_index = int(db.scalar(
            select(func.count(AgentStep.id)).where(AgentStep.run_id == self.run.id)
        ) or 0)

    def step(
        self,
        agent_name: str,
        output_summary: str,
        *,
        input_summary: str = "",
        tools: list[dict[str, Any]] | None = None,
        citations: list[dict[str, Any]] | None = None,
        status: str = "completed",
        error: str | None = None,
        commit: bool = True,
    ) -> None:
        now = datetime.now(timezone.utc)
        self.db.add(AgentStep(
            run_id=self.run.id,
            agent_name=agent_name[:100],
            order_index=self.order_index,
            status=status[:40],
            input_summary=(input_summary or self.run.input_summary)[:500],
            output_summary=output_summary[:1000],
            tool_calls_json=tools or [],
            citations_json=citations or [],
            error=error[:1000] if error else None,
            retry_count=0,
            started_at=now,
            ended_at=now,
        ))
        self.order_index += 1
        if commit:
            self.db.commit()

    def complete(
        self,
        output_summary: str,
        *,
        token_usage: int = 0,
        provider: str | None = None,
        model: str | None = None,
    ) -> int:
        self.run.status = "completed"
        self.run.output_summary = output_summary[:1000]
        self.run.ended_at = datetime.now(timezone.utc)
        self.run.token_usage = max(0, int(token_usage))
        if provider:
            self.run.provider = provider[:80]
        if model:
            self.run.model = model[:120]
        self.db.commit()
        return self.run.id

    def fail(self, error: Exception | str, output_summary: str = "任务未完成") -> int:
        message = error if isinstance(error, str) else f"{type(error).__name__}: {error}"
        self.run.status = "failed"
        self.run.error = str(message)[:1000]
        self.run.output_summary = output_summary[:1000]
        self.run.ended_at = datetime.now(timezone.utc)
        self.db.commit()
        return self.run.id

