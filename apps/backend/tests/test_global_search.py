import os
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app

HEADERS = {"x-session-token": "test-token"}


def test_global_search_returns_ranked_actionable_entities() -> None:
    with TestClient(app) as client:
        response = client.get("/api/v1/global-search", headers=HEADERS, params={"q": "快速排序"})
        assert response.status_code == 200
        body = response.json()
        assert body["query"] == "快速排序"
        assert body["total"] >= 1
        assert all(item["route"].startswith("/") for item in body["items"])
        assert all({"key", "kind", "title", "subtitle", "description", "badge", "score"} <= item.keys() for item in body["items"])
        assert all("answer" not in item for item in body["items"])
        scores = [item["score"] for item in body["items"]]
        assert scores == sorted(scores, reverse=True)
        knowledge = next(item for item in body["items"] if item["kind"] == "knowledge")
        assert "/workspace?point=" in knowledge["route"]
        assert knowledge["route"].endswith("&tab=lecture")


def test_global_search_handles_whitespace_and_limit() -> None:
    with TestClient(app) as client:
        empty = client.get("/api/v1/global-search", headers=HEADERS, params={"q": " "})
        assert empty.status_code == 200
        assert empty.json()["items"] == []

        limited = client.get("/api/v1/global-search", headers=HEADERS, params={"q": "计算机", "limit": 5})
        assert limited.status_code == 200
        assert len(limited.json()["items"]) <= 5
