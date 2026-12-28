from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.db.session import get_db
from app.models import AdmissionYearRecord, AppSetting, Course, Plan, PlanTask, School, SchoolProgram, User, UserGoal
from app.schemas.schools import CompareRequest, RecommendationRequest, TargetSchoolRequest
from app.services.school_scoring import score_program
from app.services.official_school_import import catalog_offering_pairs, ensure_official_school_data, load_0854_catalog

router = APIRouter(tags=["schools"])
FAVORITE_SCHOOLS_KEY = "school.favorite_program_ids"


def _latest_subjects(program: SchoolProgram | None) -> list[str]:
    if not program or not program.yearly_records:
        return []
    latest = max(program.yearly_records, key=lambda row: row.year)
    return [str(subject) for subject in latest.exam_subjects_json]


def _subject_courses(subjects: list[str]) -> set[str]:
    joined = " ".join(subjects)
    canonical = {"数据结构", "计算机组成原理", "操作系统", "计算机网络"}
    if "408" in joined:
        return canonical
    return {course for course in canonical if course in joined}


def _plan_impact(db: Session, previous: SchoolProgram | None, current: SchoolProgram) -> dict[str, object]:
    previous_subjects = set(_latest_subjects(previous))
    current_subjects = set(_latest_subjects(current))
    previous_courses = _subject_courses(list(previous_subjects))
    current_courses = _subject_courses(list(current_subjects))
    changed_courses = previous_courses.symmetric_difference(current_courses)
    course_ids = set(db.scalars(select(Course.id).where(Course.name.in_(changed_courses))).all()) if changed_courses else set()
    plan = db.scalar(select(Plan).where(Plan.status == "active"))
    changed_tasks = 0
    if plan and course_ids:
        changed_tasks = len(db.scalars(
            select(PlanTask).where(
                PlanTask.plan_id == plan.id,
                PlanTask.course_id.in_(course_ids),
                PlanTask.status != "done",
                PlanTask.locked_from_ai.is_(False),
            )
        ).all())
    return {
        "preview_required": bool(previous is None or previous.id != current.id),
        "added_scopes": sorted(current_subjects - previous_subjects),
        "removed_scopes": sorted(previous_subjects - current_subjects),
        "changed_tasks": changed_tasks,
        "basis": "根据目标项目最新初试科目与当前未完成、未锁定计划任务计算",
    }


def _favorite_program_ids(db: Session) -> list[int]:
    row = db.scalar(select(AppSetting).where(AppSetting.key == FAVORITE_SCHOOLS_KEY))
    values = row.value_json if row and isinstance(row.value_json, list) else []
    return [int(value) for value in values if str(value).isdigit()]


def _save_favorite_program_ids(db: Session, values: list[int]) -> None:
    row = db.scalar(select(AppSetting).where(AppSetting.key == FAVORITE_SCHOOLS_KEY))
    normalized = sorted(set(values))[:12]
    if row: row.value_json = normalized
    else: db.add(AppSetting(key=FAVORITE_SCHOOLS_KEY, value_json=normalized))
    db.commit()


def _program_payload(program: SchoolProgram) -> dict[str, object]:
    records = sorted(program.yearly_records, key=lambda item: item.year)
    latest = records[-1]
    return {
        "id": program.id,
        "school_id": program.school.id,
        "school_name": program.school.name,
        "province": program.school.province,
        "city": program.school.city,
        "region_group": program.region_group,
        "level": program.school.level,
        "demo_data": program.school.demo_data,
        "tags": program.school.tags_json,
        "college": program.college,
        "program_code": program.program_code,
        "program_name": program.program_name,
        "degree_type": program.degree_type,
        "study_mode": program.study_mode,
        "latest": {
            "year": latest.year,
            "score_line": latest.score_line,
            "planned_enrollment": latest.planned_enrollment,
            "tuition": latest.tuition,
            "duration_years": latest.duration_years,
            "interview_weight": latest.interview_weight,
            "machine_test_required": latest.machine_test_required,
            "completeness_score": latest.completeness_score,
            "exam_subjects": latest.exam_subjects_json,
            "source_id": latest.source_id,
            "admitted_min_score": latest.admitted_min_score,
            "admitted_avg_score": latest.admitted_avg_score,
            "admitted_max_score": latest.admitted_max_score,
            "status": latest.status,
        },
        "yearly_records": [
            {
                "year": row.year, "score_line": row.score_line,
                "planned_enrollment": row.planned_enrollment,
                "actual_enrollment": row.actual_enrollment,
                "recommendation_exemption_count": row.recommendation_exemption_count,
                "tuition": row.tuition, "source_id": row.source_id,
                "admitted_min_score": row.admitted_min_score,
                "admitted_avg_score": row.admitted_avg_score,
                "admitted_max_score": row.admitted_max_score,
                "status": row.status,
            }
            for row in records
        ],
    }


def _programs(db: Session) -> list[SchoolProgram]:
    allowed = catalog_offering_pairs()
    rows = list(db.scalars(
        select(SchoolProgram)
        .options(selectinload(SchoolProgram.school), selectinload(SchoolProgram.yearly_records))
        .order_by(SchoolProgram.id)
    ).all())
    return [row for row in rows if (row.school.name, row.program_code) in allowed]


def _school_program_summary(program: SchoolProgram) -> dict[str, object]:
    latest = max(program.yearly_records, key=lambda item: item.year)
    return {
        "id": program.id,
        "code": program.program_code,
        "name": program.program_name,
        "degree_type": program.degree_type,
        "latest_year": latest.year,
        "score_line": latest.score_line,
        "admitted_min_score": latest.admitted_min_score,
        "admitted_avg_score": latest.admitted_avg_score,
        "admitted_max_score": latest.admitted_max_score,
        "planned_enrollment": latest.planned_enrollment,
        "tuition": latest.tuition,
        "record_type": "demo_baseline",
    }


@router.get("/schools")
def schools(
    db: Session = Depends(get_db), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    search: str = "", sort: str = "name", province: str | None = None, major_code: str | None = None,
) -> dict[str, object]:
    query = select(School)
    count_query = select(func.count(School.id))
    if search:
        condition = or_(School.name.contains(search), School.city.contains(search))
        query, count_query = query.where(condition), count_query.where(condition)
    if province:
        query, count_query = query.where(School.province == province), count_query.where(School.province == province)
    query = query.order_by(School.name if sort == "name" else School.created_at.desc())
    rows = list(db.scalars(query.options(
        selectinload(School.programs).selectinload(SchoolProgram.yearly_records)
    )).all())
    allowed = catalog_offering_pairs()
    normalized: list[tuple[School, list[SchoolProgram]]] = []
    for row in rows:
        programs = [
            program for program in row.programs
            if (row.name, program.program_code) in allowed and program.yearly_records
        ]
        if major_code:
            programs = [program for program in programs if program.program_code == major_code]
        if programs or not major_code:
            normalized.append((row, sorted(programs, key=lambda item: item.program_code)))
    total = len(normalized)
    normalized = normalized[(page - 1) * page_size:page * page_size]
    catalog = load_0854_catalog()
    return {"items": [
        {"id": row.id, "name": row.name, "province": row.province, "city": row.city,
         "level": row.level, "tags": row.tags_json, "demo_data": row.demo_data,
         "program_count": len(programs), "programs": [_school_program_summary(program) for program in programs],
         "first_program_id": programs[0].id if programs else None} for row, programs in normalized
    ], "page": page, "page_size": page_size, "total": total,
       "catalog": {"year": catalog["catalog_year"], "source_name": catalog["source_name"], "source_url": catalog["source_url"]}}


@router.post("/schools/sync-official")
def sync_official_schools(db: Session = Depends(get_db)) -> dict[str, object]:
    count = ensure_official_school_data(db)
    db.commit()
    return {"status": "completed", "school_count": count, "source": "教育部第二轮双一流建设高校名单"}


@router.get("/schools/{school_id}")
def school_detail(school_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    school = db.scalar(select(School).where(School.id == school_id).options(selectinload(School.programs)))
    if not school:
        raise HTTPException(status_code=404, detail="院校不存在")
    return {"id": school.id, "name": school.name, "province": school.province,
            "city": school.city, "level": school.level, "tags": school.tags_json,
            "demo_data": school.demo_data, "program_ids": [program.id for program in school.programs]}


@router.get("/programs")
def programs(db: Session = Depends(get_db), search: str = "") -> list[dict[str, object]]:
    rows = _programs(db)
    if search:
        rows = [row for row in rows if search in row.program_name or search in row.school.name]
    return [_program_payload(row) for row in rows]


@router.get("/programs/{program_id}")
def program_detail(program_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    program = db.scalar(
        select(SchoolProgram).where(SchoolProgram.id == program_id)
        .options(selectinload(SchoolProgram.school), selectinload(SchoolProgram.yearly_records))
    )
    if not program:
        raise HTTPException(status_code=404, detail="招生项目不存在")
    return _program_payload(program)


@router.get("/school-favorites")
def school_favorites(db: Session = Depends(get_db)) -> dict[str, object]:
    ids = _favorite_program_ids(db)
    items = [_program_payload(row) for row in _programs(db) if row.id in set(ids)]
    return {"program_ids": ids, "items": items}


@router.post("/school-favorites/{program_id}")
def add_school_favorite(program_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    if not db.get(SchoolProgram, program_id):
        raise HTTPException(status_code=404, detail="招生项目不存在")
    ids = _favorite_program_ids(db)
    if program_id not in ids: ids.append(program_id)
    _save_favorite_program_ids(db, ids)
    return {"program_ids": _favorite_program_ids(db), "favorite": True}


@router.delete("/school-favorites/{program_id}")
def remove_school_favorite(program_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    _save_favorite_program_ids(db, [value for value in _favorite_program_ids(db) if value != program_id])
    return {"program_ids": _favorite_program_ids(db), "favorite": False}


@router.post("/school-recommendation")
def recommend(payload: RecommendationRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    results = []
    for program in _programs(db):
        # The audited catalog relationship is an eligibility gate. Scoring must
        # never bring a school that does not offer the selected field back in.
        if program.program_code != payload.major_code:
            continue
        # A selected target region is an eligibility boundary, not merely a
        # ranking hint. Empty input remains an unrestricted query for API
        # compatibility, while the desktop UI requires at least one region.
        if payload.target_regions and program.region_group not in payload.target_regions:
            continue
        if program.school_id in payload.exclude_school_ids:
            continue
        if payload.school_keyword and payload.school_keyword.strip().lower() not in program.school.name.lower():
            continue
        if payload.study_mode and payload.study_mode != program.study_mode:
            continue
        records = [row for row in sorted(program.yearly_records, key=lambda item: item.year) if row.year <= payload.data_year]
        if not records:
            continue
        latest = records[-1]
        scored = score_program(
            expected_score=payload.expected_score,
            target_regions=payload.target_regions,
            tuition_limit=payload.tuition_limit,
            requires_408=payload.requires_408,
            region=program.region_group,
            tuition=latest.tuition,
            score_lines=[row.score_line for row in records],
            enrollments=[row.planned_enrollment for row in records],
            exemption_count=latest.recommendation_exemption_count,
            interview_weight=latest.interview_weight,
            completeness=latest.completeness_score,
            degree_match=program.degree_type == payload.degree_type,
        )
        results.append({**_program_payload(program), **scored,
            "advantages": ["专业开设关系来自研招网硕士目录", "录取参考数据覆盖连续三年"],
            "risks": ["招生信息可能随年度调整"] + (["复试权重较高"] if latest.interview_weight >= .4 else []),
            "disclaimer": "开设关系来自公开目录；分数与录取数据为本地参考值，请以院校最新通知为准。",
        })
    results.sort(key=lambda item: (-float(item["fit_score"]), float(item["risk_score"])))
    return {"items": results, "total": len(results), "data_year": payload.data_year, "generated_by": "deterministic-v1"}


@router.post("/school-compare")
def compare(payload: CompareRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    wanted = set(payload.program_ids)
    items = [_program_payload(row) for row in _programs(db) if row.id in wanted]
    if len(items) != len(wanted):
        raise HTTPException(status_code=404, detail="部分招生项目不存在")
    return {"items": items, "summary": "对比数据来自本地数据库，请以目标院校官方最新通知为准。"}


@router.post("/target-school")
def set_target(payload: TargetSchoolRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    program = db.get(SchoolProgram, payload.program_id)
    user = db.scalar(select(User).limit(1))
    if not program or not user:
        raise HTTPException(status_code=404, detail="招生项目或用户不存在")
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id))
    if not goal:
        raise HTTPException(status_code=404, detail="用户目标不存在")
    if (program.school.name, program.program_code) not in catalog_offering_pairs():
        raise HTTPException(status_code=422, detail="该院校专业不在当前公开招生目录中")
    previous = goal.target_school_program_id
    previous_program = db.get(SchoolProgram, previous) if previous else None
    impact = _plan_impact(db, previous_program, program)
    goal.target_school_program_id = program.id
    goal.target_major = program.program_name
    db.commit()
    return {"status": "updated", "previous_program_id": previous, "program_id": program.id,
            "plan_impact": impact}


@router.get("/target-school/impact")
def target_impact(db: Session = Depends(get_db)) -> dict[str, object]:
    user = db.scalar(select(User).limit(1))
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id)) if user else None
    program = db.get(SchoolProgram, goal.target_school_program_id) if goal and goal.target_school_program_id else None
    impact = _plan_impact(db, None, program) if program else {
        "preview_required": False, "added_scopes": [], "removed_scopes": [],
        "changed_tasks": 0, "basis": "尚未设置目标项目",
    }
    return {"target_program_id": goal.target_school_program_id if goal else None, **impact}
