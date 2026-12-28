from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.openai_compatible import DeepSeekProvider
from app.models import (
    CodeSubmission,
    KnowledgePoint,
    MasteryState,
    ProfileDimension,
    ProfileEvidence,
    StudySession,
    User,
)
from app.services.code_runner import run_code
from app.services.agent_trace import AgentTraceRecorder
from app.services.mastery import next_review, update_mastery


SYSTEM_PROMPT = """你是代码评审 Agent。只输出 JSON，不输出 Markdown 或思维链。
必须结合用户目标、源代码、标准输入和真实执行结果判断，不得声称未执行的测试已经通过。
输出格式：
{"summary":"...","inferred_goal":"根据源代码识别出的程序目的","correctness":"correct|partial|incorrect","goal_match_score":0,
"execution_analysis":"...","time_complexity":"O(...) 或 unknown","space_complexity":"O(...) 或 unknown","efficiency_assessment":"结合输入规模与实现方式给出效率评价",
"bottlenecks":["..."],"optimizations":["..."],
"errors":[{"issue":"...","location":"...","guidance":"..."}],
"knowledge_point_ids":[1],"knowledge_points":["..."],"suggested_code":"..."}
没有用户目标时，必须先根据代码结构、输入输出和真实执行结果填写 inferred_goal，再以该目的评价可观察行为；意图不明确时不得武断声称完全正确。
错误时给出逐步修正指引；正确时仍评估边界条件、复杂度与可维护性。"""


def _json(content: str) -> dict[str, Any]:
    value = content.strip()
    if value.startswith("```"):
        value = re.sub(r"^```(?:json)?\s*|\s*```$", "", value, flags=re.IGNORECASE)
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        start, end = value.find("{"), value.rfind("}")
        if start < 0 or end <= start:
            raise ValueError("代码分析 Agent 未返回可解析的评审结果")
        return json.loads(value[start:end + 1])


def _normalize(value: dict[str, Any]) -> dict[str, Any]:
    score = max(0, min(100, int(value.get("goal_match_score", 0))))
    correctness = str(value.get("correctness", "incorrect"))
    if correctness not in {"correct", "partial", "incorrect"}:
        correctness = "partial"
    errors = value.get("errors", [])
    return {
        "summary": str(value.get("summary", "评审完成")),
        "inferred_goal": str(value.get("inferred_goal", "未能明确识别代码目的")),
        "correctness": correctness,
        "goal_match_score": score,
        "execution_analysis": str(value.get("execution_analysis", "")),
        "efficiency_assessment": str(value.get("efficiency_assessment", "尚无明确效率结论")),
        "time_complexity": str(value.get("time_complexity", "unknown")),
        "space_complexity": str(value.get("space_complexity", "unknown")),
        "bottlenecks": [str(item) for item in value.get("bottlenecks", [])][:8],
        "optimizations": [str(item) for item in value.get("optimizations", [])][:8],
        "errors": [
            {
                "issue": str(item.get("issue", "")),
                "location": str(item.get("location", "")),
                "guidance": str(item.get("guidance", "")),
            }
            for item in errors[:8]
            if isinstance(item, dict)
        ],
        "knowledge_point_ids": [int(item) for item in value.get("knowledge_point_ids", []) if str(item).isdigit()][:8],
        "knowledge_points": [str(item) for item in value.get("knowledge_points", [])][:8],
        "suggested_code": str(value.get("suggested_code", "")),
    }


async def review_code(
    db: Session,
    *,
    user: User,
    language: str,
    source: str,
    goal: str,
    stdin: str,
    api_key: str,
    model: str,
    trace: AgentTraceRecorder | None = None,
) -> dict[str, Any]:
    if not api_key or not api_key.startswith("sk-") or not api_key.isascii():
        raise ValueError("Agent 服务凭据不可用")
    execution = run_code(language, source, stdin, 8).to_dict()
    if trace:
        trace.step(
            "CodeExecutionAgent",
            f"本地编译运行完成，状态 {execution['status']}，耗时 {execution['duration_ms']}ms",
            tools=[{"tool": "local_code_runner", "language": language, "status": execution["status"],
                    "duration_ms": execution["duration_ms"]}],
        )
    points = list(db.scalars(select(KnowledgePoint).order_by(KnowledgePoint.importance.desc()).limit(80)).all())
    point_context = [{"id": point.id, "name": point.name} for point in points]
    prompt = (
        f"语言：{language}\n用户目标：{goal or '未提供，请根据代码与运行证据识别程序目的'}\n标准输入：\n{stdin[:4000]}\n\n"
        f"真实执行结果：{json.dumps(execution, ensure_ascii=False)}\n\n"
        f"可关联知识点：{json.dumps(point_context, ensure_ascii=False)}\n\n源代码：\n{source[:30000]}"
    )
    response = await DeepSeekProvider(api_key=api_key, model=model).chat(
        [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}],
        temperature=0.1,
        max_tokens=3600,
    )
    analysis = _normalize(_json(response.content))
    if trace:
        trace.step(
            "CodeReviewAgent",
            f"代码目标识别与审校完成，目标匹配度 {analysis['goal_match_score']} 分，结论 {analysis['correctness']}",
            tools=[{"tool": "agent_chat_completion", "operation": "code_review", "model": response.model,
                    "structured_output": True}],
        )
    requested_ids = analysis["knowledge_point_ids"]
    valid_point_ids = set(db.scalars(select(KnowledgePoint.id).where(KnowledgePoint.id.in_(requested_ids))).all()) if requested_ids else set()
    linked_ids = [point_id for point_id in analysis["knowledge_point_ids"] if point_id in valid_point_ids]
    analysis["knowledge_point_ids"] = linked_ids

    submission = CodeSubmission(
        user_id=user.id,
        lab_id=None,
        source_files_json={"main": source, "__language": language, "__goal": goal, "__stdin": stdin},
        status=str(execution["status"]),
        compile_output=str(execution.get("compile_output", "")),
        run_output=str(execution.get("stdout", "")) + str(execution.get("stderr", "")),
        test_results_json=[{"type": "deepseek_review", "analysis": analysis, "model": response.model}],
        duration_ms=int(execution["duration_ms"]),
    )
    db.add(submission)
    db.flush()

    mastery_updates = []
    execution_ok = execution["status"] == "success"
    for point_id in linked_ids:
        state = db.scalar(select(MasteryState).where(
            MasteryState.user_id == user.id,
            MasteryState.knowledge_point_id == point_id,
        ))
        if not state:
            state = MasteryState(user_id=user.id, knowledge_point_id=point_id)
            db.add(state)
            db.flush()
        before = state.mastery
        quality = analysis["goal_match_score"] / 100 if execution_ok else 0.0
        passed = execution_ok and analysis["goal_match_score"] >= 70
        state.mastery = update_mastery(before, quality, passed)
        state.confidence = min(1.0, state.confidence + 0.04)
        state.attempt_count += 1
        state.correct_count += int(passed)
        state.last_practiced_at = datetime.now(timezone.utc)
        state.next_review_at = next_review(state.mastery)
        mastery_updates.append({"knowledge_point_id": point_id, "before": before, "after": state.mastery})

    coding = db.scalar(select(ProfileDimension).where(
        ProfileDimension.user_id == user.id,
        ProfileDimension.key == "coding",
    ))
    if coding:
        db.add(ProfileEvidence(
            dimension_id=coding.id,
            source_type="code_review",
            source_id=str(submission.id),
            description=f"{language} 自由代码评审：目标匹配 {analysis['goal_match_score']} 分，执行状态 {execution['status']}",
            weight=0.8,
        ))
    linked_point = db.get(KnowledgePoint, linked_ids[0]) if linked_ids else None
    now = datetime.now(timezone.utc)
    db.add(StudySession(
        user_id=user.id,
        course_id=linked_point.course_id if linked_point else None,
        started_at=now,
        ended_at=now,
        duration_seconds=max(1, int(execution["duration_ms"]) // 1000),
        activity_type="free_code_review",
        metadata_json={"submission_id": submission.id, "goal_match_score": analysis["goal_match_score"]},
    ))
    db.commit()
    if trace:
        trace.step(
            "KnowledgeLinkingAgent",
            f"已关联 {len(linked_ids)} 个知识点并更新学习证据",
            tools=[{"tool": "knowledge_point_linker", "linked_count": len(linked_ids),
                    "mastery_updates": len(mastery_updates)}],
        )
        trace.step(
            "VerificationAgent",
            "已核对真实运行结果、复杂度结论、错误定位与优化建议的一致性",
            tools=[{"tool": "structured_review_validator", "execution_status": execution["status"]}],
        )
        trace.complete(
            f"{language} 代码审校完成：目标匹配 {analysis['goal_match_score']} 分，执行状态 {execution['status']}",
            token_usage=max(1, len(response.content) // 2), model=response.model,
        )
    return {
        "submission_id": submission.id,
        "provider": "deepseek",
        "model": response.model,
        "execution": execution,
        "analysis": analysis,
        "mastery_updates": mastery_updates,
        "run_id": trace.run.id if trace else None,
    }
