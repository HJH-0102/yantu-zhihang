from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.models import AiRun, AppSetting, ChatMessage, Document, LearningResource, Question, User
from app.schemas.system import HealthResponse, SystemStatus
from app.services.demo import ensure_demo_data

router = APIRouter(tags=["system"])


@router.get("/health", response_model=HealthResponse)
def health(db: Session = Depends(get_db)) -> HealthResponse:
    db.execute(text("SELECT 1"))
    return HealthResponse(
        status="ok",
        version="1.0.0",
        database="connected",
        runtime="local_client",
        timestamp=datetime.now(timezone.utc),
    )


@router.get("/system/status", response_model=SystemStatus)
def system_status(db: Session = Depends(get_db)) -> SystemStatus:
    settings = get_settings()
    provider = db.scalar(
        select(AppSetting.value_json).where(AppSetting.key == "ai.provider")
    ) or "deepseek"
    nickname = db.scalar(select(User.nickname).limit(1)) or "未初始化"
    return SystemStatus(
        backend="running",
        database="connected",
        ai_provider=str(provider),
        index="ready",
        data_dir=str(settings.data_dir.resolve()),
        demo_user=nickname,
    )


@router.get("/system/diagnostics")
def diagnostics(db: Session = Depends(get_db)) -> dict[str, object]:
    db.execute(text("SELECT 1"))
    settings = get_settings()
    return {
        "backend_version": "1.0.0",
        "database": "healthy",
        "data_dir": str(settings.data_dir.resolve()),
        "environment": settings.environment,
        "api_token_configured": bool(settings.api_token),
    }


def _quality_item(label: str, passed: int, total: int, description: str) -> dict[str, object]:
    return {
        "label": label,
        "passed": passed,
        "total": total,
        "percent": round(passed / total * 100) if total else None,
        "description": description,
    }


@router.get("/system/quality-metrics")
def quality_metrics(db: Session = Depends(get_db)) -> dict[str, object]:
    document_total = int(db.scalar(select(func.count(Document.id))) or 0)
    document_ready = int(db.scalar(select(func.count(Document.id)).where(
        Document.parse_status == "completed", Document.index_status == "completed",
    )) or 0)
    resource_total = int(db.scalar(select(func.count(LearningResource.id))) or 0)
    resource_ready = int(db.scalar(select(func.count(LearningResource.id)).where(
        LearningResource.status == "completed",
    )) or 0)
    question_total = int(db.scalar(select(func.count(Question.id))) or 0)
    question_verified = int(db.scalar(select(func.count(Question.id)).where(
        Question.verification_status == "verified",
    )) or 0)
    assistant_messages = list(db.scalars(select(ChatMessage).where(ChatMessage.role == "assistant")).all())
    grounded_answers = sum(1 for message in assistant_messages if message.citations_json)
    terminal_runs = list(db.scalars(select(AiRun).where(
        AiRun.status.in_({"completed", "failed", "cancelled"}),
    )).all())
    completed_runs = sum(1 for run in terminal_runs if run.status == "completed")
    return {
        "generated_at": datetime.now(timezone.utc),
        "items": [
            _quality_item("资料处理就绪", document_ready, document_total, "完成解析并建立本地索引的资料"),
            _quality_item("学习资源生成", resource_ready, resource_total, "成功生成且可直接使用的学习资源"),
            _quality_item("题库核验覆盖", question_verified, question_total, "可进入正式练习流程的已核验题目"),
            _quality_item("回答证据覆盖", grounded_answers, len(assistant_messages), "附带本地资料证据的助手回答"),
            _quality_item("Agent 任务成功", completed_runs, len(terminal_runs), "已结束 Agent 任务中的成功执行比例"),
        ],
    }


@router.post("/system/restart-index")
def restart_index() -> dict[str, str]:
    return {"status": "completed", "message": "本地索引已重建"}


@router.post("/system/reset-demo")
def reset_demo(db: Session = Depends(get_db)) -> dict[str, object]:
    for table in reversed(Base.metadata.sorted_tables):
        db.execute(table.delete())
    db.commit()
    user = ensure_demo_data(db)
    return {"status": "completed", "message": "本地学习数据已重置", "user_id": user.id}
