import json
import os

os.environ.setdefault("YANTU_API_TOKEN", "test-token")

from fastapi.testclient import TestClient

from app.ai.base import AIResponse
from app.main import app
from app.services import code_review


HEADERS = {"x-session-token": "test-token"}


def test_deepseek_code_review_persists_and_creates_remediation(monkeypatch) -> None:
    async def fake_chat(self, messages, **kwargs):
        return AIResponse(
            content=json.dumps({
                "summary": "代码可以运行，但没有按目标排序。",
                "inferred_goal": "读取整数并按输入顺序输出",
                "correctness": "incorrect",
                "goal_match_score": 20,
                "execution_analysis": "程序成功退出，输出顺序与输入相同。",
                "efficiency_assessment": "单次线性扫描，执行效率良好，但未完成排序目标。",
                "time_complexity": "O(n)",
                "space_complexity": "O(n)",
                "bottlenecks": ["缺少排序步骤"],
                "optimizations": ["在输出前调用排序算法"],
                "errors": [{
                    "issue": "未排序",
                    "location": "输出语句之前",
                    "guidance": "先对 values 排序，再输出结果。",
                }],
                "knowledge_point_ids": [1],
                "knowledge_points": ["排序与查找"],
                "suggested_code": "values.sort()",
            }, ensure_ascii=False),
            provider="deepseek",
            model="deepseek-v4-flash",
        )

    monkeypatch.setattr(code_review.DeepSeekProvider, "chat", fake_chat)
    with TestClient(app) as client:
        response = client.post("/api/v1/code/analyze", headers=HEADERS, json={
            "language": "python",
            "source": "import sys\nvalues=list(map(int,sys.stdin.read().split()))\nprint(*values)\n",
            "goal": "将输入整数升序输出",
            "stdin": "3 1 2",
            "api_key": "sk-test-key",
            "model": "deepseek-v4-flash",
        })
        assert response.status_code == 200
        body = response.json()
        assert body["provider"] == "deepseek"
        assert body["execution"]["status"] == "success"
        assert body["analysis"]["correctness"] == "incorrect"
        assert body["analysis"]["inferred_goal"] == "读取整数并按输入顺序输出"
        assert "执行效率" in body["analysis"]["efficiency_assessment"]
        assert body["analysis"]["errors"][0]["issue"] == "未排序"
        assert body["mastery_updates"]

        remediation = client.post(
            f"/api/v1/code/submissions/{body['submission_id']}/remediation-task",
            headers=HEADERS,
        )
        assert remediation.status_code == 200
        assert remediation.json()["status"] == "created"
