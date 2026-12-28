import asyncio
import json
import os
import zipfile
from pathlib import Path

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.main import app

HEADERS = {"x-session-token": "test-token"}


def test_deepseek_interview_round_and_report(monkeypatch) -> None:
    from app.api import system_features

    async def fake_opening_question(**_kwargs):
        question = "请解释进程与线程的区别，并结合一次实际调度场景说明。"
        return {"content": question, "content_zh": question, "content_en": ""}, "deepseek-v4-flash"

    async def fake_follow_up_question(**kwargs):
        answer_count = sum(item["role"] == "user" for item in kwargs["transcript"])
        question = f"第 {answer_count} 轮追问：你如何验证这个结论？"
        return {"content": question, "content_zh": question, "content_en": ""}, "deepseek-v4-flash"

    async def fake_interview_report(**_kwargs):
        return {
            "summary": "回答具备基本结构，技术证据仍需加强。",
            "scores": {
                "表达清晰度": 78, "结构": 76, "专业准确度": 74, "证据": 65,
                "深度": 70, "反应速度": 80, "术语使用": 75, "风险表述": 68,
            },
            "strengths": ["核心概念表述清晰"],
            "improvements": ["补充可验证的项目证据"],
            "provider": "deepseek",
            "model": "deepseek-v4-flash",
        }

    monkeypatch.setattr(system_features, "opening_question", fake_opening_question)
    monkeypatch.setattr(system_features, "follow_up_question", fake_follow_up_question)
    monkeypatch.setattr(system_features, "interview_report", fake_interview_report)
    with TestClient(app) as client:
        started = client.post("/api/v1/interviews", headers=HEADERS, json={"mode": "专业知识", "duration_minutes": 15})
        assert started.status_code == 200
        assert started.json()["provider"] == "deepseek"
        session_id = started.json()["id"]
        first = client.post(f"/api/v1/interviews/{session_id}/answer", headers=HEADERS, json={"answer": "进程是资源分配单位，线程是调度单位。"})
        assert first.status_code == 200
        early_report = client.post(f"/api/v1/interviews/{session_id}/finish", headers=HEADERS)
        assert early_report.status_code == 422
        second = client.post(f"/api/v1/interviews/{session_id}/answer", headers=HEADERS, json={"answer": "我会检查等待图和资源持有关系。"})
        assert second.json()["can_finish"] is True
        report = client.post(f"/api/v1/interviews/{session_id}/finish", headers=HEADERS)
        assert report.status_code == 200
        assert len(report.json()["scores"]) == 8
        assert report.json()["provider"] == "deepseek"
        assert len(report.json()["transcript"]) == 5


def test_latest_completed_report_is_available_for_review() -> None:
    with TestClient(app) as client:
        latest = client.get("/api/v1/interviews/latest-report", headers=HEADERS)
        assert latest.status_code == 200
        assert latest.json()["available"] is True
        assert len(latest.json()["scores"]) == 8


def test_english_interview_returns_bilingual_question_and_can_cancel_early(monkeypatch) -> None:
    from app.api import system_features

    async def fake_opening_question(**_kwargs):
        return {
            "content": "Please introduce a technical challenge you solved.",
            "content_zh": "请介绍一个你解决过的技术难题。",
            "content_en": "Please introduce a technical challenge you solved.",
        }, "deepseek-v4-flash"

    monkeypatch.setattr(system_features, "opening_question", fake_opening_question)
    with TestClient(app) as client:
        started = client.post("/api/v1/interviews", headers=HEADERS, json={"mode": "英语口语", "duration_minutes": 10})
        assert started.status_code == 200
        assert started.json()["question"] == "Please introduce a technical challenge you solved."
        assert started.json()["question_zh"] == "请介绍一个你解决过的技术难题。"
        assert started.json()["question_en"].startswith("Please introduce")

        session_id = started.json()["id"]
        cancelled = client.post(f"/api/v1/interviews/{session_id}/cancel", headers=HEADERS)
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["answered"] == 0
        rejected = client.post(f"/api/v1/interviews/{session_id}/answer", headers=HEADERS, json={"answer": "My answer"})
        assert rejected.status_code == 404


def test_english_question_is_drafted_in_chinese_then_translated(monkeypatch) -> None:
    from app.services import interview_agent

    class Response:
        def __init__(self, content: str):
            self.content = content
            self.model = "deepseek-v4-flash"

    class Provider:
        def __init__(self):
            self.calls: list[list[dict[str, str]]] = []

        async def chat(self, messages, **_kwargs):
            self.calls.append(messages)
            if len(self.calls) == 1:
                return Response("请介绍一个你解决过的技术难题，并说明你的具体贡献。")
            return Response("Please describe a technical challenge you solved and explain your specific contribution.")

    provider = Provider()
    monkeypatch.setattr(interview_agent, "_provider", lambda *_args, **_kwargs: provider)
    question, model = asyncio.run(interview_agent.opening_question(
        api_key="test-key",
        model="deepseek-v4-flash",
        mode="英语口语",
        target_major="计算机科学与技术",
        target_regions=["海南"],
    ))
    assert len(provider.calls) == 2
    assert "中文问题底稿" in provider.calls[0][0]["content"]
    assert "translation agent" in provider.calls[1][0]["content"]
    assert question["content_zh"].startswith("请介绍")
    assert question["content_en"].startswith("Please describe")
    assert question["content"] == question["content_en"]
    assert model == "deepseek-v4-flash"


def test_english_translation_retries_when_model_returns_chinese(monkeypatch) -> None:
    from app.services import interview_agent

    class Response:
        model = "deepseek-v4-flash"

        def __init__(self, content: str):
            self.content = content

    class Provider:
        model = "deepseek-v4-flash"

        def __init__(self):
            self.responses = iter([
                "请介绍你为什么选择这个研究方向。",
                "请介绍你为什么选择这个研究方向。",
                "Please explain why you chose this research direction.",
            ])
            self.calls = 0

        async def chat(self, _messages, **_kwargs):
            self.calls += 1
            return Response(next(self.responses))

    provider = Provider()
    monkeypatch.setattr(interview_agent, "_provider", lambda *_args, **_kwargs: provider)
    question, _model = asyncio.run(interview_agent.opening_question(
        api_key="test-key",
        model="deepseek-v4-flash",
        mode="英语口语",
        target_major="计算机科学与技术",
        target_regions=[],
    ))
    assert provider.calls == 3
    assert question["content_en"] == "Please explain why you chose this research direction."


def test_english_pipeline_retries_when_chinese_draft_is_english(monkeypatch) -> None:
    from app.services import interview_agent

    class Response:
        model = "deepseek-v4-flash"

        def __init__(self, content: str):
            self.content = content

    class Provider:
        model = "deepseek-v4-flash"

        def __init__(self):
            self.responses = iter([
                "Please explain why you chose this research direction.",
                "请说明你为什么选择这个研究方向。",
                "Please explain why you chose this research direction.",
            ])
            self.calls = 0

        async def chat(self, _messages, **_kwargs):
            self.calls += 1
            return Response(next(self.responses))

    provider = Provider()
    monkeypatch.setattr(interview_agent, "_provider", lambda *_args, **_kwargs: provider)
    question, _model = asyncio.run(interview_agent.opening_question(
        api_key="test-key",
        model="deepseek-v4-flash",
        mode="英语口语",
        target_major="计算机科学与技术",
        target_regions=[],
    ))
    assert provider.calls == 3
    assert question["content_zh"] == "请说明你为什么选择这个研究方向。"
    assert question["content_en"] == "Please explain why you chose this research direction."


def test_change_requires_confirmation_and_high_impact_notifies() -> None:
    with TestClient(app) as client:
        programs = client.get("/api/v1/programs", headers=HEADERS).json()
        target_program = programs[0]
        target_response = client.post(
            "/api/v1/target-school",
            headers=HEADERS,
            json={"program_id": target_program["id"]},
        )
        assert target_response.status_code == 200
        source_id = target_program["latest"]["source_id"]
        compared = client.post("/api/v1/watchlist/compare", headers=HEADERS, json={
            "entity_type": "school_program", "entity_id": target_program["id"], "field_name": "score_line",
            "old_value": 327, "new_value": 330, "source_id": source_id, "impact_level": "high",
        })
        assert compared.status_code == 200
        assert compared.json()["status"] == "pending_confirmation"
        event_id = compared.json()["id"]
        event = next(item for item in client.get("/api/v1/watchlist", headers=HEADERS).json() if item["id"] == event_id)
        assert event["confirmed"] is False
        assert event["field_label"] == "复试基本分数线"
        assert event["old_display"] == "327 分"
        assert "·" in event["entity_label"]
        confirmed = client.post(f"/api/v1/watchlist/{event_id}/confirm", headers=HEADERS)
        assert confirmed.json()["history_preserved"] is True
        assert confirmed.json()["business_data_updated"] is True
        refreshed = client.get("/api/v1/programs", headers=HEADERS).json()
        assert next(item for item in refreshed if item["id"] == programs[0]["id"])["latest"]["score_line"] == 330
        notifications = client.get("/api/v1/notifications", headers=HEADERS).json()
        assert any(item["type"] == "school_change" for item in notifications["items"])
        cleared = client.delete("/api/v1/notifications", headers=HEADERS, params={"type": "school_change"})
        assert cleared.status_code == 200
        assert cleared.json()["deleted"] >= 1
        remaining = client.get("/api/v1/notifications", headers=HEADERS).json()
        assert all(item["type"] != "school_change" for item in remaining["items"])


def test_watchlist_follows_current_target_program() -> None:
    with TestClient(app) as client:
        programs = client.get("/api/v1/programs", headers=HEADERS).json()
        original_target = client.get("/api/v1/target-school/impact", headers=HEADERS).json()["target_program_id"]
        replacement = next(item for item in programs if item["id"] != original_target)
        try:
            changed = client.post("/api/v1/target-school", headers=HEADERS, json={"program_id": replacement["id"]})
            assert changed.status_code == 200
            visible = client.get("/api/v1/watchlist", headers=HEADERS).json()
            assert all(item["entity_id"] == replacement["id"] for item in visible)
        finally:
            if original_target:
                client.post("/api/v1/target-school", headers=HEADERS, json={"program_id": original_target})

        restored = client.get("/api/v1/watchlist", headers=HEADERS).json()
        assert all(item["entity_id"] == original_target for item in restored)


def test_backup_restore_export_and_diagnostics_exclude_secrets() -> None:
    with TestClient(app) as client:
        backup = client.post("/api/v1/settings/backup", headers=HEADERS)
        assert backup.status_code == 200
        backup_path = Path(backup.json()["path"])
        assert backup_path.exists()
        with zipfile.ZipFile(backup_path) as archive:
            assert set(archive.namelist()) == {"manifest.json", "yantu.db"}
            manifest = json.loads(archive.read("manifest.json"))
            assert manifest["secrets_included"] is False
            assert b"api_key" not in archive.read("manifest.json").lower()

        restored = client.post("/api/v1/settings/restore", headers=HEADERS, json={"backup_path": str(backup_path)})
        assert restored.status_code == 200
        assert Path(restored.json()["safety_backup"]).exists()
        exported = client.post("/api/v1/settings/export", headers=HEADERS)
        assert exported.json()["secrets_included"] is False
        diagnostics = client.post("/api/v1/system/export-diagnostics", headers=HEADERS)
        assert diagnostics.json()["api_key_included"] is False
        diagnostic_path = Path(diagnostics.json()["path"])
        with zipfile.ZipFile(diagnostic_path) as archive:
            combined = b"".join(archive.read(name) for name in archive.namelist())
            assert b"sk-9fb37" not in combined


def test_user_preferences_persist_and_drive_dashboard_goal() -> None:
    with TestClient(app) as client:
        previous = client.get("/api/v1/settings/preferences", headers=HEADERS).json()
        programs = client.get("/api/v1/programs", headers=HEADERS).json()
        computer = next(item for item in programs if item["program_code"] == "085404")
        security = next(item for item in programs if item["program_code"] == "085412")
        try:
            assert client.post(
                "/api/v1/target-school", headers=HEADERS, json={"program_id": computer["id"]}
            ).status_code == 200
            changed = client.put("/api/v1/settings/preferences", headers=HEADERS, json={
                "daily_study_hours": 6.5,
                "expected_score": 365,
                "target_major": "网络与信息安全",
                "target_regions": ["华东", "华南"],
                "risk_preference": "进取",
            })
            assert changed.status_code == 200
            assert changed.json()["target_regions"] == ["华东", "华南"]
            assert changed.json()["target_school_program_id"] is None
            dashboard = client.get("/api/v1/dashboard", headers=HEADERS).json()
            assert dashboard["daily_goal_minutes"] == 390
            assert dashboard["target_major"] == "网络与信息安全"
            assert dashboard["target_school"] == "未设置目标院校"

            selected = client.post(
                "/api/v1/target-school", headers=HEADERS, json={"program_id": security["id"]}
            )
            assert selected.status_code == 200
            linked = client.get("/api/v1/settings/preferences", headers=HEADERS).json()
            assert linked["target_major"] == "网络与信息安全"
            assert linked["target_school_program_id"] == security["id"]
        finally:
            client.put("/api/v1/settings/preferences", headers=HEADERS, json={
                "daily_study_hours": previous["daily_study_hours"],
                "expected_score": previous["expected_score"],
                "target_major": previous["target_major"],
                "target_regions": previous["target_regions"],
                "risk_preference": previous["risk_preference"],
            })
            if previous["target_school_program_id"]:
                client.post(
                    "/api/v1/target-school",
                    headers=HEADERS,
                    json={"program_id": previous["target_school_program_id"]},
                )
