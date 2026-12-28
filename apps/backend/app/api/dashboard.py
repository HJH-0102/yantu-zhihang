from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.db.session import get_db
from app.services.learning_evidence import record_learning_evidence
from app.models import (
    AppSetting, Course, KnowledgePoint, MasteryState, Plan, PlanTask,
    QuestionKnowledgePoint, StudySession, User, UserGoal, WrongRecord,
    Attempt, PracticeSession, ExamAttempt,
    ProfileDimension, ProfileEvidence, SchoolProgram,
)
from app.schemas.dashboard import (
    DashboardResponse, DashboardTask, ExamTarget, ExamTargetUpdate, MasterySummary,
    DashboardAdvice, LearningEffect, StudyTimerStart, TrendPoint,
)

router = APIRouter(tags=["dashboard", "plans"])
LOCAL_TZ = ZoneInfo("Asia/Shanghai")


def _day_bounds(day: date | None = None) -> tuple[datetime, datetime]:
    local_day = day or datetime.now(LOCAL_TZ).date()
    local_start = datetime.combine(local_day, time.min, tzinfo=LOCAL_TZ)
    return local_start.astimezone(timezone.utc), (local_start + timedelta(days=1)).astimezone(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


def _third_saturday(year: int) -> date:
    current = date(year, 12, 1)
    offset = (5 - current.weekday()) % 7
    return date(year, 12, 1 + offset + 14)


def _exam_defaults(exam_year: int) -> dict[str, date]:
    return {"initial": _third_saturday(exam_year - 1), "interview": date(exam_year, 3, 20)}


def _exam_target(db: Session, goal: UserGoal) -> tuple[ExamTarget, dict[str, date]]:
    defaults = _exam_defaults(goal.exam_year)
    row = db.scalar(select(AppSetting).where(AppSetting.key == "exam.target"))
    value = row.value_json if row and isinstance(row.value_json, dict) else {}
    stage = str(value.get("stage", "initial"))
    if stage not in {"initial", "interview"}:
        stage = "initial"
    try:
        target_date = date.fromisoformat(str(value.get("date", defaults[stage].isoformat())))
    except ValueError:
        target_date = defaults[stage]
    custom = bool(value.get("custom", False))
    local_today = datetime.now(LOCAL_TZ).date()
    target = ExamTarget(
        stage=stage,
        label="初试" if stage == "initial" else "复试",
        date=target_date,
        days_remaining=max(0, (target_date - local_today).days),
        custom=custom,
    )
    return target, defaults


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(db: Session = Depends(get_db)) -> DashboardResponse:
    user = db.scalar(select(User).limit(1))
    if not user:
        raise HTTPException(status_code=404, detail="尚未初始化本地用户")
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id))
    plan = db.scalar(select(Plan).where(Plan.user_id == user.id, Plan.status == "active"))
    if not goal or not plan:
        raise HTTPException(status_code=404, detail="用户目标或计划尚未创建")
    target_program = db.scalar(
        select(SchoolProgram)
        .where(SchoolProgram.id == goal.target_school_program_id)
        .options(selectinload(SchoolProgram.school))
    ) if goal.target_school_program_id else None
    start, end = _day_bounds()
    all_task_rows = db.execute(
        select(PlanTask, Course.name)
        .outerjoin(Course, Course.id == PlanTask.course_id)
        .where(PlanTask.plan_id == plan.id)
        .order_by(PlanTask.due_at, PlanTask.order_index)
    ).all()
    all_tasks = [row[0] for row in all_task_rows]
    today_rows = [row for row in all_task_rows if row[0].due_at and start <= _as_utc(row[0].due_at) < end]
    overdue_rows = sorted(
        [row for row in all_task_rows if row[0].due_at and _as_utc(row[0].due_at) < start and row[0].status != "done"],
        key=lambda row: (_as_utc(row[0].due_at), row[0].priority),
        reverse=True,
    )[:3]
    tasks = overdue_rows + today_rows
    completion_rate = round(100 * sum(t.status == "done" for t in all_tasks) / max(1, len(all_tasks)))
    today_seconds = int(db.scalar(
        select(func.coalesce(func.sum(StudySession.duration_seconds), 0)).where(
            StudySession.user_id == user.id, StudySession.started_at >= start, StudySession.started_at < end
        )
    ) or 0)
    active_session = db.scalar(select(StudySession).where(
        StudySession.user_id == user.id,
        StudySession.ended_at.is_(None),
    ).order_by(StudySession.started_at.desc()))
    active_payload = None
    if active_session:
        now_utc = datetime.now(timezone.utc)
        started_utc = _as_utc(active_session.started_at)
        elapsed = max(0, int((now_utc - max(started_utc, start)).total_seconds()))
        today_seconds += elapsed
        task = db.get(PlanTask, active_session.task_id) if active_session.task_id else None
        active_payload = {
            "session_id": active_session.id,
            "task_id": active_session.task_id,
            "task_title": task.title if task else "自由专注",
            "started_at": active_session.started_at,
            "elapsed_seconds": elapsed,
        }
        if task and task.plan_id == plan.id and all(row[0].id != task.id for row in tasks):
            active_row = next((row for row in all_task_rows if row[0].id == task.id), None)
            if active_row:
                tasks.insert(0, active_row)
    practice_total = int(db.scalar(
        select(func.count(Attempt.id))
        .join(PracticeSession, PracticeSession.id == Attempt.session_id)
        .where(PracticeSession.user_id == user.id)
    ) or 0)
    practice_correct = int(db.scalar(
        select(func.count(Attempt.id))
        .join(PracticeSession, PracticeSession.id == Attempt.session_id)
        .where(PracticeSession.user_id == user.id, Attempt.correct.is_(True))
    ) or 0)
    exam_reports = db.scalars(select(ExamAttempt.report_json).where(
        ExamAttempt.user_id == user.id,
        ExamAttempt.submitted_at.is_not(None),
    )).all()
    exam_accuracies = [
        float(report.get("accuracy"))
        for report in exam_reports
        if isinstance(report, dict) and isinstance(report.get("accuracy"), (int, float))
    ]
    if practice_total:
        correct_rate = round(100 * practice_correct / practice_total)
    elif exam_accuracies:
        correct_rate = round(100 * sum(exam_accuracies) / len(exam_accuracies))
    else:
        correct_rate = 0

    effect_start, _ = _day_bounds(datetime.now(LOCAL_TZ).date() - timedelta(days=6))
    study_minutes_7d = round(int(db.scalar(
        select(func.coalesce(func.sum(StudySession.duration_seconds), 0)).where(
            StudySession.user_id == user.id,
            StudySession.started_at >= effect_start,
            StudySession.started_at < datetime.now(timezone.utc),
        )
    ) or 0) / 60)
    attempts_7d = int(db.scalar(
        select(func.count(Attempt.id))
        .join(PracticeSession, PracticeSession.id == Attempt.session_id)
        .where(PracticeSession.user_id == user.id, Attempt.submitted_at >= effect_start)
    ) or 0)
    correct_7d = int(db.scalar(
        select(func.count(Attempt.id))
        .join(PracticeSession, PracticeSession.id == Attempt.session_id)
        .where(PracticeSession.user_id == user.id, Attempt.submitted_at >= effect_start, Attempt.correct.is_(True))
    ) or 0)
    mastery_values = db.scalars(select(MasteryState.mastery).where(MasteryState.user_id == user.id)).all()
    mastery_average = round(100 * sum(mastery_values) / max(1, len(mastery_values)))
    profile_evidence_count = int(db.scalar(
        select(func.count(ProfileEvidence.id))
        .join(ProfileDimension, ProfileDimension.id == ProfileEvidence.dimension_id)
        .where(ProfileDimension.user_id == user.id)
    ) or 0)
    completed_tasks_7d = int(db.scalar(select(func.count(PlanTask.id)).where(
        PlanTask.plan_id == plan.id,
        PlanTask.status == "done",
        PlanTask.updated_at >= effect_start,
    )) or 0)
    learning_effect = LearningEffect(
        study_minutes_7d=study_minutes_7d,
        practice_attempts_7d=attempts_7d,
        practice_correct_7d=correct_7d,
        mastery_average=mastery_average,
        profile_evidence_count=profile_evidence_count,
        completed_tasks_7d=completed_tasks_7d,
    )

    mastery_rows = db.execute(
        select(Course.id, Course.name, func.avg(MasteryState.mastery))
        .join(KnowledgePointAlias, KnowledgePointAlias.course_id == Course.id)
        .join(MasteryState, MasteryState.knowledge_point_id == KnowledgePointAlias.id)
        .where(MasteryState.user_id == user.id)
        .group_by(Course.id, Course.name)
        .order_by(Course.id)
    ).all()
    overdue_count = sum(
        bool(task.due_at and _as_utc(task.due_at) < start and task.status != "done")
        for task in all_tasks
    )
    risks: list[str] = []
    if overdue_count:
        risks.append(f"有 {overdue_count} 项计划任务已逾期")
    if mastery_rows:
        weakest_course = min(mastery_rows, key=lambda row: float(row[2]))
        weakest_mastery = round(float(weakest_course[2]) * 100)
        if weakest_mastery < 60:
            risks.append(f"{weakest_course[1]}平均掌握度为 {weakest_mastery}%")
    trend: list[TrendPoint] = []
    for offset in range(6, -1, -1):
        day = datetime.now(LOCAL_TZ).date() - timedelta(days=offset)
        day_start, day_end = _day_bounds(day)
        seconds = db.scalar(
            select(func.coalesce(func.sum(StudySession.duration_seconds), 0)).where(
                StudySession.user_id == user.id,
                StudySession.started_at >= day_start,
                StudySession.started_at < day_end,
            )
        ) or 0
        trend.append(TrendPoint(date=day.isoformat(), minutes=round(seconds / 60)))
    exam_target, exam_defaults = _exam_target(db, goal)
    weakest = db.execute(
        select(KnowledgePoint, MasteryState)
        .join(MasteryState, MasteryState.knowledge_point_id == KnowledgePoint.id)
        .where(MasteryState.user_id == user.id)
        .order_by(MasteryState.mastery.asc(), KnowledgePoint.importance.desc())
        .limit(1)
    ).first()
    if not weakest:
        raise HTTPException(status_code=409, detail="尚无知识点掌握记录，无法生成学习建议")
    weak_point, weak_state = weakest
    wrong_count = int(db.scalar(
        select(func.coalesce(func.sum(WrongRecord.wrong_count), 0))
        .join(QuestionKnowledgePoint, QuestionKnowledgePoint.question_id == WrongRecord.question_id)
        .where(WrongRecord.user_id == user.id, QuestionKnowledgePoint.knowledge_point_id == weak_point.id)
    ) or 0)
    mastery_percent = round(weak_state.mastery * 100)
    practiced = weak_state.last_practiced_at.strftime("%Y-%m-%d") if weak_state.last_practiced_at else "暂无有效练习"
    evidence = [
        f"当前掌握度 {mastery_percent}%（全部知识点中最低）",
        f"累计错题 {wrong_count} 次" if wrong_count else "尚无错题记录，需要一次诊断练习",
        f"最近练习：{practiced}",
        f"知识点重要度 {round(weak_point.importance * 100)}%",
    ]
    advice = DashboardAdvice(
        title=f"优先修补：{weak_point.name}",
        summary=(f"先用 15 分钟复核“{weak_point.name}”的定义与边界，再完成一组针对性练习。"
                 f"当前掌握度 {mastery_percent}%" + (f"，相关错题累计 {wrong_count} 次。" if wrong_count else "，建议先完成初始诊断。")),
        knowledge_point_id=weak_point.id,
        knowledge_point_name=weak_point.name,
        mastery_percent=mastery_percent,
        wrong_count=wrong_count,
        evidence=evidence,
        task_title=f"补救训练：{weak_point.name}",
        estimated_minutes=35 if wrong_count else 25,
    )
    return DashboardResponse(
        nickname=user.nickname,
        exam_year=goal.exam_year,
        target_major=target_program.program_name if target_program else goal.target_major,
        target_school=target_program.school.name if target_program else "未设置目标院校",
        target_regions=goal.target_regions_json,
        daily_goal_minutes=round(goal.daily_study_hours * 60),
        today_minutes=round(today_seconds / 60),
        today_seconds=today_seconds,
        exam_target=exam_target,
        exam_defaults=exam_defaults,
        active_timer=active_payload,
        completion_rate=completion_rate,
        correct_rate=correct_rate,
        learning_effect=learning_effect,
        tasks=[
            DashboardTask(
                id=task.id, title=task.title, course=course_name, course_id=task.course_id,
                knowledge_point_id=task.knowledge_point_id, task_type=task.task_type,
                estimated_minutes=task.estimated_minutes, actual_minutes=task.actual_minutes,
                priority=task.priority, status=task.status, due_at=task.due_at,
            )
            for task, course_name in tasks
        ],
        mastery=[MasterySummary(course_id=row[0], course=row[1], mastery=round(float(row[2]) * 100)) for row in mastery_rows],
        study_trend=trend,
        risks=risks[:2],
        advice=advice,
    )


@router.put("/dashboard/exam-target")
def update_exam_target(payload: ExamTargetUpdate, db: Session = Depends(get_db)) -> dict[str, object]:
    if payload.stage not in {"initial", "interview"}:
        raise HTTPException(status_code=422, detail="考试阶段只支持初试或复试")
    user = db.scalar(select(User).limit(1))
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id)) if user else None
    if not goal:
        raise HTTPException(status_code=404, detail="用户目标不存在")
    goal.exam_year = payload.exam_year
    setting = db.scalar(select(AppSetting).where(AppSetting.key == "exam.target"))
    value = {"stage": payload.stage, "date": payload.date.isoformat(), "custom": True}
    if setting:
        setting.value_json = value
    else:
        db.add(AppSetting(key="exam.target", value_json=value))
    db.commit()
    target, defaults = _exam_target(db, goal)
    return {"exam_year": goal.exam_year, "exam_target": target, "exam_defaults": defaults}


@router.post("/study-timer/start")
def start_study_timer(payload: StudyTimerStart, db: Session = Depends(get_db)) -> dict[str, object]:
    user = db.scalar(select(User).limit(1))
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    existing = db.scalar(select(StudySession).where(
        StudySession.user_id == user.id,
        StudySession.ended_at.is_(None),
    ))
    if existing:
        raise HTTPException(status_code=409, detail="已有进行中的学习计时")
    task = db.get(PlanTask, payload.task_id) if payload.task_id else None
    if payload.task_id and not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    session = StudySession(
        user_id=user.id,
        task_id=task.id if task else None,
        course_id=task.course_id if task else None,
        started_at=datetime.now(timezone.utc),
        activity_type=task.task_type if task else "focus",
        metadata_json={"source": "dashboard_timer"},
    )
    if task:
        task.status = "doing"
    db.add(session)
    db.commit()
    db.refresh(session)
    return {"session_id": session.id, "status": "running", "started_at": session.started_at}


@router.post("/study-timer/stop")
def stop_study_timer(db: Session = Depends(get_db)) -> dict[str, object]:
    user = db.scalar(select(User).limit(1))
    session = db.scalar(select(StudySession).where(
        StudySession.user_id == user.id,
        StudySession.ended_at.is_(None),
    )) if user else None
    if not session:
        raise HTTPException(status_code=404, detail="没有进行中的学习计时")
    now = datetime.now(timezone.utc)
    session.ended_at = now
    session.duration_seconds = max(1, int((now - _as_utc(session.started_at)).total_seconds()))
    task = db.get(PlanTask, session.task_id) if session.task_id else None
    if task:
        db.flush()
        recorded_seconds = int(db.scalar(select(func.coalesce(func.sum(StudySession.duration_seconds), 0)).where(
            StudySession.task_id == task.id,
            StudySession.ended_at.is_not(None),
        )) or 0)
        task.actual_minutes = round(recorded_seconds / 60)
    db.commit()
    return {"session_id": session.id, "status": "stopped", "duration_seconds": session.duration_seconds}


# Local alias keeps the aggregation query readable without creating a circular import.
from app.models.learning import KnowledgePoint as KnowledgePointAlias


@router.post("/tasks/{task_id}/complete")
def complete_task(task_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    task = db.get(PlanTask, task_id)
    user = db.scalar(select(User).limit(1))
    if not task or not user:
        raise HTTPException(status_code=404, detail="任务不存在")
    was_done = task.status == "done"
    recorded_seconds = 0
    active_session = db.scalar(select(StudySession).where(
        StudySession.user_id == user.id,
        StudySession.task_id == task.id,
        StudySession.ended_at.is_(None),
    ))
    if active_session:
        now = datetime.now(timezone.utc)
        active_session.ended_at = now
        active_session.duration_seconds = max(1, int((now - _as_utc(active_session.started_at)).total_seconds()))
        recorded_seconds = active_session.duration_seconds
        db.flush()
        total_seconds = int(db.scalar(select(func.coalesce(func.sum(StudySession.duration_seconds), 0)).where(
            StudySession.task_id == task.id,
            StudySession.ended_at.is_not(None),
        )) or 0)
        task.actual_minutes = round(total_seconds / 60)
    if task.status != "done" or active_session:
        task.status = "done"
        if not was_done:
            record_learning_evidence(
                db,
                user_id=user.id,
                source_type="task_completion",
                source_id=str(task.id),
                course_id=task.course_id,
                knowledge_point_id=task.knowledge_point_id,
                task_id=task.id,
                summary=f"完成学习任务：{task.title}",
                payload={"actual_minutes": task.actual_minutes, "task_type": task.task_type},
                confidence=1.0,
            )
        db.commit()
    return {
        "id": task.id,
        "status": task.status,
        "actual_minutes": task.actual_minutes,
        "recorded_seconds": recorded_seconds,
        "time_source": "active_timer" if active_session else "none",
    }
