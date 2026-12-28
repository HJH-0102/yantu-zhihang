import json
import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.api import questions as question_api
from app.main import app
from app.services.short_answer_grading import parse_grading_response


HEADERS = {"x-session-token": "test-token"}


def test_parse_short_answer_grading_response() -> None:
    payload = parse_grading_response("""```json
    {"score": 0.78, "verdict": "pass", "matched_points": ["给出双指针"],
     "missing_points": ["未分析空间复杂度"], "feedback": "补充复杂度即可。"}
    ```""")

    assert payload["score"] == .78
    assert payload["verdict"] == "pass"
    assert payload["matched_points"] == ["给出双指针"]
    assert payload["missing_points"] == ["未分析空间复杂度"]


def test_grading_score_is_clamped() -> None:
    payload = parse_grading_response(json.dumps({"score": 1.4, "verdict": "unknown", "feedback": "ok"}))
    assert payload["score"] == 1.0
    assert payload["verdict"] == "pass"


def test_short_answer_submission_uses_agent_score(monkeypatch) -> None:
    async def fake_grade(_db, _question, _answer):
        return {
            "score": .76,
            "verdict": "pass",
            "matched_points": ["算法步骤正确"],
            "missing_points": ["复杂度说明不完整"],
            "feedback": "补充复杂度分析。",
            "agent_run_id": 9001,
            "provider": "xfyun_spark",
            "model": "spark-x",
        }

    monkeypatch.setattr(question_api, "grade_short_answer", fake_grade)
    with TestClient(app) as client:
        question = client.get(
            "/api/v1/questions",
            headers=HEADERS,
            params={"type": "short_answer", "page_size": 1},
        ).json()["items"][0]
        session = client.post(
            "/api/v1/practice-sessions",
            headers=HEADERS,
            json={"mode": "short_answer", "question_ids": [question["id"]]},
        ).json()
        response = client.post(
            f"/api/v1/practice-sessions/{session['id']}/answer",
            headers=HEADERS,
            json={"question_id": question["id"], "answer": "给出主要算法步骤，但未写复杂度。"},
        )

    assert response.status_code == 200
    result = response.json()
    assert result["correct"] is True
    assert result["score"] == .76
    assert result["grading"]["agent_run_id"] == 9001
