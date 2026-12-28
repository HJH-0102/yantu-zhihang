import os
from datetime import datetime, timezone
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.agents.core import RouterAgent, VerificationAgent
from app.agents.schemas import EvaluatorOutput, RouterInput, VerificationInput
from app.ai.embedding import MockEmbeddingProvider
from app.ai.mock import MockAIProvider
from app.ai.openai_compatible import DeepSeekProvider
from app.main import app
from app.api.ai import _config, _messages
from app.db.session import SessionLocal
from app.models import (
    AgentStep,
    AiRun,
    Attempt,
    ChatMessage,
    ChatSession,
    LearningEvidenceEvent,
    KnowledgePoint,
    PlanTask,
    PracticeSession,
    Question,
    QuestionKnowledgePoint,
    User,
)
from app.services.ai_orchestrator import _learning_loop_context, finalize_run
from app.schemas.ai import ChatRequest

HEADERS = {"x-session-token": "test-token"}


@pytest.mark.asyncio
async def test_mock_provider_is_deterministic_and_streams() -> None:
    provider = MockAIProvider()
    messages = [{"role": "user", "content": "请解释快速排序"}]
    first = await provider.chat(messages)
    second = await provider.chat(messages)
    assert first.content == second.content
    chunks = [chunk async for chunk in provider.stream(messages)]
    assert "".join(chunks) == first.content
    assert len(chunks) > 1


@pytest.mark.asyncio
async def test_agent_schemas_and_verification_do_not_write_mastery() -> None:
    routed = await RouterAgent().run({}, RouterInput(query="帮我分析择校", context_type="school"))
    assert routed.agent_name == "SchoolRecommendationAgent"
    verified = await VerificationAgent().run({}, VerificationInput(content="这是通用解释", citations=[]))
    assert verified.status == "warning"
    assert EvaluatorOutput(error_type="概念错误", recommendations=[]).mastery_write_allowed is False


@pytest.mark.asyncio
async def test_mock_embeddings_are_repeatable() -> None:
    provider = MockEmbeddingProvider()
    first = await provider.embed(["数据结构"])
    second = await provider.embed(["数据结构"])
    assert first == second
    assert len(first[0]) == 16


def test_deepseek_has_dedicated_compatible_endpoint() -> None:
    provider = DeepSeekProvider(api_key="not-a-real-key", model="deepseek-v4-flash")
    assert provider.name == "deepseek"
    assert provider.endpoint == "https://api.deepseek.com/chat/completions"
    assert provider.model == "deepseek-v4-flash"


def test_legacy_deepseek_model_alias_is_migrated_before_request() -> None:
    provider, base_url, _api_key, model = _config(ChatRequest(message="测试", model="deepseek-chat"))
    assert provider == "deepseek"
    assert base_url == "https://api.deepseek.com"
    assert model == "deepseek-v4-flash"


def test_screen_capture_prompt_requires_grounded_layered_tutoring() -> None:
    payload = ChatRequest(
        message="请解答\n\n[屏幕截图理解]\n这是一道数据结构题",
        response_mode="text",
    )
    system = _messages(payload, [
        {"document_name": "本地资料", "excerpt": "快速排序边界条件"},
    ])[0]["content"]
    assert "知识点定位" in system
    assert "分层讲解" in system
    assert "易错边界" in system
    assert "迁移练习" in system
    assert "不得臆造" in system


def test_long_term_learning_context_is_reused_in_a_new_session() -> None:
    with TestClient(app):
        with SessionLocal() as db:
            user = db.query(User).order_by(User.id).first()
            assert user is not None
            event = LearningEvidenceEvent(
                user_id=user.id,
                source_type="integration_probe",
                summary="跨会话测试：已完成进程同步边界复盘",
                payload_json={"probe": True},
                confidence=.9,
            )
            db.add(event)
            db.commit()
            payload = ChatRequest(message="继续安排下一步", context_type="assistant")
            messages = _messages(payload, [], db)
            assert "<long_term_learning_context>" in messages[-1]["content"]
            assert "跨会话测试：已完成进程同步边界复盘" in messages[-1]["content"]
            db.delete(event)
            db.commit()


def test_practice_evidence_context_includes_question_and_answers() -> None:
    with TestClient(app):
        with SessionLocal() as db:
            user = db.query(User).order_by(User.id).first()
            question = db.query(Question).join(QuestionKnowledgePoint).first()
            assert user is not None and question is not None
            link = db.scalar(select(QuestionKnowledgePoint).where(QuestionKnowledgePoint.question_id == question.id))
            assert link is not None
            session = PracticeSession(
                user_id=user.id,
                mode="context-test",
                started_at=datetime.now(timezone.utc),
                status="completed",
                settings_json={"question_ids": [question.id]},
            )
            db.add(session)
            db.flush()
            attempt = Attempt(
                session_id=session.id,
                question_id=question.id,
                answer_json="A",
                correct=False,
                score=0,
                duration_seconds=12,
                hint_level=0,
                submitted_at=datetime.now(timezone.utc),
            )
            db.add(attempt)
            db.flush()
            event = LearningEvidenceEvent(
                user_id=user.id,
                source_type="practice_attempt",
                source_id=str(attempt.id),
                knowledge_point_id=link.knowledge_point_id,
                summary="练习作答错误，掌握度 62%→47%",
                payload_json={"question_id": question.id, "correct": False, "hint_level": 0},
                confidence=1,
            )
            db.add(event)
            db.commit()

            messages = _messages(ChatRequest(message="根据最近学习记录继续安排", context_type="assistant"), [], db)
            context = messages[-1]["content"]
            assert question.stem[:100] in context
            assert "学习者答案：A" in context
            assert "正确答案：" in context
            assert "知识点：" in context
            assert "提示等级：0" in context

            db.delete(event)
            db.delete(attempt)
            db.delete(session)
            db.commit()


def test_learning_advice_uses_recent_evidence_for_action_card() -> None:
    with TestClient(app):
        with SessionLocal() as db:
            user = db.query(User).order_by(User.id).first()
            point = db.scalar(select(KnowledgePoint).join(QuestionKnowledgePoint).order_by(KnowledgePoint.id))
            assert user is not None and point is not None
            event = LearningEvidenceEvent(
                user_id=user.id,
                source_type="practice_attempt",
                source_id="card-context-test",
                knowledge_point_id=point.id,
                summary="练习作答错误，掌握度下降",
                payload_json={"correct": False},
                confidence=1,
            )
            db.add(event)
            db.commit()

            loop = _learning_loop_context(
                db,
                message="请根据我刚才形成的学习记录提出下一步学习任务",
                task_type="plan",
                context_type="assistant",
                context_id="assistant-page",
                citations=[],
            )
            assert loop is not None
            assert loop["knowledge_point_id"] == point.id
            assert loop["evidence_count"] >= 1
            assert loop["actions"] == ["start_practice", "add_learning_task"]

            unrelated = _learning_loop_context(
                db,
                message="你好",
                task_type="chat",
                context_type="assistant",
                context_id="assistant-page",
                citations=[],
            )
            assert unrelated is None
            db.delete(event)
            db.commit()


def test_scaffold_prompt_requires_hint_first_guidance() -> None:
    payload = ChatRequest(message="我不会做这道题", response_mode="scaffold")
    system = _messages(payload, [])[0]["content"]
    assert "脚手架式辅导" in system
    assert "禁止在第一轮直接给出最终答案" in system


def test_product_ai_contract_requires_deepseek_and_never_exposes_fallback() -> None:
    with TestClient(app) as client:
        degraded = client.post("/api/v1/ai/providers/test", headers=HEADERS, json={"provider": "deepseek", "model": "deepseek-v4-flash"})
        assert degraded.status_code == 422
        assert "Agent" in degraded.json()["detail"]
        providers = client.get("/api/v1/ai/providers", headers=HEADERS).json()
        assert [item["id"] for item in providers] == ["deepseek", "xfyun_spark"]
        assert providers[1]["name"] == "讯飞星火 Agent"
        spark_degraded = client.post("/api/v1/ai/providers/test", headers=HEADERS, json={
            "provider": "xfyun_spark", "model": "x2", "base_url": "wss://spark-api.xf-yun.com/v4.0/chat",
        })
        assert spark_degraded.status_code == 422
        assert "AppID" in spark_degraded.json()["detail"] or "凭据" in spark_degraded.json()["detail"]
        rejected = client.post("/api/v1/ai/chat", headers=HEADERS, json={"provider": "mock", "message": "解释快速排序"})
        assert rejected.status_code == 422


def test_assistant_conversation_exposes_seeded_persistent_history() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/ai/conversation", headers=HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["session_id"] is not None
        assert body["title"] == "408 学情诊断与今日任务"
        assert len(body["messages"]) >= 5
        assert [item["role"] for item in body["messages"][:3]] == ["assistant", "user", "assistant"]
        assert "本地资料" in body["messages"][0]["content"]
        assert body["messages"][2]["model"] == "deepseek-v4-flash"
        assert body["messages"][2]["verification"]["status"] == "passed"
        assert body["messages"][2]["citations"]

    with SessionLocal() as db:
        session = db.get(ChatSession, body["session_id"])
        assert session is not None and session.context_type == "assistant"
        assert db.query(ChatMessage).filter(ChatMessage.session_id == session.id).count() >= 5


def test_clear_agent_trace_keeps_active_runs() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        completed = AiRun(task_type="chat", provider="deepseek", model="deepseek-v4-flash", status="completed", input_summary="已完成任务", output_summary="完成", started_at=now, ended_at=now, token_usage=10)
        active = AiRun(task_type="chat", provider="deepseek", model="deepseek-v4-flash", status="running", input_summary="执行中任务", output_summary="", started_at=now, ended_at=None, token_usage=0)
        db.add_all([completed, active]);db.flush()
        db.add(AgentStep(run_id=completed.id, agent_name="TutorAgent", order_index=1, status="completed", input_summary="输入", output_summary="输出", tool_calls_json=[], citations_json=[], started_at=now, ended_at=now))
        db.commit();completed_id=completed.id;active_id=active.id

    with TestClient(app) as client:
        cleared = client.delete("/api/v1/ai/runs", headers=HEADERS)
        assert cleared.status_code == 200
        assert cleared.json()["deleted"] >= 1
        remaining_ids = {item["id"] for item in client.get("/api/v1/ai/runs", headers=HEADERS).json()}
        assert completed_id not in remaining_ids
        assert active_id in remaining_ids

    with SessionLocal() as db:
        db.execute(delete(AgentStep).where(AgentStep.run_id == active_id))
        db.execute(delete(AiRun).where(AiRun.id == active_id))
        db.commit()


def test_delete_single_agent_trace_and_protect_active_run() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        completed = AiRun(task_type="chat", provider="deepseek", model="deepseek-v4-flash", status="completed", input_summary="待删除记录", output_summary="完成", started_at=now, ended_at=now, token_usage=10)
        active = AiRun(task_type="chat", provider="deepseek", model="deepseek-v4-flash", status="running", input_summary="保留记录", output_summary="", started_at=now, ended_at=None, token_usage=0)
        db.add_all([completed, active]);db.flush()
        db.add(AgentStep(run_id=completed.id, agent_name="TutorAgent", order_index=1, status="completed", input_summary="输入", output_summary="输出", tool_calls_json=[], citations_json=[], started_at=now, ended_at=now))
        db.commit();completed_id=completed.id;active_id=active.id

    with TestClient(app) as client:
        removed = client.delete(f"/api/v1/ai/runs/{completed_id}", headers=HEADERS)
        assert removed.status_code == 200
        assert removed.json() == {"status": "deleted", "id": completed_id}
        assert client.get(f"/api/v1/ai/runs/{completed_id}", headers=HEADERS).status_code == 404

        protected = client.delete(f"/api/v1/ai/runs/{active_id}", headers=HEADERS)
        assert protected.status_code == 409
        assert client.get(f"/api/v1/ai/runs/{active_id}", headers=HEADERS).status_code == 200

    with SessionLocal() as db:
        db.execute(delete(AgentStep).where(AgentStep.run_id == active_id))
        db.execute(delete(AiRun).where(AiRun.id == active_id))
        db.commit()


def test_external_service_trace_is_persisted_and_redacts_sensitive_fields() -> None:
    with TestClient(app) as client:
        response = client.post("/api/v1/ai/service-events", headers=HEADERS, json={
            "service": "online_speech",
            "operation": "speech_synthesis",
            "summary": "面试官语音合成与播放完成",
            "duration_ms": 420,
            "metadata": {"culture": "zh-CN", "voice": "steady", "api_key": "must-not-be-stored"},
        })
        assert response.status_code == 200
        run_id = response.json()["run_id"]
        detail = client.get(f"/api/v1/ai/runs/{run_id}", headers=HEADERS).json()
        assert detail["run"]["task_type"] == "speech_synthesis"
        assert detail["run"]["provider"] == "online_speech"
        assert detail["steps"][0]["tool_calls"][0]["culture"] == "zh-CN"
        assert "api_key" not in detail["steps"][0]["tool_calls"][0]


@pytest.mark.asyncio
async def test_screen_capture_answer_persists_learning_loop_and_agent_trace() -> None:
    with SessionLocal() as db:
        point = db.scalar(
            select(KnowledgePoint)
            .join(QuestionKnowledgePoint, QuestionKnowledgePoint.knowledge_point_id == KnowledgePoint.id)
            .join(Question, Question.id == QuestionKnowledgePoint.question_id)
            .where(Question.verification_status == "verified")
            .order_by(KnowledgePoint.id)
        )
        assert point is not None
        run = AiRun(
            task_type="question",
            provider="mock",
            model="mock-agent",
            status="running",
            input_summary=f"请讲解这道题\n\n[屏幕截图理解]\n题目涉及{point.name}",
            output_summary="",
            started_at=datetime.now(timezone.utc),
            token_usage=0,
        )
        db.add(run)
        db.commit()
        db.refresh(run)
        result = await finalize_run(
            db,
            run,
            content="先定位考点，再分步推导，最后完成一道同类练习。",
            citations=[{"source_id": 1, "document_name": "本地复习资料", "page_number": 1}],
            provider="mock",
            model="mock-agent",
            session_id=None,
            context_type="assistant",
            context_id="assistant-page",
            display_message="请讲解这道题",
            attachment_preview="data:image/jpeg;base64,dGVzdA==",
        )
        loop = result["learning_loop"]
        assert loop is not None
        assert loop["source"] == "screen_capture"
        assert loop["knowledge_point_id"] == point.id
        assert loop["practice_available"] is True
        assert loop["actions"] == ["start_practice", "add_learning_task"]
        names = list(db.scalars(select(AgentStep.agent_name).where(AgentStep.run_id == run.id).order_by(AgentStep.order_index)).all())
        assert names == ["VisionContextAgent", "LearningDiagnosisAgent", "TutorAgent", "PracticeDesignAgent", "LearningWritebackAgent", "VerificationAgent"]
        evidence = list(db.scalars(select(LearningEvidenceEvent).where(
            LearningEvidenceEvent.source_type == "assistant_intervention",
            LearningEvidenceEvent.source_id == str(run.id),
        )).all())
        assert evidence and evidence[0].payload_json["response_mode"] == "text"
        assistant_message = db.scalar(
            select(ChatMessage).where(ChatMessage.session_id == result["session_id"], ChatMessage.role == "assistant")
        )
        assert assistant_message is not None
        assert assistant_message.metadata_json["learning_loop"]["knowledge_point_id"] == point.id
        user_message = db.scalar(
            select(ChatMessage).where(ChatMessage.session_id == result["session_id"], ChatMessage.role == "user")
        )
        assert user_message is not None
        assert user_message.content == "请讲解这道题"
        assert user_message.metadata_json["image_preview"] == "data:image/jpeg;base64,dGVzdA=="

        db.execute(delete(ChatMessage).where(ChatMessage.session_id == result["session_id"]))
        db.execute(delete(ChatSession).where(ChatSession.id == result["session_id"]))
        db.execute(delete(AgentStep).where(AgentStep.run_id == run.id))
        db.execute(delete(AiRun).where(AiRun.id == run.id))
        db.commit()


def test_learning_loop_actions_create_practice_and_deduplicate_plan_task() -> None:
    with SessionLocal() as db:
        point_id = db.scalar(
            select(KnowledgePoint.id)
            .join(QuestionKnowledgePoint, QuestionKnowledgePoint.knowledge_point_id == KnowledgePoint.id)
            .join(Question, Question.id == QuestionKnowledgePoint.question_id)
            .where(Question.verification_status == "verified")
            .order_by(KnowledgePoint.id)
        )
        assert point_id is not None

    with TestClient(app) as client:
        practice = client.post("/api/v1/ai/actions", headers=HEADERS, json={
            "action": "start_practice", "payload": {"knowledge_point_id": point_id},
        })
        assert practice.status_code == 200
        assert practice.json()["question_count"] > 0
        assert practice.json()["target_route"].startswith("/practice/")

        first = client.post("/api/v1/ai/actions", headers=HEADERS, json={
            "action": "add_learning_task", "payload": {"knowledge_point_id": point_id},
        })
        second = client.post("/api/v1/ai/actions", headers=HEADERS, json={
            "action": "add_learning_task", "payload": {"knowledge_point_id": point_id},
        })
        assert first.status_code == 200
        assert second.status_code == 200
        assert second.json()["status"] == "existing"
        assert first.json()["task_id"] == second.json()["task_id"]

    with SessionLocal() as db:
        db.execute(delete(PracticeSession).where(PracticeSession.id == practice.json()["session_id"]))
        db.execute(delete(PlanTask).where(PlanTask.id == first.json()["task_id"]))
        db.commit()
