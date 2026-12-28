import json
import os
import asyncio
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("YANTU_DATA_DIR", str(Path(".test-data").resolve()))
os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.ai.base import AIResponse
from app.ai.openai_compatible import DeepSeekProvider
from app.main import app
import app.services.personalized_resources as resource_service
import app.services.profile_dialogue as profile_service

HEADERS = {"x-session-token": "test-token"}


async def fake_deepseek_chat(self, messages, **_kwargs):
    system = messages[0]["content"]
    if "学习画像抽取" in system:
        content = {
            "reply": "你更偏好先建立视觉结构，再通过实践验证理解。",
            "updates": [{
                "key": "cognitive_style",
                "score": 82,
                "confidence": .91,
                "evidence_quote": "我更喜欢先看图解",
                "reason": "用户明确表达视觉化理解偏好",
            }],
            "next_question": "你在什么类型的题目上最容易反复出错？",
        }
    elif "SafetyVerificationAgent" in system:
        content = {
            "status": "passed",
            "issues": [],
            "resource_scores": {
                "explanation": .94, "mind_map": .92, "practice": .9,
                "reading": .88, "code_lab": .93, "pitfall_analysis": .91,
                "audio_review": .9, "review_deck": .92,
            },
            "summary": "八类资源结构完整，事实边界和代码安全检查通过",
        }
    elif "ConceptTutorAgent" in system:
        content = {"title": "快速排序讲解", "summary": "从分区不变量理解递归边界，结合图示与反例建立稳定认知。", "sections": [{"heading": "分区机制", "content": "每轮把基准值放到最终位置，并保持左右区间的不变量。"}, {"heading": "递归边界", "content": "子区间长度小于等于一时停止，避免重复处理基准位置。"}], "key_takeaways": ["先维护不变量", "再缩小递归区间"]}
    elif "KnowledgeArchitectAgent" in system:
        content = {"title": "快速排序知识导图", "center": "快速排序", "branches": [{"label": "机制", "children": ["基准选择", "双指针分区", "递归"]}, {"label": "边界", "children": ["空区间", "单元素", "重复元素"]}, {"label": "复杂度", "children": ["平均 O(n log n)", "最坏 O(n²)"]}]}
    elif "AssessmentDesignerAgent" in system:
        content = {"title": "快速排序分层练习", "questions": [{"stem": "一次分区完成后可以确定什么？", "type": "choice", "options": ["全部元素有序", "基准位于最终位置", "左右区间长度相等", "复杂度固定"], "answer": "B", "analysis": "分区只保证基准位置确定，左右区间仍需继续处理。", "level": "基础"}, {"stem": "说明递归终止条件。", "type": "short_answer", "options": [], "answer": "left >= right", "analysis": "区间不足两个元素时无需继续分区。", "level": "进阶"}, {"stem": "重复元素很多时如何改进？", "type": "short_answer", "options": [], "answer": "三路分区", "analysis": "把小于、等于和大于基准的元素分开。", "level": "迁移"}]}
    elif "ResearchGuideAgent" in system:
        content = {"title": "排序算法拓展阅读", "items": [{"title": "分治算法设计", "reason": "理解递归子问题划分", "focus": "递归树与边界", "search_hint": "高校 数据结构 分治算法 课程"}, {"title": "排序稳定性", "reason": "比较不同排序适用场景", "focus": "稳定与原地", "search_hint": "高校 数据结构 排序稳定性"}, {"title": "三路快速排序", "reason": "处理重复元素", "focus": "三段不变量", "search_hint": "高校 三路快速排序 教学"}]}
    elif "PracticeEngineerAgent" in system:
        content = {"title": "快速排序代码实操", "language": "python", "objective": "实现支持重复元素的原地快速排序", "starter_code": "def quick_sort(values):\n    # 完成分区与递归\n    return values\n\nprint(quick_sort([3, 1, 3, 2]))", "stdin": "", "tests": [{"input": "[3,1,3,2]", "expected": "[1,2,3,3]"}, {"input": "[]", "expected": "[]"}], "knowledge_points": ["分区", "递归边界", "重复元素"]}
    elif "MisconceptionCoachAgent" in system:
        content = {"title": "快速排序易错辨析", "summary": "重点区分分区后基准位置与整体有序的边界。", "items": [{"misconception": "一次分区后整个数组已经有序", "why_wrong": "分区只保证基准元素的位置确定", "counterexample": "[3, 1, 4, 2] 以 2 为基准时左区间仍可能无序", "correct_rule": "基准左右区间仍需递归处理", "self_check": "分区结束后还能确定哪些信息？"}], "transfer_question": "说明重复元素较多时如何改进快速排序。"}
    elif "AudioLearningAgent" in system:
        content = {
            "title": "快速排序随身复习",
            "summary": "用三段音频回顾分区机制、递归边界与常见误区。",
            "mode": "single_speaker", "voice": "x6_lingfeiyi_pro",
            "segments": [
                {"speaker": "讲解员", "title": "先回忆目标", "text": "快速排序每一轮先选择基准值，再把较小和较大的元素分到两侧。", "key_point": "分区确定基准的最终位置"},
                {"speaker": "讲解员", "title": "边界检查", "text": "递归区间只剩一个或没有元素时停止，重复元素较多时可以考虑三路分区。", "key_point": "递归必须持续缩小区间"},
                {"speaker": "讲解员", "title": "自测", "text": "现在请回答，一次分区结束后，哪些元素的位置可以确定？", "key_point": "区分局部确定与整体有序"},
            ],
            "key_takeaways": ["基准位置确定", "子区间继续递归", "重复元素可用三路分区"],
            "estimated_minutes": 4,
        }
    elif "CurriculumDesignerAgent" in system:
        content = {
            "title": "快速排序复习课件",
            "subtitle": "从分区机制到边界迁移",
            "teaching_objective": "能够解释分区不变量并判断递归边界",
            "scenes": [
                {"type": "cover", "title": "快速排序", "learning_goal": "明确本轮学习主题", "visual_kind": "none"},
                {"type": "concept", "title": "分区不变量", "learning_goal": "建立核心概念模型", "visual_kind": "layers"},
                {"type": "process", "title": "分区过程", "learning_goal": "解释关键步骤", "visual_kind": "flow"},
                {"type": "comparison", "title": "局部确定与整体有序", "learning_goal": "区分两个判断边界", "visual_kind": "comparison"},
                {"type": "example", "title": "一次完整分区", "learning_goal": "迁移到具体数组", "visual_kind": "input_output"},
                {"type": "pitfall", "title": "重复元素陷阱", "learning_goal": "识别常见误区", "visual_kind": "matrix"},
                {"type": "summary", "title": "知识收束", "learning_goal": "复述完整链路", "visual_kind": "flow"},
                {"type": "quiz", "title": "迁移自测", "learning_goal": "检验独立应用", "visual_kind": "none"},
            ],
        }
    elif "ReviewDeckAgent" in system:
        content = {
            "title": "快速排序复习课件", "subtitle": "从分区机制到边界迁移",
            "teaching_objective": "能够解释分区不变量并判断递归边界", "theme": "study-light",
            "slides": [
                {"type": "cover", "title": "快速排序", "kicker": "复习课件", "body": "理解分区不变量与递归边界", "bullets": [], "steps": []},
                {"type": "objectives", "title": "本轮目标", "kicker": "目标", "body": "完成后能够解释一次分区的结果。", "bullets": ["说明基准作用", "写出递归终止条件"], "steps": []},
                {"type": "process", "title": "分区过程", "kicker": "机制", "body": "每轮把问题拆成更小区间。", "bullets": [], "steps": ["选择基准", "移动指针", "固定基准", "递归子区间"], "visual": {"kind": "flow", "title": "分区动作链", "nodes": [{"label": "选择基准", "detail": "建立比较参照", "tone": "primary"}, {"label": "移动指针", "detail": "维持左右不变量", "tone": "success"}, {"label": "递归", "detail": "继续处理子区间", "tone": "warning"}]}},
                {"type": "summary", "title": "复习结论", "kicker": "总结", "body": "分区只确定基准位置。", "bullets": ["平均复杂度 O(n log n)", "最坏复杂度 O(n²)"], "steps": []},
                {"type": "quiz", "title": "一分钟自测", "kicker": "自测", "body": "", "bullets": [], "steps": [], "question": "一次分区后整个数组是否有序？", "answer": "不一定，左右子区间仍需处理。"},
            ],
            "estimated_minutes": 8,
        }
    elif "LearningPathPlannerAgent" in system:
        content = {"steps": [
            {"resource_type": "explanation", "reason": "先建立分区不变量的直觉理解", "estimated_minutes": 30, "success_criteria": "能解释基准进入最终位置的原因"},
            {"resource_type": "pitfall_analysis", "reason": "用反例澄清分区边界与常见误判", "estimated_minutes": 25, "success_criteria": "能用反例解释至少两处易错边界"},
            {"resource_type": "mind_map", "reason": "整理机制、边界与复杂度", "estimated_minutes": 20, "success_criteria": "能复述三类关键分支"},
            {"resource_type": "audio_review", "reason": "用听觉复述巩固分区与递归边界", "estimated_minutes": 12, "success_criteria": "不看材料回答音频中的自测问题"},
            {"resource_type": "review_deck", "reason": "通过逐页复习串联关键结论", "estimated_minutes": 20, "success_criteria": "完成课件自测并说出核心边界"},
            {"resource_type": "practice", "reason": "用分层题验证理解", "estimated_minutes": 40, "success_criteria": "基础与进阶题正确率达到 80%"},
            {"resource_type": "code_lab", "reason": "把不变量迁移到可运行代码", "estimated_minutes": 55, "success_criteria": "通过重复元素和空数组测试"},
            {"resource_type": "reading", "reason": "最后扩展到三路分区", "estimated_minutes": 25, "success_criteria": "能说明三路分区适用场景"},
        ]}
    else:
        raise AssertionError(f"unexpected agent prompt: {system}")
    return AIResponse(content=json.dumps(content, ensure_ascii=False), provider="deepseek", model="deepseek-v4-flash", confidence=.9)


class RepairingProvider:
    async def chat(self, _messages, **kwargs):
        assert kwargs["response_format"] == {"type": "json_object"}
        return AIResponse(
            content='{"title":"修复后的课件","slides":[]}',
            provider="deepseek", model="deepseek-v4-flash", confidence=.9,
        )


def test_structured_resource_repair_requests_json_object_mode() -> None:
    repaired = asyncio.run(resource_service._parse_or_repair_json(
        RepairingProvider(), '{"title":"未完成"', schema='{"title":"课件标题"}', agent_name="ReviewDeckAgent",
    ))
    assert repaired["title"] == "修复后的课件"


def test_profile_dialogue_tolerates_non_json_provider_output(monkeypatch) -> None:
    async def malformed_chat(self, _messages, **_kwargs):
        return AIResponse(
            content="我理解了你的情况，建议继续记录一次具体任务结果。",
            provider="deepseek", model="deepseek-v4-flash", confidence=.7,
        )

    monkeypatch.setattr(DeepSeekProvider, "chat", malformed_chat)
    monkeypatch.setattr(profile_service, "get_settings", lambda: SimpleNamespace(
        deepseek_api_key="test-key", deepseek_model="deepseek-v4-flash",
    ))
    with TestClient(app) as client:
        response = client.post("/api/v1/profile/conversation", headers=HEADERS, json={
            "message": "最近复习操作系统时容易在进程同步题上卡住。",
        })
        assert response.status_code == 200
        body = response.json()
        assert body["structured_parse"] == "fallback"
        assert body["diagnosis"]["status"] == "needs_evidence"
        assert body["updates"] == []
        conversation = client.get("/api/v1/profile/conversation", headers=HEADERS).json()
        assistant = conversation["messages"][-1]
        assert assistant["metadata"]["structured_parse"] == "fallback"


async def fake_trusted_web_search(_db, query: str, _limit: int = 4):
    return {"items": [{
        "entity_id": 901,
        "title": f"高校公开课程：{query}",
        "description": "官方课程页公开的知识点说明。",
        "url": "https://example.edu.cn/course/quick-sort",
        "source_domain": "example.edu.cn",
        "credibility_score": .92,
        "evidence_scope": "discovery_snippet",
    }]}


def test_conversational_profile_requires_direct_quote_and_expands_dimensions(monkeypatch) -> None:
    monkeypatch.setattr(DeepSeekProvider, "chat", fake_deepseek_chat)
    monkeypatch.setattr(profile_service, "get_settings", lambda: SimpleNamespace(
        deepseek_api_key="test-key", deepseek_model="deepseek-v4-flash",
    ))
    with TestClient(app) as client:
        before = client.get("/api/v1/profile/dimensions", headers=HEADERS).json()
        assert len(before) >= 12
        old = next(item for item in before if item["key"] == "cognitive_style")
        response = client.post("/api/v1/profile/conversation", headers=HEADERS, json={
            "message": "我更喜欢先看图解，然后自己写代码验证。",
        })
        assert response.status_code == 200
        body = response.json()
        assert body["provider"] == "deepseek"
        assert body["updates"][0]["evidence_quote"] == "我更喜欢先看图解"
        assert body["updates"][0]["new_score"] > old["value"]["score"]
        evidence = client.get("/api/v1/profile/dimensions/cognitive_style/evidence", headers=HEADERS).json()
        assert any("我更喜欢先看图解" in item["description"] for item in evidence)
        events = client.get("/api/v1/profile/evidence-events", headers=HEADERS).json()
        assert events and events[-1]["source_type"] == "profile_dialogue"
        assert "cognitive_style" in events[-1]["payload"]["dimension_keys"]
        memory = client.get("/api/v1/profile/memory", headers=HEADERS)
        assert memory.status_code == 200
        assert memory.json()["evidence_events"]
        reflection = client.post("/api/v1/profile/reflections/run", headers=HEADERS)
        assert reflection.status_code == 200
        assert reflection.json()["status"] == "proposed"
        assert "仅采纳用户直接原话" in body["safeguards"]


def test_eight_agent_resources_are_persisted_verified_and_scheduled(monkeypatch) -> None:
    monkeypatch.setattr(DeepSeekProvider, "chat", fake_deepseek_chat)
    monkeypatch.setattr(resource_service, "get_settings", lambda: SimpleNamespace(
        deepseek_api_key="test-key", deepseek_model="deepseek-v4-flash", resource_web_search_enabled=True,
    ))
    monkeypatch.setattr(resource_service, "trusted_web_search", fake_trusted_web_search)
    with TestClient(app) as client:
        courses = client.get("/api/v1/courses", headers=HEADERS).json()
        course = courses[0]
        points = client.get(f"/api/v1/courses/{course['id']}/knowledge-points", headers=HEADERS).json()
        point = min(points, key=lambda item: item["mastery"])
        invalid = client.post("/api/v1/resource-bundles", headers=HEADERS, json={
            "course_id": course["id"], "knowledge_point_id": point["id"], "goal": "补齐薄弱点",
            "resource_types": [],
        })
        assert invalid.status_code == 422
        created = client.post("/api/v1/resource-bundles", headers=HEADERS, json={
            "course_id": course["id"],
            "knowledge_point_id": point["id"],
            "goal": "从理解到代码迁移掌握当前薄弱知识点",
            "resource_types": [
                "explanation", "pitfall_analysis", "practice", "reading", "code_lab", "mind_map",
                "audio_review", "review_deck",
            ],
        })
        assert created.status_code == 202
        bundle_id = created.json()["id"]
        bundle = client.get(f"/api/v1/resource-bundles/{bundle_id}", headers=HEADERS).json()
        assert bundle["status"] == "completed"
        assert bundle["progress"] == 100
        assert len(bundle["resources"]) == 8
        assert {item["resource_type"] for item in bundle["resources"]} == {
            "explanation", "mind_map", "practice", "reading", "code_lab", "pitfall_analysis",
            "audio_review", "review_deck",
        }
        mind_map = next(item for item in bundle["resources"] if item["resource_type"] == "mind_map")
        assert mind_map["content"]["markdown"].startswith("# 快速排序")
        assert "## 机制" in mind_map["content"]["markdown"]
        assert "visual_map" not in mind_map["content"]
        assert mind_map["content"]["branches"][0]["children"][0]["review_action"]
        assert mind_map["content"]["branches"][0]["children"][0]["practice_prompt"]
        practice = next(item for item in bundle["resources"] if item["resource_type"] == "practice")
        assert {question["level"] for question in practice["content"]["questions"]} == {"基础", "强化", "冲刺"}
        assert all(question["skill_target"] and question["hint"] for question in practice["content"]["questions"])
        assert bundle["verification"]["status"] == "passed"
        assert bundle["verification"]["method"] == "deepseek_and_rules"
        audio = next(item for item in bundle["resources"] if item["resource_type"] == "audio_review")
        assert audio["content"]["segments"][0]["speaker"] == "讲解员"
        assert audio["content"]["manifest"]["renderer"] == "audio_review"
        assert audio["content"]["manifest"]["estimated_minutes"] == 4
        deck = next(item for item in bundle["resources"] if item["resource_type"] == "review_deck")
        assert deck["content"]["slides"][-1]["type"] == "quiz"
        assert deck["content"]["teaching_objective"]
        assert deck["content"]["slides"][2]["visual"]["kind"] == "flow"
        assert deck["content"]["manifest"]["renderer"] == "review_deck"
        assert deck["verification"]["assurance"]["label"] == "依据充分"
        assert any("本地资料" in item for item in deck["verification"]["assurance"]["factors"])
        assert all(item["content"]["manifest"]["schema_version"] == "1.0" for item in bundle["resources"])
        assert len(bundle["pipeline"]) == 12
        assert all(item["status"] == "completed" for item in bundle["pipeline"])
        assert bundle["pipeline"][1]["agent_name"] == "EvidenceRetrievalAgent"
        assert all(item["citations"] for item in bundle["resources"])
        assert all(any(item["source_type"] == "trusted_web" for item in resource["citations"]) for resource in bundle["resources"])
        assert bundle["learning_path"][0]["planner"] == "LearningPathPlannerAgent"
        assert bundle["learning_path"][0]["resource_type"] == "explanation"
        scheduled = client.post(f"/api/v1/resource-bundles/{bundle_id}/schedule", headers=HEADERS)
        assert scheduled.status_code == 200
        assert scheduled.json()["created"] == 8
        repeated = client.post(f"/api/v1/resource-bundles/{bundle_id}/schedule", headers=HEADERS).json()
        assert repeated["status"] == "already_scheduled"
        cannot_cancel_finished = client.post(f"/api/v1/resource-bundles/{bundle_id}/cancel", headers=HEADERS)
        assert cannot_cancel_finished.status_code == 409
        resource_id = bundle["resources"][0]["id"]
        started = client.post(f"/api/v1/learning-resources/{resource_id}/study/start", headers=HEADERS)
        assert started.status_code == 200
        assert started.json()["status"] == "running"
        stopped = client.post(f"/api/v1/learning-resources/{resource_id}/study/stop", headers=HEADERS)
        assert stopped.status_code == 200
        assert stopped.json()["total_seconds"] >= 1
        feedback = client.post(f"/api/v1/learning-resources/{resource_id}/feedback", headers=HEADERS, json={
            "helpful": True, "difficulty_match": 4, "note": "内容粒度合适",
        })
        assert feedback.status_code == 200
        assert feedback.json()["profile_updated"] is True
        assert feedback.json()["usage_status"] == "viewing"
        completed = client.post(f"/api/v1/learning-resources/{resource_id}/complete", headers=HEADERS, json={
            "completion_percent": 100, "self_rating": 4, "quiz_score": 80,
        })
        assert completed.status_code == 200
        assert completed.json()["usage_status"] == "completed"
        assert completed.json()["mastery_after"] > completed.json()["mastery_before"]
        assert completed.json()["path_revision"]["remaining"] == 7
        assert completed.json()["path_revision"]["before_order"]
        assert completed.json()["path_revision"]["after_order"]
        assert completed.json()["tracked_seconds"] >= 1
        assert completed.json()["evidence_quality"] == "tracked_and_assessed"
        decisions = client.get(f"/api/v1/plans/{scheduled.json()['plan_id']}/decisions", headers=HEADERS).json()
        assert any(item["decision_type"] == "path_adjustment" for item in decisions)
        preference_evidence = client.get(
            "/api/v1/profile/dimensions/resource_preference/evidence", headers=HEADERS,
        ).json()
        assert any(f"#{resource_id}" not in item["description"] and "内容粒度合适" in item["description"] for item in preference_evidence)
