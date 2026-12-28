import json

from fastapi.testclient import TestClient

from app.ai.base import AIResponse
from app.main import app
from app.search.providers import SearchResult, source_authority
from app.services import question_discovery


HEADERS = {"x-session-token": "test-token"}


def test_source_authority_prioritizes_government_and_university_domains() -> None:
    assert source_authority("https://yz.chsi.com.cn/example")[0] is True
    assert source_authority("https://cs.example.edu.cn/question")[0] is True
    assert source_authority("https://pintia.cn/problem-sets")[1] is True
    assert source_authority("https://example.com/question") == (False, False, "example.com")


def test_online_discovery_verifies_and_imports_without_answer_leak(monkeypatch) -> None:
    async def fake_search(self, query: str, limit: int = 8):
        return [SearchResult(
            title="某大学数据结构公开练习",
            url="https://cs.example.edu.cn/questions/tree",
            excerpt="公开资料说明完全二叉树的结点编号与父子关系。",
            source_type="official_web",
            searched_at="2026-07-18T00:00:00+00:00",
            official=True,
            imported=False,
            source_id=0,
            page_number=None,
            heading_path=[],
        )]

    async def fake_chat(self, messages, **kwargs):
        content = json.dumps({"questions": [{
            "stem": "在顺序存储的完全二叉树中，编号为 i 的结点左孩子编号通常是？",
            "options": ["2i", "2i+1", "i/2", "i-1"],
            "answer": "A",
            "option_analysis": {
                "A": "按从 1 开始的层序编号，左孩子为 2i。",
                "B": "2i+1 是右孩子编号。",
                "C": "向下取整的 i/2 对应父结点编号。",
                "D": "i-1 只是相邻编号，不表示亲子关系。",
            },
            "summary": "考查完全二叉树的顺序存储编号关系。",
            "difficulty": 0.5,
            "confidence": 0.94,
            "source_index": 0,
            "extraction_mode": "generated_from_source",
        }]}, ensure_ascii=False)
        return AIResponse(content=content, provider="deepseek", model="deepseek-v4-flash", confidence=0.94)

    monkeypatch.setattr(question_discovery.SoSearchProvider, "search", fake_search)
    monkeypatch.setattr(question_discovery.DeepSeekProvider, "chat", fake_chat)

    with TestClient(app) as client:
        response = client.post("/api/v1/questions/search-online", headers=HEADERS, json={
            "course_id": 1,
            "count": 1,
            "difficulty": 0.5,
            "api_key": "sk-test-key",
            "model": "deepseek-v4-flash",
        })
        assert response.status_code == 200
        body = response.json()
        assert body["knowledge_point"]["mastery"] >= 0
        assert body["searched_source_count"] == 1
        candidate = body["candidates"][0]
        assert candidate["answer"] == "A"
        assert set(candidate["option_analysis"]) == {"A", "B", "C", "D"}
        assert candidate["source"]["official"] is True

        imported = client.post(
            f"/api/v1/questions/candidates/{candidate['id']}/import",
            headers=HEADERS,
        )
        assert imported.status_code == 200
        question = imported.json()
        assert question["verification_status"] == "verified"
        assert question["source"]["url"].startswith("https://cs.example.edu.cn/")

        session = client.post("/api/v1/practice-sessions", headers=HEADERS, json={
            "question_ids": [question["id"]],
        }).json()
        practice = client.get(
            f"/api/v1/practice-sessions/{session['id']}",
            headers=HEADERS,
        ).json()
        practice_question = practice["questions"][0]
        assert "answer" not in practice_question
        assert "explanation" not in practice_question
        assert all("正确" not in option for option in practice_question["options"])

        empty = client.post(
            f"/api/v1/practice-sessions/{session['id']}/answer",
            headers=HEADERS,
            json={"question_id": question["id"], "answer": ""},
        )
        assert empty.status_code == 422
