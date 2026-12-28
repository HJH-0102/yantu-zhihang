from datetime import date, datetime, timedelta, timezone

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.db.session import SessionLocal
from app.main import app
from app.models import Plan, PlanTask, StudySession, User


HEADERS = {"x-session-token": "test-token"}


def test_exam_target_can_switch_stage_year_and_date() -> None:
    with TestClient(app) as client:
        updated = client.put("/api/v1/dashboard/exam-target", headers=HEADERS, json={
            "exam_year": 2028,
            "stage": "interview",
            "date": "2028-03-28",
        })
        assert updated.status_code == 200
        body = updated.json()
        assert body["exam_year"] == 2028
        assert body["exam_target"]["label"] == "复试"
        assert body["exam_target"]["date"] == "2028-03-28"

        dashboard = client.get("/api/v1/dashboard", headers=HEADERS).json()
        assert dashboard["exam_year"] == 2028
        assert dashboard["exam_target"]["stage"] == "interview"
        assert dashboard["exam_defaults"]["interview"] == "2028-03-20"
        assert dashboard["exam_target"]["days_remaining"] == max(0, (date(2028, 3, 28) - date.today()).days)
        assert dashboard["advice"]["knowledge_point_id"]
        assert dashboard["advice"]["evidence"]


def test_focus_timer_is_exclusive_and_contributes_to_today() -> None:
    with TestClient(app) as client:
        before = client.get("/api/v1/dashboard", headers=HEADERS).json()
        if before["active_timer"]:
            client.post("/api/v1/study-timer/stop", headers=HEADERS)

        started = client.post("/api/v1/study-timer/start", headers=HEADERS, json={})
        assert started.status_code == 200
        duplicate = client.post("/api/v1/study-timer/start", headers=HEADERS, json={})
        assert duplicate.status_code == 409

        running = client.get("/api/v1/dashboard", headers=HEADERS).json()
        assert running["active_timer"]["task_title"] == "自由专注"
        assert running["today_seconds"] >= 0

        stopped = client.post("/api/v1/study-timer/stop", headers=HEADERS)
        assert stopped.status_code == 200
        assert stopped.json()["duration_seconds"] >= 1
        after = client.get("/api/v1/dashboard", headers=HEADERS).json()
        assert after["active_timer"] is None


def test_task_completion_records_only_an_active_timer() -> None:
    with TestClient(app) as client:
        with SessionLocal() as db:
            user = db.scalar(select(User).limit(1))
            plan = db.scalar(select(Plan).where(Plan.user_id == user.id, Plan.status == "active"))
            task = PlanTask(
                plan_id=plan.id,
                title="计时语义回归任务",
                task_type="study",
                estimated_minutes=120,
                actual_minutes=0,
                status="todo",
                priority=.5,
            )
            db.add(task); db.commit(); task_id = task.id

        completed = client.post(f"/api/v1/tasks/{task_id}/complete", headers=HEADERS)
        assert completed.status_code == 200
        assert completed.json()["actual_minutes"] == 0
        assert completed.json()["recorded_seconds"] == 0
        assert completed.json()["time_source"] == "none"

        with SessionLocal() as db:
            assert db.scalar(select(func.count(StudySession.id)).where(StudySession.task_id == task_id)) == 0
            task = db.get(PlanTask, task_id)
            task.status = "todo"; db.commit()

        started = client.post("/api/v1/study-timer/start", headers=HEADERS, json={"task_id": task_id})
        assert started.status_code == 200
        with SessionLocal() as db:
            session = db.scalar(select(StudySession).where(StudySession.task_id == task_id, StudySession.ended_at.is_(None)))
            session.started_at = datetime.now(timezone.utc) - timedelta(seconds=95)
            db.commit()

        timed = client.post(f"/api/v1/tasks/{task_id}/complete", headers=HEADERS)
        assert timed.status_code == 200
        assert 95 <= timed.json()["recorded_seconds"] <= 100
        assert timed.json()["actual_minutes"] == 2
        assert timed.json()["time_source"] == "active_timer"
        assert client.get("/api/v1/dashboard", headers=HEADERS).json()["active_timer"] is None


def test_dashboard_surfaces_recent_overdue_tasks_and_computed_risks() -> None:
    with TestClient(app) as client:
        with SessionLocal() as db:
            user = db.scalar(select(User).limit(1))
            plan = db.scalar(select(Plan).where(Plan.user_id == user.id, Plan.status == "active"))
            task = PlanTask(
                plan_id=plan.id,
                title="数据一致性审计任务",
                task_type="review",
                estimated_minutes=25,
                actual_minutes=0,
                status="todo",
                priority=.8,
                due_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
            db.add(task)
            db.commit()
            task_id = task.id

        dashboard = client.get("/api/v1/dashboard", headers=HEADERS).json()
        assert any(item["id"] == task_id for item in dashboard["tasks"])
        assert any("计划任务已逾期" in item for item in dashboard["risks"])
