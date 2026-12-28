import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app
from app.services.planning import PlannedItem, fit_to_capacity, task_priority

HEADERS = {"x-session-token": "test-token"}


def test_priority_uses_spec_weights() -> None:
    assert task_priority(
        knowledge_gap=1, exam_importance=1, prerequisite_readiness=1,
        wrong_frequency=1, forgetting_risk=1, target_school_relevance=1,
    ) == 1.0
    assert task_priority(
        knowledge_gap=1, exam_importance=0, prerequisite_readiness=0,
        wrong_frequency=0, forgetting_risk=0, target_school_relevance=0,
    ) == 0.3


def test_capacity_never_exceeds_85_percent() -> None:
    items = [PlannedItem(f"task-{i}", 60, 1 - i / 10, "study", "数据结构") for i in range(10)]
    selected, buffer = fit_to_capacity(items, 300)
    assert sum(item.estimated_minutes for item in selected) <= 255
    assert buffer == 255 - sum(item.estimated_minutes for item in selected)


def test_target_impact_explains_plan_coverage() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/plans/target-impact", headers=HEADERS)
        assert response.status_code == 200
        body = response.json()
        assert body["label"]
        assert body["total_task_count"] >= body["relevant_task_count"]
        assert set(body["covered_courses"]).issubset(set(body["courses"]))
        assert set(body["uncovered_courses"]).issubset(set(body["courses"]))
        assert set(body["covered_courses"]).isdisjoint(set(body["uncovered_courses"]))


def test_plan_generation_requires_preview_before_write() -> None:
    with TestClient(app) as client:
        plans_before = client.get("/api/v1/plans", headers=HEADERS).json()
        count_before = len(plans_before[0]["tasks"])
        preview = client.post("/api/v1/plans/generate", headers=HEADERS, json={"available_minutes": 300, "preview": True})
        assert preview.status_code == 200
        assert preview.json()["status"] == "preview"
        assert preview.json()["planned_minutes"] <= preview.json()["capacity_minutes"]
        unchanged = client.get("/api/v1/plans", headers=HEADERS).json()
        assert len(unchanged[0]["tasks"]) == count_before
        committed = client.post("/api/v1/plans/generate", headers=HEADERS, json={"available_minutes": 300, "preview": False})
        assert committed.status_code == 200
        assert committed.json()["created"] > 0
        changed = client.get("/api/v1/plans", headers=HEADERS).json()
        assert len(changed[0]["tasks"]) == count_before + committed.json()["created"]
        decisions = client.get(f"/api/v1/plans/{committed.json()['plan_id']}/decisions", headers=HEADERS)
        assert decisions.status_code == 200
        assert decisions.json()[-1]["decision_type"] == "plan_generation"
        assert decisions.json()[-1]["after"]["created_tasks"]


def test_strategy_changes_preview_order_without_bypassing_capacity() -> None:
    with TestClient(app) as client:
        recovery = client.post(
            "/api/v1/plans/generate",
            headers=HEADERS,
            json={"available_minutes": 300, "preview": True, "strategy": "recovery"},
        )
        sprint = client.post(
            "/api/v1/plans/generate",
            headers=HEADERS,
            json={"available_minutes": 300, "preview": True, "strategy": "sprint"},
        )
        assert recovery.status_code == sprint.status_code == 200
        assert recovery.json()["strategy"] == "recovery"
        assert sprint.json()["strategy"] == "sprint"
        assert recovery.json()["planned_minutes"] <= recovery.json()["capacity_minutes"]
        assert sprint.json()["planned_minutes"] <= sprint.json()["capacity_minutes"]
        assert recovery.json()["diff"][0]["title"] != sprint.json()["diff"][0]["title"]


def test_timer_and_drag_update_persist() -> None:
    with TestClient(app) as client:
        plan = client.get("/api/v1/plans", headers=HEADERS).json()[0]
        task = plan["tasks"][0]
        updated = client.put(f"/api/v1/tasks/{task['id']}", headers=HEADERS, json={"status": "doing", "order_index": 2})
        assert updated.status_code == 200
        assert updated.json()["status"] == "doing"
        started = client.post(f"/api/v1/tasks/{task['id']}/start-timer", headers=HEADERS)
        assert started.status_code == 200
        stopped = client.post(f"/api/v1/tasks/{task['id']}/stop-timer", headers=HEADERS)
        assert stopped.status_code == 200
        assert stopped.json()["duration_seconds"] >= 1
