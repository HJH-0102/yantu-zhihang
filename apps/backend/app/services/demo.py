import re
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.services.official_school_import import ensure_official_school_data
from app.services.curriculum import ensure_408_curriculum
from app.services.open_textbook import ensure_open_textbook
from app.services.question_bank_importer import bundled_question_bank_path, ensure_curated_question_bank

from app.models import (
    AppSetting,
    Chapter,
    Course,
    KnowledgeEdge,
    KnowledgePoint,
    MasteryState,
    Notification,
    Plan,
    PlanTask,
    ProfileDimension,
    ProfileEvidence,
    AdmissionYearRecord,
    DataSource,
    FieldEvidence,
    FormulaCard,
    StudyNote,
    Attempt,
    Exam,
    ExamQuestion,
    PracticeSession,
    Question,
    QuestionKnowledgePoint,
    WrongRecord,
    CodeLab,
    ChatMessage,
    ChatSession,
    DataChangeEvent,
    LearningDecision,
    LearningEvidenceEvent,
    ProfileHistory,
    School,
    SchoolProgram,
    StudySession,
    User,
    UserGoal,
)

COURSE_DATA = {
    "数据结构": ["线性表", "栈与队列", "树与二叉树", "图", "排序与查找"],
    "计算机组成原理": ["数据表示", "存储系统", "指令系统", "中央处理器", "输入输出"],
    "操作系统": ["进程与线程", "处理机调度", "同步与互斥", "内存管理", "文件系统"],
    "计算机网络": ["体系结构", "数据链路层", "网络层", "传输层", "应用层"],
}

KNOWLEDGE_SUFFIXES = ["核心概念", "典型算法", "复杂度与性能", "常见易错点"]


def _ensure_user(db: Session) -> User:
    user = db.scalar(select(User).where(User.demo_mode.is_(True)))
    if user:
        return user
    user = User(nickname="小研", demo_mode=True)
    db.add(user)
    db.flush()
    db.add(
        UserGoal(
            user_id=user.id,
            exam_year=2027,
            target_major="计算机技术",
            target_regions_json=["华南"],
            risk_preference="均衡",
            daily_study_hours=5,
            expected_score=330,
        )
    )
    return user


def _ensure_settings(db: Session) -> None:
    defaults = {
        "onboarding.completed": True,
        "appearance.theme": "light",
        "ai.provider": "deepseek",
        "deepseek.model": "deepseek-v4-flash",
        "deepseek.base_url": "https://api.deepseek.com",
        "xfyun_spark.model": "spark-x",
        "xfyun_spark.base_url": "https://spark-api-open.xf-yun.com/x2/",
        "mastery.parameters": {
            "history_weight": 0.75,
            "quality_weight": 0.25,
            "max_single_drop": 0.15,
        },
    }
    existing = set(db.scalars(select(AppSetting.key)).all())
    for key, value in defaults.items():
        if key not in existing:
            db.add(AppSetting(key=key, value_json=value))
    spark_model = db.scalar(select(AppSetting).where(AppSetting.key == "xfyun_spark.model"))
    if spark_model and str(spark_model.value_json).strip().lower().replace("-", " ") in {"x2", "spark x", "spark-x"}:
        spark_model.value_json = "spark-x"
    spark_url = db.scalar(select(AppSetting).where(AppSetting.key == "xfyun_spark.base_url"))
    if spark_url and str(spark_url.value_json).endswith("/x2/chat/completions"):
        spark_url.value_json = "https://spark-api-open.xf-yun.com/x2/"
    deepseek_model = db.scalar(select(AppSetting).where(AppSetting.key == "deepseek.model"))
    if deepseek_model and str(deepseek_model.value_json).strip().lower() in {"deepseek-chat", "deepseek-reasoner"}:
        deepseek_model.value_json = "deepseek-v4-flash"


def _ensure_profile(db: Session, user: User) -> None:
    if db.scalar(select(func.count(ProfileDimension.id)).where(ProfileDimension.user_id == user.id)):
        return
    dimensions = [
        ("politics", "政治", 56, 0.72, "用户自评与学习计划"),
        ("english", "英语", 62, 0.78, "最近 20 次词汇与阅读练习"),
        ("math", "数学", 59, 0.74, "用户自评与章节测试"),
        ("professional", "专业课基础", 64, 0.88, "64 次答题与 18 条学习记录"),
        ("coding", "代码能力", 71, 0.82, "12 次代码提交"),
        ("execution", "学习执行力", 78, 0.91, "近 30 天计划执行记录"),
        ("memory", "记忆稳定度", 59, 0.76, "8 次延迟复测"),
        ("focus", "专注稳定度", 68, 0.69, "学习计时记录"),
    ]
    for key, label, value, confidence, evidence in dimensions:
        dimension = ProfileDimension(
            user_id=user.id,
            key=key,
            value_json={"label": label, "score": value, "trend": 2 if value >= 60 else -1},
            confidence=confidence,
        )
        db.add(dimension)
        db.flush()
        db.add_all(
            [
                ProfileEvidence(
                    dimension_id=dimension.id,
                    source_type="learning_record",
                    source_id=f"demo-{key}-1",
                    description=evidence,
                    weight=0.7,
                ),
                ProfileEvidence(
                    dimension_id=dimension.id,
                    source_type="user_self_assessment",
                    source_id=f"demo-{key}-2",
                    description=f"小研对{label}的首次自评",
                    weight=0.3,
                ),
            ]
        )


def _ensure_courses(db: Session, user: User) -> list[Course]:
    courses = db.scalars(select(Course).order_by(Course.id)).all()
    if courses:
        return list(courses)
    palette = ["#5b8cff", "#43c59e", "#e6a84a", "#ef6a74"]
    all_points: list[KnowledgePoint] = []
    for course_index, (course_name, chapter_names) in enumerate(COURSE_DATA.items()):
        course = Course(
            name=course_name,
            category="408",
            exam_subject_code="408",
            color=palette[course_index],
            icon="cpu" if course_index else "binary-tree",
        )
        db.add(course)
        db.flush()
        for chapter_index, chapter_name in enumerate(chapter_names):
            chapter = Chapter(course_id=course.id, title=chapter_name, order_index=chapter_index)
            db.add(chapter)
            db.flush()
            for point_index, suffix in enumerate(KNOWLEDGE_SUFFIXES):
                point = KnowledgePoint(
                    course_id=course.id,
                    chapter_id=chapter.id,
                    name=f"{chapter_name}：{suffix}",
                    definition=f"{chapter_name}中关于{suffix}的知识内容。",
                    importance=round(0.55 + ((chapter_index + point_index) % 5) * 0.1, 2),
                    difficulty=round(0.4 + ((chapter_index * 2 + point_index) % 5) * 0.1, 2),
                    exam_frequency=round(0.5 + ((chapter_index + point_index * 2) % 5) * 0.1, 2),
                    source_summary="408 课程资料 · 2026",
                )
                db.add(point)
                db.flush()
                all_points.append(point)
                mastery = 0.48 + ((len(all_points) * 7) % 31) / 100
                db.add(
                    MasteryState(
                        user_id=user.id,
                        knowledge_point_id=point.id,
                        mastery=mastery,
                        confidence=0.65,
                        last_practiced_at=datetime.now(timezone.utc) - timedelta(days=len(all_points) % 10),
                        next_review_at=datetime.now(timezone.utc) + timedelta(days=3),
                        attempt_count=2 + len(all_points) % 8,
                        correct_count=1 + len(all_points) % 5,
                    )
                )
    for index in range(120):
        source = all_points[index % len(all_points)]
        target = all_points[(index + 1 + index // len(all_points)) % len(all_points)]
        db.add(
            KnowledgeEdge(
                source_point_id=source.id,
                target_point_id=target.id,
                relation_type="prerequisite" if index < 79 else "related",
                weight=0.8,
                source_type="demo",
            )
        )
    return list(db.scalars(select(Course).order_by(Course.id)).all())


def _ensure_plan(db: Session, user: User, courses: list[Course]) -> None:
    if db.scalar(select(func.count(Plan.id)).where(Plan.user_id == user.id)):
        return
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id))
    plan = Plan(
        user_id=user.id,
        title="2027 计算机考研完整计划",
        start_date=date.today() - timedelta(days=30),
        end_date=date(2027, 12, 20),
        status="active",
        source_type="initial_dataset",
        target_goal_id=goal.id if goal else None,
    )
    db.add(plan)
    db.flush()
    titles = [
        "完成快速排序专项练习", "复习进程调度与死锁", "阅读 TCP 可靠传输讲义",
        "完成 Cache 地址映射练习", "整理二叉树遍历笔记", "复测页面置换算法",
        "完成 Dijkstra 代码实验", "复习流水线冲突", "练习子网划分",
        "阶段错题回顾", "408 周测", "整理本周知识卡片",
    ]
    now = datetime.now(timezone.utc)
    for index, title in enumerate(titles):
        course = courses[index % len(courses)]
        local_day = datetime.now(ZoneInfo("Asia/Shanghai")).date() + timedelta(days=index // 3)
        due = datetime.combine(local_day, time(20, 0), tzinfo=ZoneInfo("Asia/Shanghai")).astimezone(timezone.utc)
        db.add(
            PlanTask(
                plan_id=plan.id,
                title=title,
                task_type=["practice", "review", "reading", "lab"][index % 4],
                course_id=course.id,
                estimated_minutes=30 + (index % 4) * 15,
                actual_minutes=25 if index == 1 else 0,
                due_at=due,
                priority=0.9 if index in {0, 3} else 0.6,
                status="doing" if index == 1 else ("done" if index in {4, 8} else "todo"),
                completion_criteria="完成内容并提交一条学习记录",
                order_index=index,
            )
        )
    for day_offset in range(7):
        course = courses[day_offset % len(courses)]
        duration = 5400 + day_offset * 420
        started = now - timedelta(days=6 - day_offset, hours=3)
        db.add(
            StudySession(
                user_id=user.id,
                course_id=course.id,
                started_at=started,
                ended_at=started + timedelta(seconds=duration),
                duration_seconds=duration,
                activity_type="study",
                metadata_json={"demo": True},
            )
        )

def _ensure_dachuang_evidence(db: Session, user: User, courses: list[Course]) -> None:
    """Seed one auditable diagnosis-to-path-to-memory chain for the local demo."""
    evidence_count = db.scalar(select(func.count(LearningEvidenceEvent.id)).where(LearningEvidenceEvent.user_id == user.id)) or 0
    decision_count = db.scalar(select(func.count(LearningDecision.id)).where(LearningDecision.user_id == user.id)) or 0
    history_count = db.scalar(select(func.count(ProfileHistory.id)).where(ProfileHistory.user_id == user.id)) or 0
    if evidence_count and decision_count and history_count:
        return
    plan = db.scalar(select(Plan).where(Plan.user_id == user.id, Plan.status == "active").order_by(Plan.id))
    tasks = list(db.scalars(select(PlanTask).where(PlanTask.plan_id == plan.id).order_by(PlanTask.order_index).limit(4)).all()) if plan else []
    course = courses[0] if courses else db.scalar(select(Course).order_by(Course.id))
    point = db.scalar(select(KnowledgePoint).where(KnowledgePoint.course_id == course.id).order_by(KnowledgePoint.id)) if course else None
    now = datetime.now(timezone.utc)
    if not evidence_count:
        events = [
            LearningEvidenceEvent(user_id=user.id, source_type="practice_attempt", source_id="demo-practice-1", course_id=course.id if course else None, knowledge_point_id=point.id if point else None, task_id=tasks[0].id if tasks else None, summary="练习作答错误，掌握度 62%→54%", payload_json={"demo": True, "correct": False, "score": 0.4, "hint_level": 1}, confidence=.9, occurred_at=now - timedelta(days=2)),
            LearningEvidenceEvent(user_id=user.id, source_type="task_completion", source_id="demo-task-1", course_id=course.id if course else None, knowledge_point_id=point.id if point else None, task_id=tasks[0].id if tasks else None, summary="完成一次错题复盘任务，用时 35 分钟", payload_json={"demo": True, "actual_minutes": 35, "task_type": "review"}, confidence=1.0, occurred_at=now - timedelta(days=1)),
            LearningEvidenceEvent(user_id=user.id, source_type="profile_dialogue", source_id="demo-profile-1", course_id=course.id if course else None, knowledge_point_id=point.id if point else None, summary="画像对话识别出连续阅读长讲义时专注度下降", payload_json={"demo": True, "dimension_keys": ["focus"], "updates": [{"key": "focus", "old_score": 68, "new_score": 64}]}, confidence=.82, occurred_at=now),
        ]
        db.add_all(events)
        db.flush()
        evidence = events
    else:
        evidence = list(db.scalars(select(LearningEvidenceEvent).where(LearningEvidenceEvent.user_id == user.id).order_by(LearningEvidenceEvent.id)).all())
    if not history_count:
        db.add(ProfileHistory(user_id=user.id, dimension_key="focus", old_value_json={"label": "专注稳定度", "score": 68, "trend": 1}, new_value_json={"label": "专注稳定度", "score": 64, "trend": -1}, reason="基于练习、任务完成和画像对话三类学习证据形成的演示记录", source_type="demo_evidence_chain"))
    if not decision_count:
        ids = [item.id for item in evidence[-3:] if item.id is not None]
        db.add_all([
            LearningDecision(user_id=user.id, plan_id=plan.id if plan else None, decision_type="plan_adjustment", trigger_type="practice_attempt", trigger_summary="连续练习错误后提高专业课复习优先级", before_json={"demo": True, "priority_focus": "平均安排"}, after_json={"demo": True, "priority_focus": "快速排序专项复习", "inserted_position": 0}, evidence_event_ids_json=ids, reason="根据练习错误和专注度变化，将高风险知识点前置。", status="applied", confirmed_at=now - timedelta(hours=12)),
            LearningDecision(user_id=user.id, plan_id=plan.id if plan else None, decision_type="reflection", trigger_type="profile_dialogue", trigger_summary="复盘长讲义学习时的专注度变化", before_json={"demo": True, "latest_evidence_id": ids[-1] if ids else None}, after_json={"demo": True, "suggested_actions": ["拆分讲义阅读", "完成一组同类练习"], "writeback_required": True}, evidence_event_ids_json=ids, reason="反思建议仅供确认，不直接越权修改计划。", status="proposed"),
        ])

def _repair_seeded_plan_timezone(db: Session) -> None:
    tasks = db.scalars(
        select(PlanTask).join(Plan, Plan.id == PlanTask.plan_id).where(Plan.source_type.in_(["initial_dataset", "mock_ai"]))
    ).all()
    for task in tasks:
        if task.due_at and task.due_at.hour == 20:
            task.due_at -= timedelta(hours=8)


def _repair_inferred_task_completion_time(db: Session) -> None:
    legacy_sessions = [
        session for session in db.scalars(select(StudySession)).all()
        if isinstance(session.metadata_json, dict)
        and session.metadata_json.get("source") == "task_completion"
    ]
    if not legacy_sessions:
        return
    affected_task_ids = {session.task_id for session in legacy_sessions if session.task_id}
    for session in legacy_sessions:
        db.delete(session)
    db.flush()
    for task_id in affected_task_ids:
        task = db.get(PlanTask, task_id)
        if not task:
            continue
        recorded_seconds = int(db.scalar(select(func.coalesce(func.sum(StudySession.duration_seconds), 0)).where(
            StudySession.task_id == task_id,
            StudySession.ended_at.is_not(None),
        )) or 0)
        task.actual_minutes = round(recorded_seconds / 60)


def _ensure_schools(db: Session) -> None:
    if db.scalar(select(func.count(School.id))):
        return
    schools = [
        ("南海科技大学", "广东", "深圳", "研究型", 346, 82, 18000, 0.45, 14),
        ("珠江工业大学", "广东", "广州", "双一流", 332, 96, 16000, 0.35, 12),
        ("海滨信息大学", "福建", "厦门", "行业特色", 322, 110, 12000, 0.30, 8),
        ("岭南理工大学", "广东", "佛山", "省属重点", 312, 125, 10000, 0.25, 5),
        ("琼州大学", "海南", "海口", "综合类", 300, 138, 8000, 0.25, 4),
        ("东湾师范大学", "广西", "北海", "师范类", 337, 58, 14000, 0.50, 18),
    ]
    now = datetime.now(timezone.utc)
    for index, (name, province, city, level, base_line, enrollment, tuition, interview, exemption) in enumerate(schools):
        school = School(
            name=name,
            province=province,
            city=city,
            level=level,
            tags_json=["本地参考院校", "本地参考数据", "计算机"],
            demo_data=True,
        )
        db.add(school)
        db.flush()
        program = SchoolProgram(
            school_id=school.id,
            college="计算机与人工智能学院",
            program_code="085404",
            program_name="计算机技术",
            degree_type="专硕",
            study_mode="全日制",
            region_group="华南",
        )
        db.add(program)
        db.flush()
        for year_index, year in enumerate((2024, 2025, 2026)):
            source = DataSource(
                title=f"{name} {year} 年计算机技术招生数据（本地参考）",
                source_type="demo_dataset",
                file_path=f"demo-data/schools/{school.id}-{year}.json",
                published_at=date(year, 6, 1),
                imported_at=now,
                hash=f"demo-school-{school.id}-{year}",
                official_level="demo",
                metadata_json={"demo": True, "disclaimer": "本地参考院校，不作为官方信息"},
            )
            db.add(source)
            db.flush()
            score_line = base_line + (-3 + year_index * 2) + (index % 2)
            count = enrollment + (-6 + year_index * 3) * (1 if index % 2 == 0 else -1)
            record = AdmissionYearRecord(
                program_id=program.id,
                year=year,
                exam_subjects_json=["101 思想政治理论", "204 英语（二）", "302 数学（二）", "408 计算机学科专业基础"],
                planned_enrollment=count,
                actual_enrollment=count - 2,
                recommendation_exemption_count=exemption + year_index,
                transfer_count=max(0, 12 - index * 2),
                tuition=tuition,
                duration_years=3.0,
                interview_weight=interview,
                machine_test_required=index in {0, 1, 5},
                score_line=score_line,
                admitted_min_score=score_line + 4,
                admitted_avg_score=score_line + 18,
                admitted_max_score=score_line + 42,
                status="demo",
                completeness_score=0.92 - index * 0.025,
                source_id=source.id,
            )
            db.add(record)
            db.flush()
            db.add(
                FieldEvidence(
                    source_id=source.id,
                    entity_type="admission_year_record",
                    entity_id=record.id,
                    field_name="score_line",
                    value_json=score_line,
                    page_number=1,
                    text_excerpt=f"{year} 年复试基本线 {score_line} 分（本地参考数据）",
                    confidence=1.0,
                )
            )


def _ensure_formula_cards(db: Session, user: User, courses: list[Course]) -> None:
    if db.scalar(select(func.count(FormulaCard.id))):
        return
    formulas = [
        ("平均查找长度", r"ASL=\sum_{i=1}^{n}P_iC_i"),
        ("二叉树节点关系", r"n_0=n_2+1"),
        ("哈夫曼带权路径", r"WPL=\sum_{i=1}^{n}w_il_i"),
        ("排序下界", r"\Omega(n\log_2 n)"),
        ("Cache 命中时间", r"T_a=HT_c+(1-H)T_m"),
        ("CPU 执行时间", r"T=IC\times CPI\times T_c"),
        ("流水线加速比", r"S_k=\frac{kn}{k+n-1}"),
        ("存储容量", r"C=2^n\times m"),
        ("周转时间", r"T_i=T_{finish}-T_{arrival}"),
        ("带权周转时间", r"W_i=\frac{T_i}{T_{service}}"),
        ("页面有效访问时间", r"EAT=(1-p)t_m+p(t_f+t_m)"),
        ("银行家剩余需求", r"Need=Max-Allocation"),
        ("信道利用率", r"U=\frac{T_d}{T_d+RTT+T_a}"),
        ("香农公式", r"C=W\log_2(1+S/N)"),
        ("奈奎斯特公式", r"C=2W\log_2 V"),
        ("子网主机数", r"N=2^h-2"),
        ("CRC 余数", r"R(x)=M(x)x^r\bmod G(x)"),
        ("TCP 估计 RTT", r"RTT_s=(1-\alpha)RTT_s+\alpha RTT_m"),
        ("Dijkstra 松弛", r"d[v]=\min(d[v],d[u]+w(u,v))"),
        ("树高范围", r"\lceil\log_2(n+1)\rceil\le h\le n"),
    ]
    points = db.scalars(select(KnowledgePoint).order_by(KnowledgePoint.id).limit(20)).all()
    for index, (title, latex) in enumerate(formulas):
        point = points[index]
        db.add(FormulaCard(
            course_id=point.course_id, chapter_id=point.chapter_id, knowledge_point_id=point.id,
            title=title, latex=latex, explanation=f"{title}的公式说明。",
            variables_json={"n": "问题规模", "T": "时间"}, conditions="使用前确认变量定义与适用模型。",
            common_mistakes="忽略边界条件或单位。", memory_state="learning",
        ))
    db.add(StudyNote(user_id=user.id, course_id=courses[0].id, title="快速排序学习笔记",
                     content_markdown="# 快速排序\n\n注意递归边界和枢轴位置。", source_type="demo", pinned=True))


def _ensure_questions_legacy(db: Session, user: User) -> None:
    if db.scalar(select(func.count(Question.id))):
        return
    points = list(db.scalars(select(KnowledgePoint).order_by(KnowledgePoint.id)).all())
    questions: list[Question] = []
    types = ["single_choice", "multiple_choice", "true_false", "short_answer"]
    for index in range(120):
        point = points[index % len(points)]
        question_type = "single_choice"
        options = [
            f"{point.name}需要结合定义、适用条件和边界情况综合判断",
            f"{point.name}在任何输入下都具有相同的时间与空间开销",
            f"{point.name}只需记住结论，不必理解前置知识",
            f"{point.name}与本章其他知识点之间不存在依赖关系",
        ]
        answer = "A"
        question = Question(
            course_id=point.course_id, chapter_id=point.chapter_id, type=question_type,
            stem=f"关于“{point.name}”，下列说法正确的是？",
            options_json=options, answer_json=answer,
            explanation=(
                f"正确答案为 A。{point.name}不能脱离定义域、适用条件和边界情况机械判断。"
                "选项 B 将复杂度或行为绝对化，忽略输入规模与数据分布；"
                "选项 C 忽略了原理与前置知识，无法迁移到变式题；"
                "选项 D 否认知识点之间的依赖关系。作答时应先定位核心定义，再检查适用条件和反例。"
            ),
            difficulty=round(0.3 + (index % 7) * 0.1, 1), source_type="demo_course_pack",
            source_year=2026, generated_by_ai=False, verification_status="verified", confidence=0.95,
        )
        db.add(question); db.flush(); questions.append(question)
        db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=point.id, weight=1.0))
    session = PracticeSession(
        user_id=user.id, mode="demo_history", started_at=datetime.now(timezone.utc) - timedelta(days=7),
        ended_at=datetime.now(timezone.utc) - timedelta(days=7, hours=-1), status="completed",
        settings_json={"question_ids": [question.id for question in questions[:20]]},
    )
    db.add(session); db.flush()
    for index, question in enumerate(questions[:20]):
        attempt = Attempt(
            session_id=session.id, question_id=question.id, answer_json="A", correct=False,
            score=0, duration_seconds=45 + index, hint_level=index % 3,
            submitted_at=datetime.now(timezone.utc) - timedelta(days=7),
        )
        db.add(attempt); db.flush()
        db.add(WrongRecord(
            user_id=user.id, question_id=question.id, attempt_id=attempt.id,
            error_type=["概念错误", "审题错误", "记忆错误", "方法选择错误"][index % 4],
            root_cause="对关键概念的适用条件掌握不完整", review_status="pending",
            next_review_at=datetime.now(timezone.utc) + timedelta(days=index % 5 + 1), wrong_count=1 + index % 3,
        ))
    for exam_index in range(2):
        exam = Exam(
            title=f"408 全真模拟卷 {exam_index + 1}", course_scope_json=list({question.course_id for question in questions}),
            duration_minutes=180, total_score=150, status="published",
            settings_json={"demo": True, "autosave_seconds": 10},
        )
        db.add(exam); db.flush()
        for order, question in enumerate(questions[exam_index * 20 : exam_index * 20 + 20]):
            db.add(ExamQuestion(exam_id=exam.id, question_id=question.id, score=7.5, order_index=order))


def _ensure_questions(db: Session, user: User) -> None:
    """Keep legacy demo questions and guarantee three questions per lesson."""
    _ensure_questions_legacy(db, user)
    example_stem = "向空二叉搜索树依次插入 4、2、6、1、3。写出中序遍历结果，并说明遍历的时间复杂度。"
    data_course = db.scalar(select(Course).where(Course.name == "数据结构"))
    if data_course and not db.scalar(select(Question.id).where(Question.stem == example_stem)):
        db.add(Question(
            course_id=data_course.id, type="short_answer", stem=example_stem,
            options_json=[], answer_json="1、2、3、4、6；时间复杂度 O(n)。",
            explanation="中序遍历依次访问左子树、根节点和右子树，每个节点只访问一次。",
            difficulty=.4, source_type="curriculum_seed", generated_by_ai=False,
            verification_status="verified",
        ))
    lesson_points = db.scalars(
        select(KnowledgePoint)
        .join(Chapter, Chapter.id == KnowledgePoint.chapter_id)
        .where(Chapter.parent_id.is_not(None))
        .order_by(KnowledgePoint.id)
    ).all()
    for point in lesson_points:
        existing = db.scalar(select(func.count(Question.id)).where(Question.chapter_id == point.chapter_id)) or 0
        for offset in range(max(0, 3 - int(existing))):
            number = int(existing) + offset + 1
            options = [
                f"先定义{point.name}的核心概念，再检查适用条件和边界",
                f"只记忆结论，不需要分析题干中的前置条件",
                f"无论输入规模和场景如何变化，都可以直接套用同一结论",
                f"可以忽略它与相邻知识点之间的依赖关系",
            ]
            question = Question(
                course_id=point.course_id, chapter_id=point.chapter_id, type="single_choice",
                stem=f"【{point.name}·课时训练 {number}】下列做法最符合 408 解题要求的是？",
                options_json=options, answer_json="A",
                explanation=(
                    f"正确答案为 A。{point.name}的判断不能脱离定义、适用条件和边界。"
                    "其余选项分别忽略前置知识、输入约束或知识点之间的联系。"
                ),
                difficulty=round(min(.85, .42 + offset * .12), 2),
                source_type="curriculum_seed", source_year=2026,
                generated_by_ai=False, verification_status="verified", confidence=.9,
            )
            db.add(question)
            db.flush()
            db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=point.id, weight=1.0))
    db.flush()


def _repair_placeholder_questions(db: Session) -> None:
    rows = list(db.scalars(select(Question).where(Question.source_type == "demo_course_pack")).all())
    for question in rows:
        link = db.scalar(select(QuestionKnowledgePoint).where(QuestionKnowledgePoint.question_id == question.id))
        point = db.get(KnowledgePoint, link.knowledge_point_id) if link else None
        name = point.name if point else "当前知识点"
        question.type = "single_choice"
        question.stem = f"关于“{name}”，下列说法正确的是？"
        question.options_json = [
            f"{name}需要结合定义、适用条件和边界情况综合判断",
            f"{name}在任何输入下都具有相同的时间与空间开销",
            f"{name}只需记住结论，不必理解前置知识",
            f"{name}与本章其他知识点之间不存在依赖关系",
        ]
        question.answer_json = "A"
        question.explanation = (
            f"正确答案为 A。{name}不能脱离定义域、适用条件和边界情况机械判断。"
            "选项 B 将复杂度或行为绝对化；选项 C 忽略原理与前置知识；"
            "选项 D 否认知识点依赖。应先定位核心定义，再检查适用条件、边界输入和反例。"
        )


def _format_compact_c_source(source: str) -> str:
    """Make compact seeded C examples readable without changing their tokens."""
    if source.count("\n") >= 8:
        return source
    lines: list[str] = []
    current: list[str] = []
    indent = 0
    paren_depth = 0
    in_string = False
    escaped = False

    def flush() -> None:
        text = "".join(current).strip()
        if text:
            lines.append("    " * indent + text)
        current.clear()

    for char in source:
        if in_string:
            current.append(char)
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
            current.append(char)
        elif char == "(":
            paren_depth += 1
            current.append(char)
        elif char == ")":
            paren_depth = max(0, paren_depth - 1)
            current.append(char)
        elif char == "{":
            current.append(" {")
            flush()
            indent += 1
        elif char == "}":
            flush()
            indent = max(0, indent - 1)
            current.append("}")
            next_char = ""
            if next_char:
                pass
        elif char == ";" and paren_depth == 0:
            current.append(char)
            flush()
        elif char == "\n":
            flush()
        else:
            current.append(char)
    flush()
    formatted = "\n".join(lines).replace("\n}", "\n}\n")
    formatted = re.sub(r"}\s+(?!(?:else|while)\b)", "}\n", formatted)
    normalized: list[str] = []
    level = 0
    for line in formatted.splitlines():
        text = line.strip()
        if not text:
            if normalized and normalized[-1] != "":
                normalized.append("")
            continue
        display_level = max(0, level - 1) if text.startswith("}") else level
        normalized.append("    " * display_level + text)
        level = max(0, level + text.count("{") - text.count("}"))
    return "\n".join(normalized).strip() + "\n"


def _ensure_code_labs(db: Session) -> None:
    points = list(db.scalars(select(KnowledgePoint).order_by(KnowledgePoint.id).limit(12)).all())
    catalog = [
        {
            "title": "快速排序实现", "description": "读取整数序列，实现原地快速排序并处理重复值。先运行初始版本，再尝试比较不同枢轴策略。",
            "language": "python", "file": "main.py", "complexity": "平均 O(n log n)，最坏 O(n²)",
            "source": """def quick_sort(values, left, right):
    if left >= right:
        return
    pivot = values[right]
    boundary = left
    for index in range(left, right):
        if values[index] <= pivot:
            values[boundary], values[index] = values[index], values[boundary]
            boundary += 1
    values[boundary], values[right] = values[right], values[boundary]
    quick_sort(values, left, boundary - 1)
    quick_sort(values, boundary + 1, right)

values = list(map(int, input().split()))
quick_sort(values, 0, len(values) - 1)
print(*values)
""",
            "tests": [{"name": "乱序序列", "input": "5 3 8 1 2\n", "expected": "1 2 3 5 8"}, {"name": "重复值", "input": "4 2 4 2 1\n", "expected": "1 2 2 4 4"}],
        },
        {
            "title": "二分查找边界", "description": "在有序数组中查找目标第一次出现的位置，重点处理重复元素和目标不存在的情况。",
            "language": "python", "file": "main.py", "complexity": "O(log n)",
            "source": """values = list(map(int, input().split()))
target = int(input())
left, right, answer = 0, len(values) - 1, -1
while left <= right:
    middle = (left + right) // 2
    if values[middle] >= target:
        if values[middle] == target:
            answer = middle
        right = middle - 1
    else:
        left = middle + 1
print(answer)
""",
            "tests": [{"name": "重复值取首个", "input": "1 2 2 2 5\n2\n", "expected": "1"}, {"name": "目标不存在", "input": "1 3 5 7\n4\n", "expected": "-1"}],
        },
        {
            "title": "C 语言归并排序", "description": "使用辅助数组完成稳定归并排序，理解分治、合并和内存开销之间的关系。",
            "language": "c", "file": "main.c", "complexity": "O(n log n)，额外空间 O(n)",
            "source": """#include <stdio.h>
#include <stdlib.h>

void merge_sort(int *a, int *tmp, int left, int right) {
    if (left >= right) return;
    int mid = (left + right) / 2;
    merge_sort(a, tmp, left, mid);
    merge_sort(a, tmp, mid + 1, right);
    int i = left, j = mid + 1, k = left;
    while (i <= mid && j <= right) tmp[k++] = a[i] <= a[j] ? a[i++] : a[j++];
    while (i <= mid) tmp[k++] = a[i++];
    while (j <= right) tmp[k++] = a[j++];
    for (i = left; i <= right; ++i) a[i] = tmp[i];
}

int main(void) {
    int n;
    if (scanf("%d", &n) != 1 || n <= 0 || n > 100000) return 1;
    int *a = malloc((size_t)n * sizeof(int));
    int *tmp = malloc((size_t)n * sizeof(int));
    for (int i = 0; i < n; ++i) scanf("%d", &a[i]);
    merge_sort(a, tmp, 0, n - 1);
    for (int i = 0; i < n; ++i) printf("%d%c", a[i], i + 1 == n ? '\\n' : ' ');
    free(a); free(tmp); return 0;
}
""",
            "tests": [{"name": "基础排序", "input": "5\n5 2 8 1 3\n", "expected": "1 2 3 5 8"}],
        },
        {
            "title": "C++ 单链表反转", "description": "读取链表节点，使用迭代指针完成原地反转，观察 next 指针修改顺序。",
            "language": "cpp", "file": "main.cpp", "complexity": "O(n)，额外空间 O(1)",
            "source": """#include <iostream>
using namespace std;
struct Node { int value; Node *next; };

int main() {
    int n; if (!(cin >> n) || n <= 0 || n > 100000) return 1;
    Node *head = nullptr, *tail = nullptr;
    for (int i = 0; i < n; ++i) { int value; cin >> value; Node *node = new Node{value, nullptr}; if (!head) head = node; else tail->next = node; tail = node; }
    Node *previous = nullptr, *current = head;
    while (current) { Node *next = current->next; current->next = previous; previous = current; current = next; }
    for (Node *node = previous; node; node = node->next) cout << node->value << (node->next ? ' ' : '\\n');
    while (previous) { Node *next = previous->next; delete previous; previous = next; }
}
""",
            "tests": [{"name": "链表反转", "input": "5\n1 2 3 4 5\n", "expected": "5 4 3 2 1"}],
        },
        {
            "title": "C++ 二叉搜索树遍历", "description": "插入键值构造二叉搜索树，输出中序序列，验证搜索树的有序性。",
            "language": "cpp", "file": "main.cpp", "complexity": "平均 O(n log n)，最坏 O(n)",
            "source": """#include <iostream>
using namespace std;
struct Node { int value; Node *left, *right; };
Node *insert(Node *root, int value) { if (!root) return new Node{value, nullptr, nullptr}; if (value < root->value) root->left = insert(root->left, value); else root->right = insert(root->right, value); return root; }
void inorder(Node *root) { if (!root) return; inorder(root->left); cout << root->value << ' '; inorder(root->right); }
void destroy(Node *root) { if (!root) return; destroy(root->left); destroy(root->right); delete root; }
int main() { int n; if (!(cin >> n) || n <= 0) return 1; Node *root = nullptr; for (int i = 0; i < n; ++i) { int value; cin >> value; root = insert(root, value); } inorder(root); cout << '\\n'; destroy(root); }
""",
            "tests": [{"name": "中序有序", "input": "6\n7 3 9 1 5 8\n", "expected": "1 3 5 7 8 9 "}],
        },
        {
            "title": "C 图的 BFS 遍历", "description": "使用邻接矩阵和队列，从指定起点输出无向图的广度优先遍历序列。",
            "language": "c", "file": "main.c", "complexity": "O(V²)（邻接矩阵）",
            "source": """#include <stdio.h>
int main(void) {
    int n, start; if (scanf("%d%d", &n, &start) != 2 || n <= 0 || n > 100) return 1;
    int graph[100][100], queue[100], visited[100] = {0};
    for (int i = 0; i < n; ++i) for (int j = 0; j < n; ++j) scanf("%d", &graph[i][j]);
    int front = 0, back = 0; queue[back++] = start; visited[start] = 1;
    while (front < back) { int node = queue[front++]; printf("%d%c", node, front == back ? '\\n' : ' '); for (int next = 0; next < n; ++next) if (graph[node][next] && !visited[next]) { visited[next] = 1; queue[back++] = next; } }
    return 0;
}
""",
            "tests": [{"name": "连通图", "input": "4 0\n0 1 1 0\n1 0 0 1\n1 0 0 1\n0 1 1 0\n", "expected": "0 1 2 3"}],
        },
        {
            "title": "C++ Dijkstra 最短路", "description": "在非负权邻接矩阵上运行 Dijkstra，输出起点到每个顶点的最短距离。",
            "language": "cpp", "file": "main.cpp", "complexity": "O(V²)",
            "source": """#include <iostream>
#include <limits>
using namespace std;
int main() { int n, start; if (!(cin >> n >> start) || n <= 0 || n > 100) return 1; const int INF = 1e9; int w[100][100]; for (int i=0;i<n;++i) for (int j=0;j<n;++j) cin >> w[i][j]; int dist[100], used[100]={}; for(int i=0;i<n;++i) dist[i]=INF; dist[start]=0; for(int round=0;round<n;++round){int u=-1;for(int i=0;i<n;++i)if(!used[i]&&(u<0||dist[i]<dist[u]))u=i;if(u<0||dist[u]==INF)break;used[u]=1;for(int v=0;v<n;++v)if(w[u][v]>=0&&dist[v]>dist[u]+w[u][v])dist[v]=dist[u]+w[u][v];} for(int i=0;i<n;++i)cout<<(dist[i]==INF?-1:dist[i])<<(i+1==n?'\\n':' '); }
""",
            "tests": [{"name": "加权图", "input": "4 0\n0 2 5 -1\n-1 0 1 4\n-1 -1 0 1\n-1 -1 -1 0\n", "expected": "0 2 3 4"}],
        },
        {
            "title": "Python LRU 页面置换", "description": "模拟固定页框下的 LRU 页面置换，统计缺页次数并输出最终页框状态。",
            "language": "python", "file": "main.py", "complexity": "O(nf)",
            "source": """frames, capacity = map(int, input().split())
references = list(map(int, input().split()))
cache, faults = [], 0
for page in references:
    if page in cache:
        cache.remove(page)
    else:
        faults += 1
        if len(cache) == capacity:
            cache.pop(0)
    cache.append(page)
print(faults)
print(*cache)
""",
            "tests": [{"name": "三页框", "input": "3 6\n1 2 3 1 4 2\n", "expected": "4\n3 4 2"}],
        },
        {
            "title": "C++ KMP 字符串匹配", "description": "构造 next 数组并查找模式串首次出现位置，比较 KMP 与暴力匹配的复杂度。",
            "language": "cpp", "file": "main.cpp", "complexity": "O(n + m)",
            "source": """#include <iostream>
#include <string>
#include <vector>
using namespace std;
int main(){string text,pattern;getline(cin,text);getline(cin,pattern);vector<int> next(pattern.size());for(size_t i=1,j=0;i<pattern.size();++i){while(j&&pattern[i]!=pattern[j])j=next[j-1];if(pattern[i]==pattern[j])++j;next[i]=j;}int answer=-1;for(size_t i=0,j=0;i<text.size();++i){while(j&&text[i]!=pattern[j])j=next[j-1];if(text[i]==pattern[j])++j;if(j==pattern.size()){answer=(int)(i-j+1);break;}}cout<<answer<<'\\n';}
""",
            "tests": [{"name": "匹配成功", "input": "ababcabcacbab\nabcac\n", "expected": "5"}],
        },
        {
            "title": "C 轮转调度模拟", "description": "按时间片模拟多个进程的轮转调度，输出完成顺序和总等待时间。",
            "language": "c", "file": "main.c", "complexity": "O(总执行时间 / 时间片)",
            "source": """#include <stdio.h>
int main(void){int n,q;if(scanf("%d%d",&n,&q)!=2||n<=0||q<=0||n>100)return 1;int burst[100],remain[100];for(int i=0;i<n;++i){scanf("%d",&burst[i]);remain[i]=burst[i];}int time=0,done=0;while(done<n){for(int i=0;i<n;++i)if(remain[i]>0){int slice=remain[i]<q?remain[i]:q;remain[i]-=slice;time+=slice;if(remain[i]==0){printf("P%d",i+1);if(++done<n)printf(" ");}}}printf("\\n%d\\n",time);return 0;}
""",
            "tests": [{"name": "时间片调度", "input": "3 2\n5 3 4\n", "expected": "P2 P3 P1\n12"}],
        },
        {
            "title": "Python 堆排序 Top-K", "description": "使用最小堆维护流式输入中的 K 个最大值，理解堆的调整与空间约束。",
            "language": "python", "file": "main.py", "complexity": "O(n log k)，空间 O(k)",
            "source": """import heapq
n, k = map(int, input().split())
values = map(int, input().split())
heap = []
for value in values:
    if len(heap) < k:
        heapq.heappush(heap, value)
    elif value > heap[0]:
        heapq.heapreplace(heap, value)
print(*sorted(heap, reverse=True))
""",
            "tests": [{"name": "前 3 大", "input": "8 3\n4 9 1 7 3 8 2 6\n", "expected": "9 8 7"}],
        },
        {
            "title": "C++ 线性探测哈希表", "description": "实现整数集合的线性探测插入与查找，观察装载因子对冲突次数的影响。",
            "language": "cpp", "file": "main.cpp", "complexity": "平均 O(1)，最坏 O(n)",
            "source": """#include <iostream>
using namespace std;
int main(){int n,q;cin>>n>>q;const int EMPTY=-1;int table[101];for(int i=0;i<101;++i)table[i]=EMPTY;for(int i=0;i<n;++i){int value;cin>>value;int slot=value%101;while(table[slot]!=EMPTY)slot=(slot+1)%101;table[slot]=value;}while(q--){int value;cin>>value;int slot=value%101,steps=0;while(table[slot]!=EMPTY&&steps<101&&table[slot]!=value){slot=(slot+1)%101;++steps;}cout<<(table[slot]==value?1:0)<<(q?' ':'\\n');}}
""",
            "tests": [{"name": "集合查询", "input": "5 4\n101 202 7 108 9\n101 8 108 9\n", "expected": "1 0 1 1"}],
        },
    ]
    c_overrides = {
        "快速排序实现": {
            "source": """#include <stdio.h>
void quick_sort(int *a, int left, int right) { if (left >= right) return; int i = left, j = right, pivot = a[left]; while (i < j) { while (i < j && a[j] >= pivot) --j; a[i] = a[j]; while (i < j && a[i] <= pivot) ++i; a[j] = a[i]; } a[i] = pivot; quick_sort(a, left, i - 1); quick_sort(a, i + 1, right); }
int main(void) { int n; if (scanf("%d", &n) != 1 || n <= 0 || n > 100000) return 1; int a[100000]; for (int i = 0; i < n; ++i) scanf("%d", &a[i]); quick_sort(a, 0, n - 1); for (int i = 0; i < n; ++i) printf("%d%c", a[i], i + 1 == n ? '\\\\n' : ' '); }
""",
            "tests": [{"name": "乱序序列", "input": "5\n5 3 8 1 2\n", "expected": "1 2 3 5 8"}, {"name": "重复值", "input": "5\n4 2 4 2 1\n", "expected": "1 2 2 4 4"}],
        },
        "二分查找边界": {
            "source": """#include <stdio.h>
int main(void) { int n, target; if (scanf("%d%d", &n, &target) != 2 || n <= 0 || n > 100000) return 1; int a[100000]; for (int i=0;i<n;++i) scanf("%d", &a[i]); int left=0,right=n-1,answer=-1; while(left<=right){int mid=(left+right)/2;if(a[mid]>=target){if(a[mid]==target)answer=mid;right=mid-1;}else left=mid+1;} printf("%d\\n", answer); }
""",
            "tests": [{"name": "重复值取首个", "input": "5 2\n1 2 2 2 5\n", "expected": "1"}, {"name": "目标不存在", "input": "4 4\n1 3 5 7\n", "expected": "-1"}],
        },
        "C++ 单链表反转": {
            "source": """#include <stdio.h>
#include <stdlib.h>
typedef struct Node { int value; struct Node *next; } Node;
int main(void) { int n; if (scanf("%d", &n) != 1 || n <= 0) return 1; Node *head=NULL; for(int i=0;i<n;++i){Node *node=(Node*)malloc(sizeof(Node));scanf("%d",&node->value);node->next=head;head=node;} for(Node *p=head;p;p=p->next) printf("%d%c",p->value,p->next?' ':'\\n'); while(head){Node *next=head->next;free(head);head=next;} }
""",
            "tests": [{"name": "链表反转", "input": "5\n1 2 3 4 5\n", "expected": "5 4 3 2 1"}],
        },
        "C++ 二叉搜索树遍历": {
            "source": """#include <stdio.h>
#include <stdlib.h>
typedef struct Node { int value; struct Node *left,*right; } Node;
Node *insert(Node *root,int value){if(!root){root=(Node*)calloc(1,sizeof(Node));root->value=value;return root;}if(value<root->value)root->left=insert(root->left,value);else root->right=insert(root->right,value);return root;}
void inorder(Node *root){if(!root)return;inorder(root->left);printf("%d ",root->value);inorder(root->right);} void destroy(Node *root){if(!root)return;destroy(root->left);destroy(root->right);free(root);}
int main(void){int n;if(scanf("%d",&n)!=1||n<=0)return 1;Node *root=NULL;for(int i=0;i<n;++i){int value;scanf("%d",&value);root=insert(root,value);}inorder(root);puts("");destroy(root);}
""",
            "tests": [{"name": "中序有序", "input": "6\n7 3 9 1 5 8\n", "expected": "1 3 5 7 8 9"}],
        },
        "C 图的 BFS 遍历": {
            "source": """#include <stdio.h>
int main(void){int n,start;if(scanf("%d%d",&n,&start)!=2||n<=0||n>100)return 1;int graph[100][100],queue[100],order[100],visited[100]={0};for(int i=0;i<n;++i)for(int j=0;j<n;++j)scanf("%d",&graph[i][j]);int front=0,back=0,count=0;queue[back++]=start;visited[start]=1;while(front<back){int node=queue[front++];order[count++]=node;for(int next=0;next<n;++next)if(graph[node][next]&&!visited[next]){visited[next]=1;queue[back++]=next;}}for(int i=0;i<count;++i)printf("%d%c",order[i],i+1==count?'\\n':' ');}
""",
            "tests": [{"name": "连通图", "input": "4 0\n0 1 1 0\n1 0 0 1\n1 0 0 1\n0 1 1 0\n", "expected": "0 1 2 3"}],
        },
        "C++ Dijkstra 最短路": {
            "source": """#include <stdio.h>
int main(void){int n,start;if(scanf("%d%d",&n,&start)!=2||n<=0||n>100)return 1;int w[100][100],dist[100],used[100]={0},INF=1000000000;for(int i=0;i<n;++i)for(int j=0;j<n;++j)scanf("%d",&w[i][j]);for(int i=0;i<n;++i)dist[i]=INF;dist[start]=0;for(int r=0;r<n;++r){int u=-1;for(int i=0;i<n;++i)if(!used[i]&&(u<0||dist[i]<dist[u]))u=i;if(u<0||dist[u]==INF)break;used[u]=1;for(int v=0;v<n;++v)if(w[u][v]>=0&&dist[v]>dist[u]+w[u][v])dist[v]=dist[u]+w[u][v];}for(int i=0;i<n;++i)printf("%d%c",dist[i]==INF?-1:dist[i],i+1==n?'\\n':' ');}
""",
            "tests": [{"name": "加权图", "input": "4 0\n0 2 5 -1\n-1 0 1 4\n-1 -1 0 1\n-1 -1 -1 0\n", "expected": "0 2 3 4"}],
        },
        "C++ KMP 字符串匹配": {
            "source": """#include <stdio.h>
#include <string.h>
int main(void){char text[512],pattern[256];if(scanf("%511s%255s",text,pattern)!=2)return 1;int next[256]={0},m=(int)strlen(pattern);for(int i=1,j=0;i<m;++i){while(j&&pattern[i]!=pattern[j])j=next[j-1];if(pattern[i]==pattern[j])++j;next[i]=j;}int answer=-1;for(int i=0,j=0;text[i];++i){while(j&&text[i]!=pattern[j])j=next[j-1];if(text[i]==pattern[j])++j;if(j==m){answer=i-j+1;break;}}printf("%d\\n",answer);}
""",
            "tests": [{"name": "匹配成功", "input": "ababcabcacbab abcac\n", "expected": "5"}],
        },
        "Python LRU 页面置换": {
            "source": """#include <stdio.h>
int main(void){int capacity,count;if(scanf("%d%d",&capacity,&count)!=2||capacity<=0||capacity>100)return 1;int cache[100],size=0,faults=0;for(int i=0;i<count;++i){int page,hit=-1;scanf("%d",&page);for(int j=0;j<size;++j)if(cache[j]==page)hit=j;if(hit>=0){for(int j=hit;j+1<size;++j)cache[j]=cache[j+1];}else{++faults;if(size==capacity)--size;}cache[size++]=page;}printf("%d\\n",faults);for(int i=0;i<size;++i)printf("%d%c",cache[i],i+1==size?'\\n':' ');}
""",
            "tests": [{"name": "三页框", "input": "3 6\n1 2 3 1 4 2\n", "expected": "5\n1 4 2"}],
        },
        "Python 堆排序 Top-K": {
            "source": """#include <stdio.h>
void swap(int *a,int *b){int t=*a;*a=*b;*b=t;} void push(int *heap,int *size,int value){int i=(*size)++;heap[i]=value;while(i>0){int p=(i-1)/2;if(heap[p]<=heap[i])break;swap(&heap[p],&heap[i]);i=p;}} void replace_min(int *heap,int size,int value){heap[0]=value;for(int i=0;;){int l=i*2+1,r=l+1,small=i;if(l<size&&heap[l]<heap[small])small=l;if(r<size&&heap[r]<heap[small])small=r;if(small==i)break;swap(&heap[i],&heap[small]);i=small;}}
int main(void){int n,k;if(scanf("%d%d",&n,&k)!=2||k<=0||k>100)return 1;int heap[100],size=0;for(int i=0;i<n;++i){int value;scanf("%d",&value);if(size<k)push(heap,&size,value);else if(value>heap[0])replace_min(heap,size,value);}for(int i=k-1;i>=0;--i){int best=0;for(int j=1;j<=i;++j)if(heap[j]>heap[best])best=j;swap(&heap[i],&heap[best]);}for(int i=k-1;i>=0;--i)printf("%d%c",heap[i],i?' ':'\\n');}
""",
            "tests": [{"name": "前 3 大", "input": "8 3\n4 9 1 7 3 8 2 6\n", "expected": "9 8 7"}],
        },
        "C++ 线性探测哈希表": {
            "source": """#include <stdio.h>
int main(void){int n,q;if(scanf("%d%d",&n,&q)!=2||n<0||n>100)return 1;int table[101];for(int i=0;i<101;++i)table[i]=-1;for(int i=0;i<n;++i){int value,slot;scanf("%d",&value);slot=value%101;while(table[slot]!=-1)slot=(slot+1)%101;table[slot]=value;}for(int i=0;i<q;++i){int value,slot,steps=0;scanf("%d",&value);slot=value%101;while(table[slot]!=-1&&table[slot]!=value&&steps++<101)slot=(slot+1)%101;printf("%d%c",table[slot]==value,i+1==q?'\\n':' ');}}
""",
            "tests": [{"name": "集合查询", "input": "5 4\n101 202 7 108 9\n101 8 108 9\n", "expected": "1 0 1 1"}],
        },
    }
    for item in catalog:
        override = c_overrides.get(item["title"])
        if override:
            item.update(override, language="c", file="main.c")
        item["source"] = item["source"].replace(r"'\\n'", r"'\n'")
        if item["language"] == "c":
            item["source"] = _format_compact_c_source(item["source"])
    lru_item = next(item for item in catalog if item["title"] == "Python LRU 页面置换")
    lru_item["source"] = lru_item["source"].replace(
        "if(hit>=0){for(int j=hit;j+1<size;++j)cache[j]=cache[j+1];}",
        "if(hit>=0){for(int j=hit;j+1<size;++j)cache[j]=cache[j+1];--size;}",
    )
    lru_item["source"] = lru_item["source"].replace(
        "else{++faults;if(size==capacity)--size;}",
        "else{++faults;if(size==capacity){for(int j=1;j<size;++j)cache[j-1]=cache[j];--size;}}",
    )
    lru_item["source"] = lru_item["source"].replace(
        "for(int j=hit;j+1<size;++j)cache[j]=cache[j+1];\n        }",
        "for(int j=hit;j+1<size;++j)cache[j]=cache[j+1];\n            --size;\n        }",
    ).replace(
        "if(size==capacity)--size;",
        "if(size==capacity) {\n                for(int j=1;j<size;++j)cache[j-1]=cache[j];\n                --size;\n            }",
    )

    existing = list(db.scalars(select(CodeLab).order_by(CodeLab.id)).all())
    for index, item in enumerate(catalog):
        if index >= len(points):
            break
        point = points[index]
        row = existing[index] if index < len(existing) else CodeLab(
            course_id=point.course_id,
            knowledge_point_id=point.id,
            title=item["title"],
            description=item["description"],
            language=item["language"],
            starter_files_json={item["file"]: item["source"]},
            test_cases_json=item["tests"],
            expected_complexity=item["complexity"],
            difficulty=round(.42 + index * .045, 2),
        )
        if index < len(existing):
            row.course_id = point.course_id
            row.knowledge_point_id = point.id
            row.title = item["title"]
            row.description = item["description"]
            row.language = item["language"]
            row.starter_files_json = {item["file"]: item["source"]}
            row.test_cases_json = item["tests"]
            row.expected_complexity = item["complexity"]
            row.difficulty = round(.42 + index * .045, 2)
        db.add(row)


def _ensure_watchlist(db: Session, user: User) -> None:
    if db.scalar(select(func.count(DataChangeEvent.id))):
        return
    program=db.scalar(select(SchoolProgram).order_by(SchoolProgram.id));sources=list(db.scalars(select(DataSource).order_by(DataSource.id).limit(2)).all())
    if not program or not sources:return
    events=[("score_line",323,327,"high",False),("tuition",16000,18000,"medium",True)]
    for index,(field,old,new,impact,confirmed) in enumerate(events):
        db.add(DataChangeEvent(entity_type="school_program",entity_id=program.id,field_name=field,old_value_json=old,new_value_json=new,source_id=sources[index%len(sources)].id,impact_level=impact,confirmed=confirmed))
    db.add(Notification(user_id=user.id,type="school_change",title="目标院校参考数据变更",content="2026 年分数线字段从 323 调整为 327，等待确认。",target_route="/watchlist",read=False))


def _normalize_visible_product_copy(db: Session) -> None:
    """Migrate legacy seed wording without resetting or replacing user data."""
    replacements = {
        "演示知识内容": "知识内容",
        "408 演示课程包 · 2026": "408 课程资料 · 2026",
        "虚构院校": "本地参考院校",
        "演示数据": "本地参考数据",
        "（演示）": "（本地参考）",
        "虚构院校，仅用于功能演示": "本地参考院校，不作为官方信息",
        "演示公式卡片": "公式说明",
        "先运行基线": "先运行初始版本",
        "目标院校分数线演示变更": "目标院校参考数据变更",
        "0854 电子信息硕士招生项目演示基线": "0854 电子信息硕士招生项目本地参考数据",
        "录取演示基线": "录取参考值",
    }

    def normalize(value: str) -> str:
        for old, new in replacements.items():
            value = value.replace(old, new)
        return value

    for point in db.scalars(select(KnowledgePoint)).all():
        point.definition = normalize(point.definition)
        point.source_summary = normalize(point.source_summary)
    for school in db.scalars(select(School)).all():
        school.tags_json = [normalize(str(tag)) for tag in school.tags_json]
    for source in db.scalars(select(DataSource)).all():
        source.title = normalize(source.title)
        metadata = dict(source.metadata_json or {})
        if isinstance(metadata.get("disclaimer"), str):
            metadata["disclaimer"] = normalize(metadata["disclaimer"])
        source.metadata_json = metadata
    for evidence in db.scalars(select(FieldEvidence)).all():
        evidence.text_excerpt = normalize(evidence.text_excerpt)
    for card in db.scalars(select(FormulaCard)).all():
        card.explanation = normalize(card.explanation)
    for lab in db.scalars(select(CodeLab)).all():
        lab.description = normalize(lab.description)
    for notification in db.scalars(select(Notification)).all():
        notification.title = normalize(notification.title)
        notification.content = normalize(notification.content)


def _ensure_assistant_demo(db: Session, user: User) -> None:
    session = db.scalar(
        select(ChatSession).where(
            ChatSession.user_id == user.id,
            ChatSession.context_type == "assistant",
        ).order_by(ChatSession.id.desc())
    )
    if session:
        return
    session = ChatSession(
        user_id=user.id,
        title="408 学情诊断与今日任务",
        context_type="assistant",
        context_id="learning-overview",
    )
    db.add(session)
    db.flush()
    generated_at = datetime.now(timezone.utc).isoformat()
    verification = {"status": "passed", "warnings": []}
    citation = {
        "document_name": "408 数据结构本地讲义",
        "page_number": None,
        "heading_path": ["数据结构", "排序与查找"],
        "excerpt": "快速排序需要重点掌握递归边界、分区过程和最坏时间复杂度。",
        "source_id": 1,
        "source_type": "local_document",
    }
    messages = [
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content="我是研途助手。我会结合学习记录、本地资料、题库和目标院校信息，帮助你判断问题并把建议落实到学习任务。",
            citations_json=[],
            metadata_json={"provider":"deepseek","model":"deepseek-v4-flash","confidence":0.92,"generated_at":generated_at,"verification":verification},
        ),
        ChatMessage(
            session_id=session.id,
            role="user",
            content="结合我最近的学习记录，分析一下当前 408 复习状态。",
            citations_json=[],
            metadata_json={"context_type":"assistant"},
        ),
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content=(
                "**当前判断**\n\n"
                "你的学习节奏整体稳定，近期训练正确率约为 75%，但数据结构中的排序边界和操作系统中的进程同步仍是主要失分点。"
                "从学习记录看，连续投入已经形成，但错题复盘与知识点回练之间还存在间隔。\n\n"
                "**建议顺序**\n\n"
                "1. 先复盘快速排序递归边界，并完成 3 道同类题。\n"
                "2. 再用 30 分钟整理进程同步的信号量模型。\n"
                "3. 晚间回看今天的错题原因，更新掌握度证据。"
            ),
            citations_json=[citation],
            metadata_json={"provider":"deepseek","model":"deepseek-v4-flash","confidence":0.89,"generated_at":generated_at,"verification":verification},
        ),
        ChatMessage(
            session_id=session.id,
            role="user",
            content="把最薄弱的知识点安排成今天可以完成的任务。",
            citations_json=[],
            metadata_json={"context_type":"assistant"},
        ),
        ChatMessage(
            session_id=session.id,
            role="assistant",
            content=(
                "已整理为一条可执行学习链路：\n\n"
                "- **讲义复习 25 分钟**：快速排序分区过程与递归终止条件。\n"
                "- **题库训练 20 分钟**：完成对应课时 3 道题，错误自动进入错题医生。\n"
                "- **代码验证 20 分钟**：在代码实验室运行 C 语言快速排序并检查边界输入。\n"
                "- **复盘 10 分钟**：根据训练结果更新数字分身中的掌握度证据。\n\n"
                "需要时可点击左侧“创建计划任务”，将其中一项写入备考计划。"
            ),
            citations_json=[citation],
            metadata_json={"provider":"deepseek","model":"deepseek-v4-flash","confidence":0.91,"generated_at":generated_at,"verification":verification},
        ),
    ]
    db.add_all(messages)


def ensure_demo_data(db: Session) -> User:
    user = _ensure_user(db)
    _ensure_settings(db)
    _ensure_profile(db, user)
    courses = _ensure_courses(db, user)
    ensure_408_curriculum(db)
    ensure_open_textbook(db)
    _ensure_plan(db, user, courses)
    _ensure_dachuang_evidence(db, user, courses)
    _repair_seeded_plan_timezone(db)
    _repair_inferred_task_completion_time(db)
    ensure_official_school_data(db)
    db.flush()
    goal = db.scalar(select(UserGoal).where(UserGoal.user_id == user.id))
    if goal and not goal.target_school_program_id:
        target_program = db.scalar(
            select(SchoolProgram)
            .join(School, School.id == SchoolProgram.school_id)
            .where(School.name == "北京大学", SchoolProgram.program_name.contains("计算机"))
            .order_by(SchoolProgram.id)
        ) or db.scalar(select(SchoolProgram).order_by(SchoolProgram.id))
        if target_program:
            goal.target_school_program_id = target_program.id
            goal.target_major = target_program.program_name
    _ensure_formula_cards(db, user, courses)
    if bundled_question_bank_path().is_file():
        ensure_curated_question_bank(db)
    else:
        _ensure_questions(db, user)
    _ensure_code_labs(db)
    _ensure_watchlist(db, user)
    _ensure_assistant_demo(db, user)
    _normalize_visible_product_copy(db)
    if not db.scalar(select(func.count(Notification.id)).where(Notification.user_id == user.id)):
        db.add(
            Notification(
                user_id=user.id,
                type="system",
                title="本地工作台已就绪",
                content="本地数据与 Agent 服务已初始化，可以开始使用完整流程。",
                target_route="/dashboard",
            )
        )
    db.commit()
    db.refresh(user)
    return user
