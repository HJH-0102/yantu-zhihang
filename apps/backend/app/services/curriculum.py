"""408 curriculum import and compatibility helpers.

The runtime treats a course as a book, a top-level chapter as a unit and a
child chapter as a lesson.  This uses the existing ``parent_id`` column, so
older databases keep working without a destructive migration.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Chapter, Course, KnowledgePoint


COURSE_ORDER = ["数据结构", "计算机组成原理", "操作系统", "计算机网络"]
FALLBACK_UNITS: dict[str, list[tuple[str, list[str]]]] = {
    "计算机组成原理": [
        ("计算机系统概述", ["计算机系统的层次结构", "性能指标与定量分析", "数据的表示与运算"]),
        ("存储系统", ["存储器层次结构", "Cache 与主存映射", "虚拟存储器"]),
        ("指令系统", ["指令格式与寻址方式", "CISC 与 RISC", "程序的机器级表示"]),
        ("中央处理器", ["CPU 组成与控制器", "指令执行过程", "流水线技术"]),
        ("总线与输入输出", ["总线结构与仲裁", "I/O 方式", "中断与 DMA"]),
    ],
}


def _data_path() -> Path:
    if getattr(sys, "_MEIPASS", None):
        return Path(sys._MEIPASS) / "app" / "data" / "408目录整理_精确版.md"
    return Path(__file__).resolve().parents[1] / "data" / "408目录整理_精确版.md"


def _clean_title(value: str) -> str:
    value = re.sub(r"\s+", " ", value.strip())
    value = re.sub(r"\s*(本节试题精选|答案与解析)$", "", value).strip()
    return value


def parse_408_curriculum(path: Path | None = None) -> list[dict[str, Any]]:
    """Parse the supplied Markdown outline into book/unit/lesson records."""
    source = path or _data_path()
    parsed: dict[str, dict[str, Any]] = {
        name: {"name": name, "units": []} for name in COURSE_ORDER
    }
    current_course: dict[str, Any] | None = None
    current_unit: dict[str, Any] | None = None
    current_lesson: dict[str, Any] | None = None
    if source.exists():
        for raw in source.read_text(encoding="utf-8").splitlines():
            line = raw.rstrip()
            if line.startswith("## "):
                title = _clean_title(line[3:])
                current_course = parsed.get(title)
                current_unit = None
                current_lesson = None
                continue
            if current_course is None:
                continue
            if line.startswith("### "):
                current_unit = {"title": _clean_title(line[4:]), "lessons": []}
                current_course["units"].append(current_unit)
                current_lesson = None
                continue
            lesson_match = re.match(r"^-\s+(\d+\.\d+)\s+(.+)$", line)
            if lesson_match and current_unit is not None:
                current_lesson = {
                    "code": lesson_match.group(1),
                    "title": _clean_title(lesson_match.group(2)),
                    "details": [],
                }
                if current_lesson["title"] not in {"归纳总结", "思维拓展"}:
                    current_unit["lessons"].append(current_lesson)
                continue
            detail_match = re.match(r"^\s+-\s+(\d+\.\d+\.\d+)\s+(.+)$", line)
            if detail_match and current_lesson is not None:
                current_lesson["details"].append(
                    f"{detail_match.group(1)} {_clean_title(detail_match.group(2))}"
                )

    if not parsed["计算机组成原理"]["units"]:
        parsed["计算机组成原理"]["units"] = [
            {"title": unit, "lessons": [{"code": f"{idx}.1", "title": lesson, "details": []} for idx, lesson in enumerate(lessons, 1)]}
            for idx, (unit, lessons) in enumerate(FALLBACK_UNITS["计算机组成原理"], 1)
        ]
    for course in parsed.values():
        if not course["units"]:
            fallback = FALLBACK_UNITS.get(course["name"], [("基础概念", ["核心概念", "典型题型", "易错辨析"])])
            course["units"] = [
                {"title": unit, "lessons": [{"code": f"{idx}.1", "title": lesson, "details": []} for idx, lesson in enumerate(lessons, 1)]}
                for idx, (unit, lessons) in enumerate(fallback, 1)
            ]
    return [parsed[name] for name in COURSE_ORDER]


def ensure_408_curriculum(db: Session) -> list[Course]:
    """Create missing books, units, lessons and lesson knowledge points."""
    books = {course.name: course for course in db.scalars(select(Course)).all()}
    result: list[Course] = []
    for book in parse_408_curriculum():
        course = books.get(book["name"])
        if course is None:
            course = Course(
                name=book["name"], category="408", exam_subject_code="408",
                color="#5b8cff", icon="book-open",
            )
            db.add(course)
            db.flush()
            books[course.name] = course
        result.append(course)
        units = db.scalars(select(Chapter).where(Chapter.course_id == course.id, Chapter.parent_id.is_(None))).all()
        unit_by_title = {unit.title: unit for unit in units}
        for unit_index, unit_data in enumerate(book["units"]):
            unit = unit_by_title.get(unit_data["title"])
            if unit is None:
                unit = Chapter(course_id=course.id, title=unit_data["title"], order_index=unit_index)
                db.add(unit)
                db.flush()
                unit_by_title[unit.title] = unit
            lessons = db.scalars(select(Chapter).where(Chapter.parent_id == unit.id)).all()
            lesson_by_title = {lesson.title: lesson for lesson in lessons}
            for lesson_index, lesson_data in enumerate(unit_data["lessons"]):
                title = f"{lesson_data['code']} {lesson_data['title']}"
                lesson = lesson_by_title.get(title)
                if lesson is None:
                    lesson = Chapter(course_id=course.id, parent_id=unit.id, title=title, order_index=lesson_index)
                    db.add(lesson)
                    db.flush()
                point = db.scalar(select(KnowledgePoint).where(KnowledgePoint.chapter_id == lesson.id))
                if point is None:
                    details = "；".join(lesson_data.get("details", [])[:3])
                    point = KnowledgePoint(
                        course_id=course.id, chapter_id=lesson.id, name=title,
                        definition=details or f"{title}的核心定义、典型题型与易错边界。",
                        importance=0.72, difficulty=0.58, exam_frequency=0.68,
                        source_summary="408 目录整理（本地课程结构）",
                    )
                    db.add(point)
    db.flush()
    return result
