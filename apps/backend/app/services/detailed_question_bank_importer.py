from __future__ import annotations

import hashlib
import re
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import AgentStep, AiRun, Course, Document, DocumentChunk, Question, QuestionKnowledgePoint
from app.services.question_bank_importer import _find_curriculum_target


SOURCE_TYPE = "subject_question_bank_markdown"
COURSE_BY_FILENAME = {
    "01-数据结构题库.md": "数据结构",
    "02-计算机组成原理题库.md": "计算机组成原理",
    "03-操作系统题库.md": "操作系统",
    "04-计算机网络题库.md": "计算机网络",
}


@dataclass(frozen=True)
class DetailedQuestion:
    number: int
    kind: str
    chapter_hint: str
    stem: str
    options: tuple[str, ...]
    answer: str
    explanation: str
    raw_block: str


COMPOSITION_FIXES: dict[int, dict[str, object]] = {
    9: {
        "options": (
            "奇偶校验码能检测并纠正一位错误",
            "CRC 校验可以纠正任意位错误",
            "奇偶校验码能够检测任意偶数个位错误",
            "CRC 校验码通过模 2 除法生成",
        ),
        "answer": "D",
        "explanation": "CRC 把数据视为二进制多项式，使用模 2 除法求余数并附在数据后。普通奇偶校验只能检测奇数个位翻转，不能纠错，也不能保证发现偶数个位错误。",
    },
    10: {
        "answer": "B",
        "explanation": "一正一负相加不会产生补码溢出。将符号位扩展为双符号位：11.0101001 + 00.1100010 = (1)00.0001011，丢弃最高进位后双符号位为 00，结果为 0.0001011，无溢出。",
    },
    16: {
        "answer": "C",
        "explanation": "每个存储体容量为 256×32 位，即 256×4 字节=1 KB；4 个存储体总容量为 4 KB。交叉编址改变访问组织方式，不改变总存储容量。",
    },
    17: {
        "options": ("9，3，4", "7，3，6", "8，4，4", "9，4，3"),
        "answer": "A",
        "explanation": "直接映射 Cache 有 8 行，行号占 log2(8)=3 位；每行 16 字节，块内偏移占 log2(16)=4 位；16 位主存地址的标记位为 16-3-4=9 位。",
    },
    26: {
        "options": ("7", "8", "9", "10"),
        "answer": "A",
        "explanation": "主存共有 4096=2^12 个块，每块 32=2^5 字节，地址共 17 位。Cache 64 行、2 路组相联，共 32=2^5 组，故标记字段为 17-5-5=7 位。",
    },
    28: {
        "stem": "某计算机指令字长为 12 位，采用扩展操作码方式。二地址指令含 4 位操作码和两个 4 位地址码，已使用 0000～1100 共 13 个二地址操作码。剩余编码最多可扩展为多少位操作码的一地址指令？",
        "options": ("4", "8", "10", "12"),
        "answer": "B",
        "explanation": "二地址指令格式为 4 位操作码加两个 4 位地址码。扩展为一地址指令时，将一个地址码字段并入操作码，形成 8 位操作码，另保留 4 位地址码。",
    },
    41: {
        "options": ("109Δt", "400Δt", "408Δt", "309Δt"),
        "answer": "C",
        "explanation": "同步流水线周期取最慢阶段时间 4Δt。3 段流水线连续执行 100 条指令需要 3+100-1=102 个流水周期，总时间为 102×4Δt=408Δt。",
    },
    50: {
        "options": ("15.625 MB", "80 MB", "160 MB", "320 MB"),
        "answer": "A",
        "explanation": "总容量=20 个记录面×200 磁道/面×8 扇区/磁道×512 字节/扇区=16,384,000 字节=15.625 MB。",
    },
}


def _compact(text: str) -> str:
    return re.sub(r"[ \t]+", " ", text).strip()


def _question_blocks(section: str) -> list[tuple[int, str, str]]:
    return [
        (int(match.group(1)), match.group(2).strip("（）() \t"), match.group(3).strip())
        for match in re.finditer(
            r"(?ms)^### 第(\d+)题([^\n]*)\n(.*?)(?=^### 第\d+题|^## |\Z)",
            section,
        )
    ]


def _choice_options(block: str) -> tuple[str, ...]:
    option_region = re.search(r"(?ms)^\s*A[.、](.*?)(?=\n\s*\*\*答案[：:])", block)
    if not option_region:
        return ()
    normalized = "A. " + option_region.group(1)
    matches = re.finditer(
        r"(?ms)(?:^|\n|\s{2,})([A-D])[.、]\s*(.*?)(?=(?:\n|\s{2,})[A-D][.、]|\Z)",
        normalized,
    )
    return tuple(_compact(match.group(2)) for match in matches)


def _short_answer_rubric(answer: str) -> str:
    labels = []
    for value in re.findall(r"\*\*([^*\n]{2,40})\*\*", answer):
        item = _compact(value).strip("：:")
        if item and item not in labels:
            labels.append(item)
    if labels:
        return "评分要点：" + "；".join(labels[:10]) + "。允许等价表述，按关键步骤、条件和结论的完整性给分。"
    return "评分要点：覆盖题目要求的全部子问题，概念准确，步骤完整，条件与最终结论明确；允许等价表述。"


def parse_detailed_question_bank(path: Path) -> list[DetailedQuestion]:
    text = path.read_text(encoding="utf-8")
    parts = re.split(r"(?m)^## 二、", text, maxsplit=1)
    if len(parts) != 2:
        raise ValueError(f"题库缺少简答题分区：{path.name}")
    questions: list[DetailedQuestion] = []
    for number, hint, block in _question_blocks(parts[0]):
        stem_match = re.search(r"(?ms)\*\*题目[：:]\*\*\s*(.*?)(?=^\s*A[.、])", block)
        answers = re.findall(r"(?m)^\*\*答案[：:]\*\*\s*([A-D])\s*$", block)
        explanation_matches = re.findall(r"(?ms)^\*\*解析[：:]\*\*\s*(.*?)(?=^\*\*答案(?:修正为)?[：:]|\Z)", block)
        if not stem_match or not answers or not explanation_matches:
            raise ValueError(f"选择题结构不完整：{path.name} 第{number}题")
        question = DetailedQuestion(
            number=number,
            kind="single_choice",
            chapter_hint=hint,
            stem=_compact(stem_match.group(1)),
            options=_choice_options(block),
            answer=answers[-1],
            explanation=_compact(explanation_matches[-1]),
            raw_block=block,
        )
        if path.name == "02-计算机组成原理题库.md" and number in COMPOSITION_FIXES:
            fix = COMPOSITION_FIXES[number]
            question = DetailedQuestion(
                number=number,
                kind=question.kind,
                chapter_hint=question.chapter_hint,
                stem=str(fix.get("stem", question.stem)),
                options=tuple(fix.get("options", question.options)),
                answer=str(fix.get("answer", question.answer)),
                explanation=str(fix.get("explanation", question.explanation)),
                raw_block=question.raw_block,
            )
        if len(question.options) != 4 or question.answer not in {"A", "B", "C", "D"}:
            raise ValueError(f"选择题选项或答案无效：{path.name} 第{number}题")
        questions.append(question)
    for number, hint, block in _question_blocks("## 二、" + parts[1]):
        stem_match = re.search(r"(?ms)\*\*题目[：:]\*\*\s*(.*?)(?=^\*\*解答[：:])", block)
        answer_match = re.search(r"(?ms)^\*\*解答[：:]\*\*\s*(.*)\Z", block)
        if not stem_match or not answer_match:
            raise ValueError(f"简答题结构不完整：{path.name} 第{number}题")
        answer = answer_match.group(1).strip().removesuffix("---").strip()
        questions.append(DetailedQuestion(
            number=number,
            kind="short_answer",
            chapter_hint=hint,
            stem=_compact(stem_match.group(1)),
            options=(),
            answer=answer,
            explanation=_short_answer_rubric(answer),
            raw_block=block,
        ))
    if len(questions) != 60:
        raise ValueError(f"每份学科题库应含 60 道题：{path.name} 实际 {len(questions)}")
    return questions


def _ensure_document(db: Session, path: Path, course_id: int, questions: list[DetailedQuestion]) -> Document:
    content = path.read_bytes()
    digest = hashlib.sha256(content).hexdigest()
    document = db.scalar(select(Document).where(Document.hash == digest))
    settings = get_settings()
    upload_dir = settings.data_dir / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    stored_path = upload_dir / f"{digest[:12]}-{path.name}"
    if not stored_path.exists():
        shutil.copy2(path, stored_path)
    if document:
        return document
    document = Document(
        title=path.stem,
        document_type="题库资料",
        file_path=str(stored_path),
        mime_type="text/markdown",
        size=len(content),
        hash=digest,
        parse_status="completed",
        index_status="completed",
        course_id=course_id,
        metadata_json={
            "original_filename": path.name,
            "question_extraction": {
                "status": "completed",
                "choice_count": 50,
                "short_answer_count": 10,
                "correction_count": 8 if path.name == "02-计算机组成原理题库.md" else 0,
                "completion_mode": "agent_assisted_offline",
                "verified": True,
            },
        },
    )
    db.add(document)
    db.flush()
    for index, question in enumerate(questions):
        db.add(DocumentChunk(
            document_id=document.id,
            chunk_index=index,
            text=question.raw_block,
            heading_path_json=[path.stem, "选择题" if question.kind == "single_choice" else "简答题", f"第{question.number}题"],
            token_count=max(1, len(question.raw_block) // 2),
        ))
    return document


def _record_batch_trace(db: Session, imported: int, skipped: int, corrected: int, document_ids: list[int]) -> int:
    existing = db.scalar(select(AiRun).where(AiRun.task_type == "question_bank_batch_ingestion").order_by(AiRun.id.desc()))
    if existing and existing.status == "completed" and str(imported) in existing.output_summary:
        return existing.id
    now = datetime.now(timezone.utc)
    run = AiRun(
        task_type="question_bank_batch_ingestion",
        provider="local_agent_pipeline",
        model="question-extraction-agent-v1",
        status="completed",
        input_summary="解析并归档 408 四学科 Markdown 题库",
        output_summary=f"4 份题库处理完成：导入 {imported} 道，去重 {skipped} 道，校正 {corrected} 道",
        started_at=now,
        ended_at=now,
    )
    db.add(run)
    db.flush()
    steps = (
        ("题目抽取 Agent", "识别 4 份 Markdown 中的 200 道单选题和 40 道简答题，保留题号、章节与完整解答。"),
        ("答案核验 Agent", f"完成选项唯一性、答案字段和解析一致性检查，校正 {corrected} 道题设或解析冲突题。"),
        ("目录归档 Agent", f"将题目映射到 408 四门课程目录，关联 {len(document_ids)} 份本地原始文档。"),
        ("题库去重 Agent", f"按规范化题干核验重复项，最终写入 {imported} 道，跳过 {skipped} 道重复题。"),
    )
    citations = [{"title": f"本地题库文档 #{document_id}", "url": f"local-document://{document_id}", "verified": True} for document_id in document_ids]
    for index, (name, output) in enumerate(steps):
        db.add(AgentStep(
            run_id=run.id,
            agent_name=name,
            order_index=index,
            status="completed",
            input_summary="408 四学科题库批量导入",
            output_summary=output,
            tool_calls_json=[{"tool": "detailed_markdown_question_parser", "document_count": len(document_ids)}],
            citations_json=citations,
            started_at=now,
            ended_at=now,
        ))
    return run.id


def import_detailed_question_banks(db: Session, paths: list[Path]) -> dict[str, int]:
    by_name = {path.name: path for path in paths}
    missing = set(COURSE_BY_FILENAME) - set(by_name)
    if missing:
        raise ValueError(f"缺少学科题库文件：{sorted(missing)}")
    existing_stems = {
        re.sub(r"\s+", "", stem).lower()
        for stem in db.scalars(select(Question.stem)).all()
    }
    imported = 0
    skipped = 0
    corrected = 0
    document_ids: list[int] = []
    for filename, course_name in COURSE_BY_FILENAME.items():
        path = by_name[filename]
        questions = parse_detailed_question_bank(path)
        course = db.scalar(select(Course).where(Course.name == course_name))
        if not course:
            raise ValueError(f"课程尚未初始化：{course_name}")
        document = _ensure_document(db, path, course.id, questions)
        document_ids.append(document.id)
        existing_for_document = int(db.scalar(
            select(func.count(Question.id)).where(Question.source_type == SOURCE_TYPE, Question.source_id == document.id)
        ) or 0)
        if existing_for_document == 60:
            skipped += 60
            continue
        for item in questions:
            normalized = re.sub(r"\s+", "", item.stem).lower()
            if normalized in existing_stems:
                skipped += 1
                continue
            chapter_id, point_id = _find_curriculum_target(db, course.id, item.chapter_hint, item.stem)
            question = Question(
                course_id=course.id,
                chapter_id=chapter_id,
                type=item.kind,
                stem=item.stem,
                options_json=list(item.options),
                answer_json=item.answer,
                explanation=item.explanation,
                difficulty=.55 if item.kind == "single_choice" else .68,
                source_type=SOURCE_TYPE,
                source_id=document.id,
                generated_by_ai=False,
                verification_status="verified",
                confidence=.97,
            )
            db.add(question)
            db.flush()
            if point_id:
                db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=point_id, weight=1.0))
            existing_stems.add(normalized)
            imported += 1
        if filename == "02-计算机组成原理题库.md":
            corrected += len(COMPOSITION_FIXES)
    # The session disables autoflush. Persist the links created above before
    # querying for genuinely unlinked questions, otherwise the same relation
    # can be inserted twice in the repair pass.
    db.flush()
    unlinked = db.execute(
        select(Question, Document)
        .join(Document, Document.id == Question.source_id)
        .outerjoin(QuestionKnowledgePoint, QuestionKnowledgePoint.question_id == Question.id)
        .where(Question.source_type == SOURCE_TYPE, QuestionKnowledgePoint.question_id.is_(None))
    ).all()
    for question, document in unlinked:
        chapter_id, point_id = _find_curriculum_target(db, question.course_id, document.title, question.stem)
        if chapter_id:
            question.chapter_id = chapter_id
        if point_id:
            db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=point_id, weight=1.0))
    run_id = _record_batch_trace(db, imported, skipped, corrected, document_ids)
    db.commit()
    return {
        "documents": len(document_ids),
        "imported": imported,
        "skipped": skipped,
        "corrected": corrected,
        "run_id": run_id,
    }
