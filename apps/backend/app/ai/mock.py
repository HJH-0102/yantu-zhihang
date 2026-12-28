import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from app.ai.base import AIProvider, AIResponse


class MockAIProvider(AIProvider):
    name = "mock"
    model = "yantu-mock-v1"

    def _content(self, prompt: str, task_type: str) -> str:
        lower = prompt.lower()
        if task_type == "school_recommendation":
            return "确定性评分显示：优先比较考试科目、分数差、招生稳定性和数据完整度。请同时核对院校官方最新通知。"
        if task_type == "plan":
            return "三阶段计划建议：基础阶段梳理前置知识，强化阶段集中薄弱高频考点，冲刺阶段使用模拟卷与错题复测。总时长保留 15% 缓冲。"
        if task_type == "question_generation":
            return json.dumps({"stem":"快速排序平均复杂度是？","answer":"O(n log n)","status":"pending_review"},ensure_ascii=False)
        if task_type == "error_diagnosis":
            return "根因更接近概念适用条件不清。先复述定义，再做 3 道同类题并安排延迟复测。"
        if task_type == "document_extraction":
            return json.dumps({"document_type":"讲义","fields":[],"requires_confirmation":True},ensure_ascii=False)
        if task_type == "interview":
            return "请用两分钟介绍一个你负责过的技术项目，并说明关键取舍。"
        if task_type == "code_analysis":
            return "先检查循环终止条件和递归边界，再用空输入、单元素与逆序输入验证。"
        if "快速排序" in prompt or "quicksort" in lower:
            return "快速排序先通过划分确定枢轴位置，再递归处理左右区间。实现时重点检查指针移动与递归边界。"
        if "择校" in prompt:
            return "择校建议应基于年份、来源和确定性评分。当前本地参考数据可用于比较适配度与风险，但不能替代官方信息。"
        return "我已结合当前页面上下文和本地数据整理建议。若本地资料不足，我会明确标记通用解释而不编造事实。"

    async def chat(self, messages: list[dict[str, str]], **kwargs: Any) -> AIResponse:
        prompt = messages[-1]["content"] if messages else ""
        task_type = str(kwargs.get("task_type", "chat"))
        return AIResponse(content=self._content(prompt, task_type), provider=self.name, model=self.model,
                          confidence=.82, metadata={"generated": True, "deterministic": True})

    async def stream(self, messages: list[dict[str, str]], **kwargs: Any) -> AsyncIterator[str]:
        response = await self.chat(messages, **kwargs)
        for index in range(0, len(response.content), 8):
            await asyncio.sleep(.01)
            yield response.content[index:index+8]

    async def test_connection(self) -> dict[str, Any]:
        return {"status":"success","provider":self.name,"model":self.model,"latency_ms":0,"message":"Mock AI 离线可用"}
