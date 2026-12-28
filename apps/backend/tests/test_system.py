import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app


def test_health_initializes_demo_database() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["database"] == "connected"
        assert body["runtime"] == "local_client"
        assert "demo_mode" not in body


def test_protected_endpoint_requires_session_token() -> None:
    with TestClient(app) as client:
        assert client.get("/api/v1/system/status").status_code == 401
        response = client.get(
            "/api/v1/system/status", headers={"x-session-token": "test-token"}
        )
        assert response.status_code == 200
        assert response.json()["ai_provider"] == "deepseek"


def test_cors_preflight_does_not_require_session_token() -> None:
    with TestClient(app) as client:
        response = client.options(
            "/api/v1/system/status",
            headers={
                "origin": "http://127.0.0.1:5173",
                "access-control-request-method": "GET",
                "access-control-request-headers": "x-session-token",
            },
        )
        assert response.status_code == 200
        assert response.headers["access-control-allow-origin"] == "http://127.0.0.1:5173"


def test_quality_metrics_are_derived_from_local_records() -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/system/quality-metrics", headers={"x-session-token": "test-token"}
        )
        assert response.status_code == 200
        items = response.json()["items"]
        assert [item["label"] for item in items] == [
            "资料处理就绪", "学习资源生成", "题库核验覆盖", "回答证据覆盖", "Agent 任务成功",
        ]
        assert all(item["passed"] <= item["total"] for item in items)
        assert all(item["percent"] is None or 0 <= item["percent"] <= 100 for item in items)
