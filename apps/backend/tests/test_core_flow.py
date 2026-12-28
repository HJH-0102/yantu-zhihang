import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app

HEADERS = {"x-session-token": "test-token"}


def test_dashboard_and_profile_are_seeded_from_database() -> None:
    with TestClient(app) as client:
        dashboard = client.get("/api/v1/dashboard", headers=HEADERS)
        assert dashboard.status_code == 200
        body = dashboard.json()
        assert body["nickname"] == "小研"
        assert body["target_school"]
        assert len(body["mastery"]) == 4
        assert len(body["study_trend"]) == 7
        assert body["tasks"]

        dimensions = client.get("/api/v1/profile/dimensions", headers=HEADERS)
        assert dimensions.status_code == 200
        assert len(dimensions.json()) >= 8
        key = dimensions.json()[0]["key"]
        evidence = client.get(f"/api/v1/profile/dimensions/{key}/evidence", headers=HEADERS)
        assert evidence.status_code == 200
        assert len(evidence.json()) >= 2


def test_completing_task_persists_and_refreshes_dashboard() -> None:
    with TestClient(app) as client:
        before = client.get("/api/v1/dashboard", headers=HEADERS).json()
        task = before["tasks"][0]
        response = client.post(f"/api/v1/tasks/{task['id']}/complete", headers=HEADERS)
        assert response.status_code == 200
        assert response.json()["status"] == "done"
        assert response.json()["time_source"] == "none"
        assert response.json()["recorded_seconds"] == 0
        after = client.get("/api/v1/dashboard", headers=HEADERS).json()
        updated = next(item for item in after["tasks"] if item["id"] == task["id"])
        assert updated["status"] == "done"
        assert updated["actual_minutes"] == task["actual_minutes"]


def test_onboarding_settings_persist_and_demo_reset_reseeds() -> None:
    with TestClient(app) as client:
        saved = client.put(
            "/api/v1/settings",
            headers=HEADERS,
            json={"values": {"onboarding.draft": {"step": 3, "profile": {"nickname": "测试"}}, "onboarding.completed": True}},
        )
        assert saved.status_code == 200
        assert saved.json()["onboarding.draft"]["step"] == 3

        reset = client.post("/api/v1/system/reset-demo", headers=HEADERS)
        assert reset.status_code == 200
        assert reset.json()["status"] == "completed"
        settings = client.get("/api/v1/settings", headers=HEADERS).json()
        assert settings["ai.provider"] == "deepseek"
        dashboard = client.get("/api/v1/dashboard", headers=HEADERS).json()
        assert dashboard["nickname"] == "小研"
        assert dashboard["tasks"]
        assert dashboard["correct_rate"] == 0
