from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.session import get_db
from app.models import Course, Plan, PlanTask, SchoolProgram, StudySession, User, UserGoal
from app.schemas.plans import AdjustPlanRequest, GeneratePlanRequest, TaskCreate, TaskUpdate
from app.services.learning_decisions import recent_learning_decisions, record_learning_decision
from app.services.learning_evidence import recent_learning_evidence
from app.services.planning import PlannedItem, fit_to_capacity, task_priority

router = APIRouter(tags=["plans"])


def _task_payload(task: PlanTask, course_name: str | None = None) -> dict[str, object]:
    return {
        "id": task.id, "plan_id": task.plan_id, "title": task.title, "task_type": task.task_type,
        "course_id": task.course_id, "course": course_name, "estimated_minutes": task.estimated_minutes,
        "actual_minutes": task.actual_minutes, "due_at": task.due_at, "priority": task.priority,
        "status": task.status, "completion_criteria": task.completion_criteria,
        "order_index": task.order_index, "locked_from_ai": task.locked_from_ai, "notes": task.notes,
    }


def _plan_payload(plan: Plan, db: Session) -> dict[str, object]:
    rows = db.execute(
        select(PlanTask, Course.name).outerjoin(Course, Course.id == PlanTask.course_id)
        .where(PlanTask.plan_id == plan.id).order_by(PlanTask.order_index)
    ).all()
    return {
        "id": plan.id, "title": plan.title, "start_date": plan.start_date, "end_date": plan.end_date,
        "status": plan.status, "source_type": plan.source_type,
        "tasks": [_task_payload(task, course) for task, course in rows],
    }


def _insert_order_index(plan: Plan, task: PlanTask) -> int:
    """Place an AI task before lower-priority unlocked work without disturbing locked order."""
    existing = sorted(list(plan.tasks), key=lambda item: item.order_index)
    candidates = [item for item in existing if item.status == "todo" and not item.locked_from_ai and item.priority < task.priority]
    locked_max = max((item.order_index for item in existing if item.locked_from_ai), default=-1)
    if candidates:
        return max(locked_max + 1, min(candidates, key=lambda item: (item.priority, item.order_index)).order_index)
    return (max((item.order_index for item in existing), default=-1) + 1)


def _insert_tasks(plan: Plan, tasks: list[PlanTask]) -> list[int]:
    """Insert new tasks by decision priority and renumber only unlocked queue positions."""
    positions: list[int] = []
    for task in sorted(tasks, key=lambda item: item.priority, reverse=True):
        position = _insert_order_index(plan, task)
        for existing in plan.tasks:
            if existing.order_index >= position and not existing.locked_from_ai:
                existing.order_index += 1
        task.order_index = position
        plan.tasks.append(task)
        positions.append(position)
    return positions


@router.get("/plans")
def list_plans(db: Session = Depends(get_db)) -> list[dict[str, object]]:
    plans = db.scalars(select(Plan).order_by(Plan.created_at.desc())).all()
    return [_plan_payload(plan, db) for plan in plans]


@router.get("/plans/target-impact")
def target_impact(db: Session = Depends(get_db)) -> dict[str, object]:
    return _target_impact_payload(db)


@router.get("/plans/{plan_id}")
def get_plan(plan_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="计划不存在")
    return _plan_payload(plan, db)


@router.get("/plans/{plan_id}/decisions")
def plan_decisions(plan_id: int, db: Session = Depends(get_db)) -> list[dict[str, object]]:
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="计划不存在")
    return [
        {
            "id": row.id,
            "decision_type": row.decision_type,
            "trigger_type": row.trigger_type,
            "trigger_summary": row.trigger_summary,
            "before": row.before_json,
            "after": row.after_json,
            "evidence_event_ids": row.evidence_event_ids_json,
            "reason": row.reason,
            "status": row.status,
            "confirmed_at": row.confirmed_at,
            "created_at": row.created_at,
        }
        for row in reversed(recent_learning_decisions(db, user_id=plan.user_id, plan_id=plan_id))
    ]


def _target_context(db: Session) -> dict[str, object]:
    user = db.scalar(select(User).limit(1))
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id)) if user else None
    program = db.get(SchoolProgram, goal.target_school_program_id) if goal and goal.target_school_program_id else None
    if not program or not program.yearly_records:
        return {"label": goal.target_major if goal else "当前目标", "subjects": [], "courses": set(), "machine_test": False}
    latest = max(program.yearly_records, key=lambda row: row.year)
    subjects = [str(value) for value in latest.exam_subjects_json]
    joined = " ".join(subjects)
    canonical = {"数据结构", "计算机组成原理", "操作系统", "计算机网络"}
    courses = canonical if "408" in joined else {course for course in canonical if course in joined}
    return {
        "label": f"{program.school.name} · {program.program_name}",
        "subjects": subjects,
        "courses": courses,
        "machine_test": bool(latest.machine_test_required),
    }


def _target_impact_payload(db: Session) -> dict[str, object]:
    target = _target_context(db)
    target_courses = sorted(str(course) for course in target.get("courses") or [])
    plan = db.scalar(select(Plan).where(Plan.status == "active"))
    task_rows = db.execute(
        select(PlanTask, Course.name).outerjoin(Course, Course.id == PlanTask.course_id)
        .where(PlanTask.plan_id == plan.id)
    ).all() if plan else []
    covered = sorted({course for _, course in task_rows if course and course in target_courses})
    relevant_count = sum(1 for _, course in task_rows if not target_courses or course in target_courses)
    return {
        "label": target["label"],
        "subjects": list(target.get("subjects") or []),
        "courses": target_courses,
        "machine_test": bool(target.get("machine_test")),
        "covered_courses": covered,
        "uncovered_courses": [course for course in target_courses if course not in covered],
        "relevant_task_count": relevant_count,
        "total_task_count": len(task_rows),
    }


def _generated_items(strategy: str = "balanced", target: dict[str, object] | None = None) -> list[PlannedItem]:
    definitions = [
        ("快速排序边界专项", 45, .92, "practice", "数据结构"),
        ("Cache 映射强化", 60, .88, "practice", "计算机组成原理"),
        ("进程同步复习", 50, .83, "review", "操作系统"),
        ("TCP 拥塞控制讲义", 40, .78, "reading", "计算机网络"),
        ("Dijkstra 代码实验", 75, .74, "lab", "数据结构"),
        ("本周错题复测", 60, .86, "review", "数据结构"),
        ("408 阶段模拟卷", 180, .70, "exam", "数据结构"),
    ]
    boosts = {
        "balanced": {},
        "recovery": {
            "快速排序边界专项": .08,
            "Cache 映射强化": .04,
            "进程同步复习": .08,
            "本周错题复测": .12,
            "408 阶段模拟卷": -.12,
        },
        "sprint": {
            "快速排序边界专项": -.18,
            "Dijkstra 代码实验": .10,
            "408 阶段模拟卷": .18,
            "TCP 拥塞控制讲义": .04,
            "本周错题复测": -.10,
            "进程同步复习": -.05,
        },
    }.get(strategy, {})
    target = target or {}
    target_courses = set(target.get("courses") or [])
    machine_test = bool(target.get("machine_test"))
    if machine_test:
        boosts = {**boosts, "Dijkstra 代码实验": boosts.get("Dijkstra 代码实验", 0) + .12}
    items = [
        PlannedItem(title, minutes, max(0.0, min(1.0, priority + boosts.get(title, 0))), task_type, course)
        for title, minutes, priority, task_type, course in definitions
    ]
    return [item for item in items if not target_courses or item.course_name in target_courses]


@router.post("/plans/generate")
def generate_plan(payload: GeneratePlanRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    target = _target_context(db)
    selected, buffer = fit_to_capacity(_generated_items(payload.strategy, target), payload.available_minutes)
    subjects = [str(value) for value in target["subjects"]]
    target_reason = f"目标项目：{target['label']}" + (f"；初试科目：{'、'.join(subjects)}" if subjects else "；按当前课程范围")
    diff = [
        {"id": f"new-{index}", "action": "add", "title": item.title,
         "estimated_minutes": item.estimated_minutes, "priority": item.priority,
         "task_type": item.task_type, "course": item.course_name,
         "reason": f"薄弱与高频知识优先；{target_reason}"}
        for index, item in enumerate(selected)
    ]
    if payload.preview:
        return {"status": "preview", "strategy": payload.strategy, "diff": diff, "planned_minutes": sum(item.estimated_minutes for item in selected),
                "capacity_minutes": int(payload.available_minutes * .85), "buffer_minutes": buffer,
                "basis": f"本地计划规则 + 确定性容量校验 + {target_reason}"}
    plan = db.scalar(select(Plan).where(Plan.status == "active"))
    if not plan:
        raise HTTPException(status_code=404, detail="活动计划不存在")
    courses = {course.name: course.id for course in db.scalars(select(Course)).all()}
    current_count = len(plan.tasks)
    new_tasks: list[PlanTask] = []
    for index, item in enumerate(selected):
        new_tasks.append(PlanTask(
            plan_id=plan.id, title=item.title, task_type=item.task_type,
            course_id=courses.get(item.course_name), estimated_minutes=item.estimated_minutes,
            due_at=datetime.now(timezone.utc) + timedelta(days=index // 2 + 1), priority=item.priority,
            status="todo", completion_criteria="完成并记录学习结果",
            notes=target_reason,
        ))
    inserted_positions = _insert_tasks(plan, new_tasks)
    db.add_all(new_tasks)
    evidence_ids = [item.id for item in recent_learning_evidence(db, user_id=plan.user_id, limit=10)]
    record_learning_decision(
        db,
        user_id=plan.user_id,
        plan_id=plan.id,
        decision_type="plan_generation",
        trigger_type="goal_and_capacity",
        trigger_summary=target_reason,
        before={"task_count": current_count},
        after={"created_tasks": [item.title for item in selected], "inserted_positions": inserted_positions,
               "planned_minutes": sum(item.estimated_minutes for item in selected)},
        evidence_event_ids=evidence_ids,
        reason="根据目标、当前课程范围、任务优先级和可用学习时长生成计划。",
    )
    db.commit()
    return {"status": "completed", "strategy": payload.strategy, "created": len(selected), "plan_id": plan.id}


@router.post("/plans/{plan_id}/adjust")
def adjust_plan(plan_id: int, payload: AdjustPlanRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    plan = db.get(Plan, plan_id)
    if not plan:
        raise HTTPException(status_code=404, detail="计划不存在")
    candidates = list(db.scalars(
        select(PlanTask).where(PlanTask.plan_id == plan_id, PlanTask.status == "todo", PlanTask.locked_from_ai.is_(False))
        .order_by(PlanTask.priority)
        .limit(2)
    ).all())
    diff = [
        {"id": str(task.id), "action": "reschedule", "title": task.title,
         "old_due_at": task.due_at, "new_due_at": task.due_at + timedelta(days=2) if task.due_at else None,
         "reason": payload.trigger}
        for task in candidates
    ]
    if payload.preview:
        return {"status": "preview", "diff": diff, "locked_tasks_unchanged": True}
    accepted = set(payload.accept_ids)
    before_due_at = {task.id: task.due_at.isoformat() if task.due_at else None for task in candidates}
    changed = 0
    for task in candidates:
        if str(task.id) in accepted and task.due_at:
            task.due_at += timedelta(days=2)
            changed += 1
    if changed:
        evidence_ids = [item.id for item in recent_learning_evidence(db, user_id=plan.user_id, limit=10)]
        record_learning_decision(
            db,
            user_id=plan.user_id,
            plan_id=plan.id,
            decision_type="plan_adjustment",
            trigger_type="user_or_learning_feedback",
            trigger_summary=payload.trigger,
            before={"task_ids": [task.id for task in candidates], "due_at": [before_due_at[task.id] for task in candidates]},
            after={"accepted_task_ids": [task.id for task in candidates if str(task.id) in accepted],
                   "due_at": [task.due_at.isoformat() if task.due_at else None for task in candidates]},
            evidence_event_ids=evidence_ids,
            reason="根据触发说明对未锁定任务进行顺延，保留用户确认范围内的变更。",
        )
    db.commit()
    return {"status": "completed", "changed": changed}


@router.post("/tasks")
def create_task(payload: TaskCreate, db: Session = Depends(get_db)) -> dict[str, object]:
    if not db.get(Plan, payload.plan_id):
        raise HTTPException(status_code=404, detail="计划不存在")
    order = len(db.scalars(select(PlanTask).where(PlanTask.plan_id == payload.plan_id)).all())
    task = PlanTask(**payload.model_dump(), order_index=order, status="todo")
    db.add(task); db.commit(); db.refresh(task)
    return _task_payload(task)


@router.put("/tasks/{task_id}")
def update_task(task_id: int, payload: TaskUpdate, db: Session = Depends(get_db)) -> dict[str, object]:
    task = db.get(PlanTask, task_id)
    if not task:
        raise HTTPException(status_code=404, detail="任务不存在")
    for key, value in payload.model_dump(exclude_none=True).items():
        setattr(task, key, value)
    db.commit(); db.refresh(task)
    return _task_payload(task)


@router.post("/tasks/{task_id}/start-timer")
def start_timer(task_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    task = db.get(PlanTask, task_id); user = db.scalar(select(User).limit(1))
    if not task or not user:
        raise HTTPException(status_code=404, detail="任务不存在")
    existing = db.scalar(select(StudySession).where(StudySession.task_id == task_id, StudySession.ended_at.is_(None)))
    if existing:
        return {"session_id": existing.id, "status": "running", "started_at": existing.started_at}
    session = StudySession(user_id=user.id, task_id=task.id, course_id=task.course_id,
                           started_at=datetime.now(timezone.utc), activity_type=task.task_type,
                           metadata_json={"source": "timer"})
    task.status = "doing"; db.add(session); db.commit(); db.refresh(session)
    return {"session_id": session.id, "status": "running", "started_at": session.started_at}


@router.post("/tasks/{task_id}/stop-timer")
def stop_timer(task_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    session = db.scalar(select(StudySession).where(StudySession.task_id == task_id, StudySession.ended_at.is_(None)))
    task = db.get(PlanTask, task_id)
    if not session or not task:
        raise HTTPException(status_code=404, detail="没有运行中的计时")
    now = datetime.now(timezone.utc); started = session.started_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    session.ended_at = now; session.duration_seconds = max(1, int((now - started).total_seconds()))
    task.actual_minutes += max(1, round(session.duration_seconds / 60)); db.commit()
    return {"session_id": session.id, "status": "stopped", "duration_seconds": session.duration_seconds}
