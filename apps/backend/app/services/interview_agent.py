import json
import re
from typing import Any

from app.ai.openai_compatible import DeepSeekProvider


SCORE_DIMENSIONS = (
    "表达清晰度",
    "结构",
    "专业准确度",
    "证据",
    "深度",
    "反应速度",
    "术语使用",
    "风险表述",
)


def _provider(api_key: str, model: str) -> DeepSeekProvider:
    if not api_key:
        raise ValueError("Agent 服务凭据不可用")
    return DeepSeekProvider(api_key=api_key, model=model)


def _context(mode: str, target_major: str, target_regions: list[str]) -> str:
    regions = "、".join(target_regions) or "未指定地区"
    return f"面试类型：{mode}；目标专业：{target_major or '未指定专业'}；目标地区：{regions}。"


def _question_system(mode: str) -> str:
    mode_instruction = (
        "当前是英语口语环节，请先生成中文问题底稿，问题应适合口头英文作答，兼顾表达能力与复试场景，"
        if mode == "英语口语"
        else "使用简体中文，"
    )
    return (
        "你是中国硕士研究生复试的严谨面试官。"
        f"{mode_instruction}每次只提出一个问题，不给答案，不评价考生，不使用标题或列表。"
        "问题应具体、自然，能够根据考生上一轮回答继续追问；专业题重视原理、边界和应用，"
        "项目题重视个人贡献、技术取舍、证据和复盘。"
    )


def _clean_question(content: str) -> str:
    value = content.strip().strip("`\"' ")
    for prefix in ("问题：", "追问：", "Question:"):
        if value.startswith(prefix):
            value = value[len(prefix):].strip()
    if not value:
        raise ValueError("复试模拟 Agent 未生成面试问题")
    return value[:1000]


async def _translate_question(provider: DeepSeekProvider, question_zh: str) -> tuple[str, str]:
    instructions = (
        "You are a graduate interview question translation agent. Translate the Chinese question into natural English. "
        "Preserve all technical terms and scope. Do not answer or explain the question. Output the English question only, with no Chinese text.",
        "Translate the supplied Chinese interview question into English now. STRICT OUTPUT RULE: return one English question only. "
        "Do not repeat the Chinese source, add labels, explanations, or an answer.",
    )
    last_model = getattr(provider, "model", "unknown")
    for instruction in instructions:
        response = await provider.chat(
            [
                {"role": "system", "content": instruction},
                {"role": "user", "content": f"Chinese source question:\n{question_zh}"},
            ],
            temperature=.05,
            max_tokens=360,
        )
        last_model = response.model
        translated = _clean_question(response.content)
        if _is_english_question(translated):
            return translated, response.model
    raise ValueError(f"复试模拟 Agent 未生成有效英文问题（模型：{last_model}）")


def _is_english_question(content: str) -> bool:
    english_letters = len(re.findall(r"[A-Za-z]", content))
    chinese_characters = len(re.findall(r"[\u4e00-\u9fff]", content))
    return english_letters >= 12 and chinese_characters == 0


def _is_chinese_question(content: str) -> bool:
    return len(re.findall(r"[\u4e00-\u9fff]", content)) >= 4


async def _ensure_chinese_draft(
    provider: DeepSeekProvider,
    question_zh: str,
    messages: list[dict[str, str]],
) -> tuple[str, str]:
    if _is_chinese_question(question_zh):
        return question_zh, getattr(provider, "model", "unknown")
    response = await provider.chat(
        [
            *messages,
            {
                "role": "system",
                "content": "语言校验未通过。必须只用简体中文重新生成同一类型的面试问题底稿，可以保留必要的英文技术缩写，不得输出英文整句。",
            },
            {"role": "user", "content": "请重新输出一个中文问题底稿，只输出问题正文。"},
        ],
        temperature=.1,
        max_tokens=320,
    )
    corrected = _clean_question(response.content)
    if not _is_chinese_question(corrected):
        raise ValueError(f"复试模拟 Agent 未生成有效中文问题底稿（模型：{response.model}）")
    return corrected, response.model


def _question_payload(question_zh: str, question_en: str = "") -> dict[str, str]:
    return {
        "content": question_en or question_zh,
        "content_zh": question_zh,
        "content_en": question_en,
    }


def _transcript_messages(transcript: list[dict[str, Any]], mode: str) -> list[dict[str, str]]:
    messages: list[dict[str, str]] = []
    for item in transcript[-12:]:
        role = str(item.get("role", "user"))
        content = str(item.get("content", "")).strip()
        if mode == "英语口语" and role == "assistant" and item.get("content_zh"):
            content = f"中文问题底稿：{item['content_zh']}\n英文提问：{item.get('content_en') or content}"
        if content:
            messages.append({"role": role, "content": content})
    return messages


async def opening_question(
    *, api_key: str, model: str, mode: str, target_major: str, target_regions: list[str]
) -> tuple[dict[str, str], str]:
    provider = _provider(api_key, model)
    messages = [
        {"role": "system", "content": _question_system(mode)},
        {
            "role": "user",
            "content": f"{_context(mode, target_major, target_regions)}请给出本轮模拟复试的第一个问题。",
        },
    ]
    response = await provider.chat(
        messages,
        temperature=.45,
        max_tokens=320,
    )
    question_zh = _clean_question(response.content)
    if mode == "英语口语":
        question_zh, _ = await _ensure_chinese_draft(provider, question_zh, messages)
        question_en, translated_model = await _translate_question(provider, question_zh)
        return _question_payload(question_zh, question_en), translated_model
    return _question_payload(question_zh), response.model


async def follow_up_question(
    *, api_key: str, model: str, mode: str, target_major: str,
    target_regions: list[str], transcript: list[dict[str, Any]],
) -> tuple[dict[str, str], str]:
    provider = _provider(api_key, model)
    messages = [
        {"role": "system", "content": _question_system(mode)},
        {
            "role": "system",
            "content": f"{_context(mode, target_major, target_regions)}根据回答追问薄弱处、证据或边界，只输出下一题。",
        },
        *_transcript_messages(transcript, mode),
    ]
    response = await provider.chat(messages, temperature=.4, max_tokens=360)
    question_zh = _clean_question(response.content)
    if mode == "英语口语":
        question_zh, _ = await _ensure_chinese_draft(provider, question_zh, messages)
        question_en, translated_model = await _translate_question(provider, question_zh)
        return _question_payload(question_zh, question_en), translated_model
    return _question_payload(question_zh), response.model


def _extract_json(content: str) -> dict[str, Any]:
    start, end = content.find("{"), content.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("复试模拟 Agent 未返回可解析的复试报告")
    value = json.loads(content[start:end + 1])
    if not isinstance(value, dict):
        raise ValueError("复试模拟 Agent 返回的报告格式无效")
    return value


async def interview_report(
    *, api_key: str, model: str, mode: str, target_major: str,
    target_regions: list[str], transcript: list[dict[str, str]],
) -> dict[str, Any]:
    schema = {
        "summary": "80字以内总体评价",
        "scores": {dimension: 0 for dimension in SCORE_DIMENSIONS},
        "strengths": ["具体优势"],
        "improvements": ["可执行改进建议"],
    }
    response = await _provider(api_key, model).chat(
        [
            {
                "role": "system",
                "content": (
                    "你是硕士研究生复试评审专家。基于完整问答独立评分，不能因回答长而加分。"
                    "分数为0到100整数，证据不足必须扣分。只输出合法 JSON，不使用 Markdown。"
                ),
            },
            {
                "role": "user",
                "content": (
                    f"{_context(mode, target_major, target_regions)}\n"
                    f"问答记录：{json.dumps(transcript, ensure_ascii=False)}\n"
                    f"严格返回此结构：{json.dumps(schema, ensure_ascii=False)}"
                ),
            },
        ],
        temperature=.15,
        max_tokens=1800,
    )
    data = _extract_json(response.content)
    raw_scores = data.get("scores") if isinstance(data.get("scores"), dict) else {}
    scores = {
        dimension: max(0, min(100, int(round(float(raw_scores.get(dimension, 0))))))
        for dimension in SCORE_DIMENSIONS
    }
    strengths = [str(item).strip() for item in data.get("strengths", []) if str(item).strip()][:6]
    improvements = [str(item).strip() for item in data.get("improvements", []) if str(item).strip()][:6]
    if not strengths or not improvements:
        raise ValueError("复试模拟 Agent 报告缺少优势或改进建议")
    return {
        "summary": str(data.get("summary", "")).strip()[:500],
        "scores": scores,
        "strengths": strengths,
        "improvements": improvements,
        "provider": "deepseek",
        "model": response.model,
    }
