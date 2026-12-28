import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.ai.base import AIResponse
from app.api import questions as question_api
from app.db.session import SessionLocal
from app.main import app
from app.models import AiRun, Attempt, PlanTask, WrongRecord
from app.services import wrong_diagnosis as service

HEADERS = {"x-session-token": "test-token"}
RESULT = {
    "surface_error": "所选答案与参考答案不同",
    "root_cause": "对题干条件的区分不足",
    "evidence": ["本次提交了与参考答案不同的选项"],
    "missing_prerequisites": ["题干涉及的定义"],
    "suggested_practice_count": 2,
    "practice_suggestion": "对照本题条件，举一个满足定义和一个不满足定义的例子。",
    "needs_code_lab": False,
}


@pytest.mark.parametrize("content", ["not json", "{}", json.dumps({**RESULT, "suggested_practice_count": 100})])
def test_rejects_invalid_diagnosis(content):
    with pytest.raises(ValueError):
        service.parse_diagnosis(content)


def configure(monkeypatch, provider):
    monkeypatch.setattr(question_api, "_provider_args", lambda *_: {
        "provider": "deepseek", "api_key": "test-only", "base_url": "https://example.invalid", "model": "test-model"})
    monkeypatch.setattr(service, "create_provider", lambda **_: provider)


def make_wrong(client):
    question = client.get("/api/v1/questions", headers=HEADERS,
        params={"type": "single_choice", "page_size": 1}).json()["items"][0]
    session = client.post("/api/v1/practice-sessions", headers=HEADERS,
        json={"mode": "practice", "question_ids": [question["id"]]}).json()
    response = client.post(f"/api/v1/practice-sessions/{session['id']}/answer", headers=HEADERS,
        json={"question_id": question["id"], "answer": "intentional-wrong", "duration_seconds": 12, "hint_level": 1})
    assert response.status_code == 200
    return next(w for w in client.get("/api/v1/wrong-records", headers=HEADERS).json()
        if w["question"]["id"] == question["id"])


def test_ai_diagnosis_uses_actual_answer_and_preserves_other_state(monkeypatch):
    captured = {}
    class Provider:
        async def chat(self, messages, **kwargs):
            captured.update(json.loads(messages[1]["content"]))
            return AIResponse(content=json.dumps(RESULT), provider="deepseek", model="test-model")
    configure(monkeypatch, Provider())
    with TestClient(app) as client:
        wrong = make_wrong(client)
        with SessionLocal() as db:
            attempts_before = [(a.id, a.correct, a.score) for a in db.scalars(select(Attempt)).all()]
            tasks_before = [t.id for t in db.scalars(select(PlanTask)).all()]
        response = client.post(f"/api/v1/wrong-records/{wrong['id']}/diagnose", headers=HEADERS)
        assert response.status_code == 200
        result = response.json()
        assert result["confidence"] is None
        assert result["model"] == "test-model"
        assert "可能" in result["root_cause"]
        assert captured["attempts_latest_first"][0]["answer"] == "intentional-wrong"
        assert captured["attempts_latest_first"][0]["hint_level"] == 1
        assert captured["question"] == wrong["question"]["stem"]
        with SessionLocal() as db:
            saved = db.get(WrongRecord, wrong["id"])
            assert saved.root_cause == result["root_cause"]
            assert saved.review_status == wrong["review_status"]
            assert saved.wrong_count == wrong["wrong_count"]
            assert [(a.id, a.correct, a.score) for a in db.scalars(select(Attempt)).all()] == attempts_before
            assert [t.id for t in db.scalars(select(PlanTask)).all()] == tasks_before
            assert db.get(AiRun, result["agent_run_id"]).status == "completed"
        # Existing plan and review routes retain their separate behavior.
        plan = client.post("/api/v1/wrong-records/generate-remediation-plan", headers=HEADERS)
        assert plan.status_code == 200
        assert plan.json()["created_task_ids"]
        review = client.post(f"/api/v1/wrong-records/{wrong['id']}/review", headers=HEADERS, json={"passed": True})
        assert review.status_code == 200
        assert review.json()["review_status"] == "mastered"


@pytest.mark.parametrize("failure", ["invalid", "network", "timeout"])
def test_failed_diagnosis_does_not_replace_saved_cause(monkeypatch, failure):
    class Provider:
        async def chat(self, *args, **kwargs):
            if failure == "network":
                raise RuntimeError("secret-provider-response")
            if failure == "timeout":
                raise TimeoutError("secret-provider-response")
            return AIResponse(content="{}", provider="deepseek", model="test-model")
    configure(monkeypatch, Provider())
    with TestClient(app) as client:
        wrong = make_wrong(client)
        response = client.post(f"/api/v1/wrong-records/{wrong['id']}/diagnose", headers=HEADERS)
        assert response.status_code == 502
        assert "secret-provider-response" not in response.text
        with SessionLocal() as db:
            assert db.get(WrongRecord, wrong["id"]).root_cause == wrong["root_cause"]
            run = db.scalar(select(AiRun).where(AiRun.task_type == "error_diagnosis").order_by(AiRun.id.desc()))
            assert run.status == "failed"
            assert "secret-provider-response" not in (run.error or "")


def test_missing_credentials_and_missing_record(monkeypatch):
    monkeypatch.setattr(question_api, "_provider_args", lambda *_: {"api_key": ""})
    with TestClient(app) as client:
        wrong = make_wrong(client)
        assert client.post(f"/api/v1/wrong-records/{wrong['id']}/diagnose", headers=HEADERS).status_code == 422
        assert client.post("/api/v1/wrong-records/99999999/diagnose", headers=HEADERS).status_code == 404
