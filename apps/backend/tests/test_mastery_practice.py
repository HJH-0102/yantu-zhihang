import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app
from app.services.mastery import answer_quality, forgetting_risk, review_interval_days, update_mastery

HEADERS = {"x-session-token": "test-token"}


def test_mastery_formula_hint_penalty_and_drop_cap() -> None:
    assert answer_quality(correct_score=1, hint_level=0) == 1.0
    assert answer_quality(correct_score=1, hint_level=4) == 0.3
    assert update_mastery(.6, 1, True) == .7
    assert update_mastery(.8, 0, False) == .65
    assert review_interval_days(.39) == 1
    assert review_interval_days(.5) == 3
    assert review_interval_days(.7) == 7
    assert review_interval_days(.9) == 14
    assert review_interval_days(.9, consecutive_passes=2) == 21
    assert forgetting_risk(7, 3) == 2.3333


def test_question_generation_is_pending_review() -> None:
    with TestClient(app) as client:
        point = client.get("/api/v1/courses/1/knowledge-points", headers=HEADERS).json()[0]
        generated = client.post("/api/v1/questions/generate", headers=HEADERS, json={
            "course_id": 1, "knowledge_point_id": point["id"], "count": 2,
            "type": "single_choice", "difficulty": .6,
        })
        assert generated.status_code == 200
        assert generated.json()["verification_status"] == "pending_review"
        question_id = generated.json()["created_ids"][0]
        verified = client.post(f"/api/v1/questions/{question_id}/verify", headers=HEADERS)
        assert verified.json()["verification_status"] == "verified"


def test_practice_answer_updates_mastery_and_wrong_record(monkeypatch) -> None:
    # Diagnosis now requires a configured model; keep this learning-flow test offline.
    from app.api import questions as question_api
    async def diagnose(_db, wrong, _question, _config):
        return {"id": wrong.id, "provider": "test-provider", "root_cause": "可能存在概念混淆"}
    monkeypatch.setattr(question_api, "_provider_args", lambda *_: {"api_key": "test-only"})
    monkeypatch.setattr(question_api, "diagnose_wrong_record", diagnose)
    with TestClient(app) as client:
        questions = client.get("/api/v1/questions", headers=HEADERS, params={"course_id": 1}).json()["items"]
        question = questions[0]
        session = client.post("/api/v1/practice-sessions", headers=HEADERS, json={"mode": "sequential", "question_ids": [question["id"]]}).json()
        answer = client.post(f"/api/v1/practice-sessions/{session['id']}/answer", headers=HEADERS, json={
            "question_id": question["id"], "answer": "故意答错", "duration_seconds": 20, "hint_level": 2,
        })
        assert answer.status_code == 200
        result = answer.json()
        assert result["correct"] is False
        assert result["mastery_before"] - result["mastery_after"] <= .15
        finished = client.post(f"/api/v1/practice-sessions/{session['id']}/finish", headers=HEADERS)
        assert finished.json()["answered"] == 1
        assert finished.json()["accuracy"] == 0
        wrongs = client.get("/api/v1/wrong-records", headers=HEADERS).json()
        wrong = next(item for item in wrongs if item["question"]["id"] == question["id"])
        diagnosed = client.post(f"/api/v1/wrong-records/{wrong['id']}/diagnose", headers=HEADERS)
        assert diagnosed.status_code == 200
        assert diagnosed.json()["provider"] == "test-provider"


def test_exam_autosave_submit_and_report() -> None:
    with TestClient(app) as client:
        exam = client.get("/api/v1/exams", headers=HEADERS).json()[0]
        detail = client.get(f"/api/v1/exams/{exam['id']}", headers=HEADERS).json()
        started = client.post(f"/api/v1/exams/{exam['id']}/start", headers=HEADERS).json()
        answers = {str(question["id"]): "B" for question in detail["questions"]}
        saved = client.post(f"/api/v1/exams/{exam['id']}/autosave", headers=HEADERS, json={"attempt_id": started["attempt_id"], "answers": answers})
        assert saved.json()["answer_count"] == len(answers)
        submitted = client.post(f"/api/v1/exams/{exam['id']}/submit", headers=HEADERS, json={"attempt_id": started["attempt_id"], "answers": answers})
        assert submitted.status_code == 200
        report = client.get(f"/api/v1/exams/{exam['id']}/report", headers=HEADERS)
        assert report.status_code == 200
        assert "accuracy" in report.json()["report"]
