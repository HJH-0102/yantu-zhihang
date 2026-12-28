import hashlib
import os
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import WebResource

HEADERS = {"x-session-token": "test-token"}


def test_favorites_persist_and_can_be_removed() -> None:
    with TestClient(app) as client:
        program_id = client.get("/api/v1/programs", headers=HEADERS).json()[1]["id"]
        added = client.post(f"/api/v1/school-favorites/{program_id}", headers=HEADERS)
        assert added.status_code == 200
        assert program_id in client.get("/api/v1/school-favorites", headers=HEADERS).json()["program_ids"]
        removed = client.delete(f"/api/v1/school-favorites/{program_id}", headers=HEADERS)
        assert removed.status_code == 200
        assert program_id not in client.get("/api/v1/school-favorites", headers=HEADERS).json()["program_ids"]


def test_agent_attention_is_bound_to_current_admission_year() -> None:
    from app.services.school_intelligence import configured_admission_year, normalize_attention

    assert normalize_attention("核查2024年或最新招生简章", 2026) == "核查2026年或最新招生简章"
    assert normalize_attention("打开官方原文核查专业目录", 2026).endswith("核对2026年官方招生信息")
    fake_db = SimpleNamespace(scalar=lambda _query: SimpleNamespace(goal=SimpleNamespace(exam_year=2027)))
    assert configured_admission_year(fake_db) == 2027


def test_target_and_favorites_drive_active_provider_screened_notifications(monkeypatch) -> None:
    from app.services import school_intelligence as service

    async def fake_search(db, query: str, _limit: int):
        query_key = hashlib.sha256(query.encode()).hexdigest()[:12]
        items = []
        for kind, title in (("accepted", "官方研究生招生简章"), ("rejected", "无关内容")):
            url = f"https://graduate.example.edu.cn/{query_key}/{kind}"
            resource = db.scalar(select(WebResource).where(WebResource.url == url))
            if not resource:
                resource = WebResource(
                    url=url,
                    title=title,
                    excerpt="学校发布研究生招生与专业目录信息。",
                    source_name="高校官网",
                    source_domain="graduate.example.edu.cn",
                    source_type="trusted_web_search",
                    official=True,
                    safety_status="safe",
                    verification_status="domain_verified",
                    credibility_score=.94,
                    published_at=None,
                    fetched_at=datetime.now(timezone.utc),
                    content_hash=hashlib.sha256(url.encode()).hexdigest(),
                    search_query=query,
                    intent="school",
                    metadata_json={"write_policy": "review_required"},
                )
                db.add(resource)
                db.flush()
            items.append({"entity_id": resource.id})
        return {"items": items}

    async def fake_screen(**kwargs):
        if kwargs["title"] == "无关内容":
            return None
        return {
            "summary": "学校发布了与当前报考专业相关的招生信息。",
            "attention": "打开原文核对年度与专业目录",
            "category": "招生简章",
            "relevance": .93,
            "model": kwargs["provider"].model,
        }

    monkeypatch.setattr(service, "trusted_web_search", fake_search)
    monkeypatch.setattr(service, "_screen_and_summarize", fake_screen)
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(
        deepseek_api_key="deepseek-test-key",
        deepseek_model="deepseek-v4-flash",
        deepseek_base_url="https://api.deepseek.com",
        xfyun_spark_api_key="spark-test-key",
        xfyun_spark_model="spark-x",
        xfyun_spark_base_url="https://spark-api-open.xf-yun.com/x2/",
    ))

    with TestClient(app) as client:
        programs = client.get("/api/v1/programs", headers=HEADERS).json()
        target_id, favorite_id = programs[0]["id"], programs[1]["id"]
        current = client.get("/api/v1/school-favorites", headers=HEADERS).json()["program_ids"]
        for program_id in current:
            client.delete(f"/api/v1/school-favorites/{program_id}", headers=HEADERS)
        client.post("/api/v1/target-school", headers=HEADERS, json={"program_id": target_id})
        client.post(f"/api/v1/school-favorites/{favorite_id}", headers=HEADERS)

        context = client.get("/api/v1/school-intelligence/context", headers=HEADERS).json()["items"]
        assert [(item["program_id"], item["relation"]) for item in context] == [
            (target_id, "目标院校"),
            (favorite_id, "收藏院校"),
        ]

        synced = client.post("/api/v1/notifications/sync-school-intelligence", headers=HEADERS)
        assert synced.status_code == 200
        assert synced.json()["provider"] == "deepseek"
        assert synced.json()["accepted"] == 2
        assert synced.json()["screened"] == 4

        payload = client.get(
            "/api/v1/notifications",
            headers=HEADERS,
            params={"type": "school_intelligence"},
        ).json()
        assert len(payload["items"]) == 2
        assert {item["relation"] for item in payload["items"]} == {"目标院校", "收藏院校"}
        assert all(item["agent_screened"] for item in payload["items"])
        assert all(item["category"] == "招生简章" for item in payload["items"])
        assert all(item["relevance"] == .93 for item in payload["items"])
        assert all(item["ai_model"] == "deepseek-v4-flash" for item in payload["items"])
        assert all("无关内容" not in item["title"] for item in payload["items"])

        client.delete(f"/api/v1/school-favorites/{favorite_id}", headers=HEADERS)
        client.post("/api/v1/notifications/sync-school-intelligence", headers=HEADERS)
        remaining = client.get(
            "/api/v1/notifications",
            headers=HEADERS,
            params={"type": "school_intelligence"},
        ).json()["items"]
        assert len(remaining) == 1
        assert remaining[0]["relation"] == "目标院校"

        client.post("/api/v1/target-school", headers=HEADERS, json={"program_id": programs[2]["id"]})
        stale_hidden = client.get(
            "/api/v1/notifications",
            headers=HEADERS,
            params={"type": "school_intelligence"},
        ).json()
        assert stale_hidden == {"items": [], "unread": 0}
