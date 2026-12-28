from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.factory import create_provider
from app.core.config import get_settings
from app.models import AppSetting, Question
from app.services.agent_trace import AgentTraceRecorder


def _setting(db: Session, key: str, fallback: object = "") -> object:
    value = db.scalar(select(AppSetting.value_json).where(AppSetting.key == key))
    return fallback if value is None else value


def _provider_config(db: Session) -> dict[str, str]:
    settings = get_settings()
    provider = str(_setting(db, "ai.provider", "deepseek"))
    if provider == "deepseek":
        return {
            "provider": provider,
            "api_key": settings.deepseek_api_key,
            "base_url": str(_setting(db, "deepseek.base_url", settings.deepseek_base_url)),
            "model": str(_setting(db, "deepseek.model", settings.deepseek_model)),
        }
    return {
        "provider": "xfyun_spark",
        "api_key": settings.xfyun_spark_api_key,
        "base_url": str(_setting(db, "xfyun_spark.base_url", settings.xfyun_spark_base_url)),
        "model": str(_setting(db, "xfyun_spark.model", settings.xfyun_spark_model)),
    }


def parse_grading_response(content: str) -> dict[str, Any]:
    candidate = content.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", candidate, re.DOTALL | re.IGNORECASE)
    if fenced:
        candidate = fenced.group(1)
    else:
        start, end = candidate.find("{"), candidate.rfind("}")
        if start >= 0 and end > start:
            candidate = candidate[start:end + 1]
    payload = json.loads(candidate)
    score = max(0.0, min(1.0, float(payload.get("score", 0))))
    verdict = str(payload.get("verdict", "partial"))
    if verdict not in {"excellent", "pass", "partial", "insufficient"}:
        verdict = "pass" if score >= .6 else "partial"
    matched = [str(item).strip()[:180] for item in payload.get("matched_points", []) if str(item).strip()][:8]
    missing = [str(item).strip()[:180] for item in payload.get("missing_points", []) if str(item).strip()][:8]
    feedback = str(payload.get("feedback", "")).strip()[:600]
    if not feedback:
        feedback = "作答已完成要点评分。" if score >= .6 else "建议对照参考答案补充关键步骤和结论。"
    return {
        "score": round(score, 4),
        "verdict": verdict,
        "matched_points": matched,
        "missing_points": missing,
        "feedback": feedback,
    }


async def grade_short_answer(db: Session, question: Question, user_answer: str) -> dict[str, Any]:
    config = _provider_config(db)
    if not config["api_key"]:
        raise ValueError("当前主 Agent 凭据不可用，请重新启动客户端后再提交")
    recorder = AgentTraceRecorder(
        db,
        task_type="short_answer_grading",
        provider=config["provider"],
        model=config["model"],
        input_summary=f"评价简答题 #{question.id} 的作答完整性与正确性",
    )
    recorder.step(
        "AnswerRubricAgent",
        "已读取题目、标准答案和评分要点，建立本题评分量表。",
        tools=[{"tool": "question_bank_lookup", "question_id": question.id, "source_year": question.source_year}],
    )
    provider = create_provider(**config)
    messages = [
        {
            "role": "system",
            "content": (
                "你是408考研简答题评分Agent。根据题目、标准答案和评分要点评价用户作答。"
                "允许同义表述和不同但正确的方法，不要求逐字一致；不得因表达风格扣分。"
                "只输出一个JSON对象，不输出推理过程或Markdown。字段必须为："
                "score(0到1)、verdict(excellent/pass/partial/insufficient)、"
                "matched_points(字符串数组)、missing_points(字符串数组)、feedback(简洁改进建议)。"
            ),
        },
        {
            "role": "user",
            "content": (
                f"题目：{question.stem}\n"
                f"标准答案：{question.answer_json}\n"
                f"评分要点：{question.explanation}\n"
                f"用户作答：{user_answer.strip()}"
            ),
        },
    ]
    try:
        response = await provider.chat(messages, temperature=0, max_tokens=900, timeout=45)
        result = parse_grading_response(response.content)
        recorder.step(
            "AnswerEvaluationAgent",
            f"评分完成：{round(result['score'] * 100)} 分；命中 {len(result['matched_points'])} 个要点，缺失 {len(result['missing_points'])} 个要点。",
            tools=[{"tool": "agent_semantic_grading", "threshold": .6, "verdict": result["verdict"]}],
        )
        result["agent_run_id"] = recorder.complete(
            f"简答题 #{question.id} 评分 {round(result['score'] * 100)} 分：{result['feedback']}",
            provider=response.provider,
            model=response.model,
        )
        result["provider"] = response.provider
        result["model"] = response.model
        return result
    except Exception as error:
        recorder.fail(error, "简答评分未完成，未写入学习结果")
        raise
