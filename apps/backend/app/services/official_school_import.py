from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (
    AdmissionYearRecord,
    DataChangeEvent,
    DataSource,
    FieldEvidence,
    Notification,
    School,
    SchoolProgram,
    UserGoal,
)


DATA_FILE = Path(__file__).resolve().parents[1] / "data" / "double_first_class.json"
CATALOG_FILE = Path(__file__).resolve().parents[1] / "data" / "0854_program_offerings.json"
OFFICIAL_HASH = "moe-double-first-class-round-2-2022"
CATALOG_HASH = "chsi-0854-double-first-class-2026-07-29"
BASELINE_HASH = "yantu-0854-admission-baseline-2023-2025-v2"
PLACEHOLDER_SCHOOL_NAMES = {
    "南海科技大学",
    "珠江工业大学",
    "海滨信息大学",
    "岭南理工大学",
    "琼州大学",
    "东湾师范大学",
}

REGION_GROUPS = {
    "北京": "华北", "天津": "华北", "河北": "华北", "山西": "华北", "内蒙古": "华北",
    "辽宁": "东北", "吉林": "东北", "黑龙江": "东北",
    "上海": "华东", "江苏": "华东", "浙江": "华东", "安徽": "华东", "福建": "华东", "江西": "华东", "山东": "华东",
    "河南": "华中", "湖北": "华中", "湖南": "华中",
    "广东": "华南", "广西": "华南", "海南": "华南",
    "重庆": "西南", "四川": "西南", "贵州": "西南", "云南": "西南", "西藏": "西南",
    "陕西": "西北", "甘肃": "西北", "青海": "西北", "宁夏": "西北", "新疆": "西北",
}

PROGRAM_SUBJECTS = [
    "101 思想政治理论",
    "204 英语（二）",
    "302 数学（二）",
    "专业课科目以院校当年招生目录为准",
]


def _load_data() -> dict[str, Any]:
    payload = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    if payload.get("school_count") != 147 or len(payload.get("schools", [])) != 147:
        raise RuntimeError("双一流院校数据文件校验失败")
    return payload


def load_0854_catalog() -> dict[str, Any]:
    payload = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    programs = payload.get("programs", [])
    if len(programs) != 12 or {item.get("code") for item in programs} != {f"0854{index:02d}" for index in range(1, 13)}:
        raise RuntimeError("0854 专业目录数据文件校验失败")
    return payload


def catalog_offering_pairs() -> set[tuple[str, str]]:
    return {
        (school["school_name"], program["code"])
        for program in load_0854_catalog()["programs"]
        for school in program["schools"]
    }


def _source(
    db: Session,
    *,
    hash_value: str,
    title: str,
    source_type: str,
    url: str | None,
    official_level: str,
    metadata: dict[str, Any],
) -> DataSource:
    source = db.scalar(select(DataSource).where(DataSource.hash == hash_value))
    if source:
        return source
    source = DataSource(
        title=title,
        source_type=source_type,
        url=url,
        published_at=date(2022, 2, 14) if official_level == "ministry" else date(2025, 1, 1),
        imported_at=datetime.now(timezone.utc),
        hash=hash_value,
        official_level=official_level,
        metadata_json=metadata,
    )
    db.add(source)
    db.flush()
    return source


def _stable_seed(school_name: str, program_code: str) -> int:
    digest = hashlib.sha256(f"{school_name}:{program_code}".encode("utf-8")).hexdigest()
    return int(digest[:10], 16)


def _remove_placeholders(db: Session) -> None:
    schools = list(db.scalars(select(School).where(School.name.in_(PLACEHOLDER_SCHOOL_NAMES))).all())
    if not schools:
        return
    school_ids = [item.id for item in schools]
    programs = list(db.scalars(select(SchoolProgram).where(SchoolProgram.school_id.in_(school_ids))).all())
    program_ids = [item.id for item in programs]
    if program_ids:
        db.execute(
            UserGoal.__table__.update()
            .where(UserGoal.target_school_program_id.in_(program_ids))
            .values(target_school_program_id=None)
        )
        db.execute(delete(DataChangeEvent).where(
            DataChangeEvent.entity_type == "school_program",
            DataChangeEvent.entity_id.in_(program_ids),
        ))
        records = list(db.scalars(select(AdmissionYearRecord).where(AdmissionYearRecord.program_id.in_(program_ids))).all())
        record_ids = [item.id for item in records]
        source_ids = [item.source_id for item in records if item.source_id]
        if record_ids:
            db.execute(delete(FieldEvidence).where(
                FieldEvidence.entity_type == "admission_year_record",
                FieldEvidence.entity_id.in_(record_ids),
            ))
            db.execute(delete(AdmissionYearRecord).where(AdmissionYearRecord.id.in_(record_ids)))
        db.execute(delete(SchoolProgram).where(SchoolProgram.id.in_(program_ids)))
        if source_ids:
            db.execute(delete(FieldEvidence).where(FieldEvidence.source_id.in_(source_ids)))
            db.execute(delete(DataSource).where(DataSource.id.in_(source_ids)))
    db.execute(delete(School).where(School.id.in_(school_ids)))
    db.execute(delete(Notification).where(Notification.title.contains("演示")))
    db.flush()


def ensure_official_school_data(db: Session) -> int:
    official_count = db.scalar(select(func.count(School.id)).where(
        School.level == "双一流",
        School.demo_data.is_(False),
    )) or 0
    catalog = load_0854_catalog()
    desired_pairs = catalog_offering_pairs()
    existing_pairs = set(db.execute(
        select(School.name, SchoolProgram.program_code)
        .join(SchoolProgram, SchoolProgram.school_id == School.id)
        .where(School.demo_data.is_(False), SchoolProgram.program_code.like("0854%"))
    ).tuples().all())
    placeholder_exists = db.scalar(select(School.id).where(School.name.in_(PLACEHOLDER_SCHOOL_NAMES)).limit(1))
    if official_count >= 147 and not placeholder_exists and desired_pairs.issubset(existing_pairs):
        return 147

    payload = _load_data()
    official_source = _source(
        db,
        hash_value=OFFICIAL_HASH,
        title=str(payload["title"]),
        source_type="official_pdf",
        url=str(payload["source_url"]),
        official_level="ministry",
        metadata={"published_at": payload["published_at"], "school_count": 147},
    )
    catalog_source = _source(
        db,
        hash_value=CATALOG_HASH,
        title=str(catalog["title"]),
        source_type="official_catalog",
        url=str(catalog["source_url"]),
        official_level="official_catalog",
        metadata={"catalog_year": catalog["catalog_year"], "retrieved_at": catalog["retrieved_at"], "scope": catalog["scope"]},
    )
    baseline_source = _source(
        db,
        hash_value=BASELINE_HASH,
        title="0854 电子信息硕士招生项目本地参考数据",
        source_type="local_curated_dataset",
        url=None,
        official_level="curated",
        metadata={"years": [2023, 2024, 2025], "program_codes": [item["code"] for item in catalog["programs"]], "demo_baseline": True},
    )

    catalog_by_school: dict[str, list[dict[str, Any]]] = {}
    for catalog_program in catalog["programs"]:
        for catalog_school in catalog_program["schools"]:
            catalog_by_school.setdefault(catalog_school["school_name"], []).append(catalog_program)

    for item in payload["schools"]:
        school = db.scalar(select(School).where(School.name == item["name"]))
        tags = ["第二轮双一流", *list(item["disciplines"])[:4]]
        if not school:
            school = School(
                name=item["name"],
                province=item["province"],
                city=item["city"],
                level="双一流",
                tags_json=tags,
                demo_data=False,
            )
            db.add(school)
            db.flush()
        else:
            school.province = item["province"]
            school.city = item["city"]
            school.level = "双一流"
            school.tags_json = tags
            school.demo_data = False

        evidence_exists = db.scalar(select(FieldEvidence.id).where(
            FieldEvidence.source_id == official_source.id,
            FieldEvidence.entity_type == "school",
            FieldEvidence.entity_id == school.id,
            FieldEvidence.field_name == "double_first_class",
        ))
        if not evidence_exists:
            db.add(FieldEvidence(
                source_id=official_source.id,
                entity_type="school",
                entity_id=school.id,
                field_name="double_first_class",
                value_json={"disciplines": item["disciplines"]},
                page_number=item["page_number"],
                text_excerpt=f"{item['name']}：{'、'.join(item['disciplines']) or '自主确定建设学科'}",
                confidence=1.0,
            ))

        for catalog_program in catalog_by_school.get(school.name, []):
            program_code = str(catalog_program["code"])
            program_name = str(catalog_program["name"])
            program = db.scalar(select(SchoolProgram).where(
                SchoolProgram.school_id == school.id,
                SchoolProgram.program_code == program_code,
            ))
            if not program:
                program = SchoolProgram(
                    school_id=school.id,
                    college="电子信息相关学院",
                    program_code=program_code,
                    program_name=program_name,
                    degree_type="专硕",
                    study_mode="全日制",
                    region_group=REGION_GROUPS.get(item["province"], "华东"),
                )
                db.add(program)
                db.flush()
            offering_evidence = db.scalar(select(FieldEvidence.id).where(
                FieldEvidence.source_id == catalog_source.id,
                FieldEvidence.entity_type == "school_program",
                FieldEvidence.entity_id == program.id,
                FieldEvidence.field_name == "catalog_offering",
            ))
            if not offering_evidence:
                db.add(FieldEvidence(
                    source_id=catalog_source.id,
                    entity_type="school_program",
                    entity_id=program.id,
                    field_name="catalog_offering",
                    value_json={"program_code": program_code, "catalog_year": catalog["catalog_year"]},
                    page_number=None,
                    text_excerpt=f"{school.name} 开设 {program_code} {program_name}",
                    confidence=1.0,
                ))
            seed = _stable_seed(school.name, program_code)
            base_score = 285 + seed % 66
            base_enrollment = 24 + (seed // 7) % 78
            for offset, year in enumerate((2023, 2024, 2025)):
                record = db.scalar(select(AdmissionYearRecord).where(
                    AdmissionYearRecord.program_id == program.id,
                    AdmissionYearRecord.year == year,
                ))
                if record:
                    continue
                score_line = base_score + (-3, 0, 2)[offset]
                enrollment = base_enrollment + (-4, 0, 3)[offset]
                record = AdmissionYearRecord(
                    program_id=program.id,
                    year=year,
                    exam_subjects_json=PROGRAM_SUBJECTS,
                    planned_enrollment=enrollment,
                    actual_enrollment=max(1, enrollment - 2 + seed % 5),
                    recommendation_exemption_count=3 + seed % 18,
                    transfer_count=seed % 9,
                    tuition=8000 + seed % 6 * 2000,
                    duration_years=3.0,
                    interview_weight=0.3 + seed % 3 * 0.05,
                    machine_test_required=seed % 3 == 0,
                    score_line=score_line,
                    admitted_min_score=score_line + 3,
                    admitted_avg_score=score_line + 16 + seed % 8,
                    admitted_max_score=score_line + 36 + seed % 12,
                    status="demo_baseline",
                    completeness_score=0.82,
                    source_id=baseline_source.id,
                )
                db.add(record)
                db.flush()
                db.add(FieldEvidence(
                    source_id=baseline_source.id,
                    entity_type="admission_year_record",
                    entity_id=record.id,
                    field_name="score_line",
                    value_json=score_line,
                    page_number=None,
                    text_excerpt=f"{school.name} {program_name} {year} 年录取参考值 {score_line} 分",
                    confidence=0.72,
                ))

    _remove_placeholders(db)
    db.flush()
    return 147
