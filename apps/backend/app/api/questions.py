from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models import (
    Attempt, Chapter, Course, Document, Exam, ExamAttempt, ExamQuestion, KnowledgePoint, MasteryState, Plan,
    PlanTask, PracticeSession, Question, QuestionCandidate, QuestionKnowledgePoint, User, WrongRecord,
)
from app.schemas.questions import (
    AnswerPayload, ExamAutosave, ExamGenerateRequest, ExamSubmit, GenerateQuestionsRequest,
    PracticeCreate, QuestionCreate, ReviewPayload, SmartQuestionSearchRequest,
)
from app.services.mastery import answer_quality, next_review, review_interval_days, update_mastery
from app.services.learning_evidence import record_learning_evidence
from app.services.question_discovery import candidate_payload, discover_question_candidates, import_candidate
from app.services.short_answer_grading import grade_short_answer
from app.services.wrong_diagnosis import diagnose_wrong_record
from app.api.ai import _provider_args
from app.schemas.ai import ProviderTestRequest

router = APIRouter(tags=["questions", "practice", "exams", "wrong-records"])


def _question_payload(question: Question, db: Session, include_answer: bool = True) -> dict[str, object]:
    point_ids = list(db.scalars(select(QuestionKnowledgePoint.knowledge_point_id).where(QuestionKnowledgePoint.question_id == question.id)).all())
    payload: dict[str, object] = {
        "id": question.id, "course_id": question.course_id, "chapter_id": question.chapter_id,
        "type": question.type, "stem": question.stem, "options": question.options_json,
        "difficulty": question.difficulty, "source_type": question.source_type,
        "source_id": question.source_id, "source_year": question.source_year,
        "generated_by_ai": question.generated_by_ai, "verification_status": question.verification_status,
        "confidence": question.confidence, "knowledge_point_ids": point_ids,
    }
    if include_answer:
        payload.update(answer=question.answer_json, explanation=question.explanation)
    if question.source_id and question.source_type in {"official_web", "academic_web"}:
        candidate = db.get(QuestionCandidate, question.source_id)
        if candidate:
            payload["source"] = {
                "title": candidate.source_title,
                "url": candidate.source_url,
                "domain": candidate.source_domain,
                "official": candidate.source_official,
            }
    elif question.source_id and question.source_type in {"question_bank_markdown", "subject_question_bank_markdown"}:
        document = db.get(Document, question.source_id)
        if document:
            payload["source"] = {
                "title": document.title,
                "url": f"local-document://{document.id}",
                "domain": "本地资料库",
                "official": False,
            }
    return payload


@router.get("/questions")
def list_questions(
    db: Session = Depends(get_db), page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
    search: str = "", course_id: int | None = None, type: str | None = None,
    verification_status: str | None = None, generated_by_ai: bool | None = None,
) -> dict[str, object]:
    query = select(Question); count = select(func.count(Question.id))
    conditions = []
    if search: conditions.append(Question.stem.contains(search))
    if course_id: conditions.append(Question.course_id == course_id)
    if type: conditions.append(Question.type == type)
    if verification_status: conditions.append(Question.verification_status == verification_status)
    if generated_by_ai is not None: conditions.append(Question.generated_by_ai == generated_by_ai)
    for condition in conditions: query, count = query.where(condition), count.where(condition)
    rows = db.scalars(query.order_by(Question.id).offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [_question_payload(row, db) for row in rows], "total": db.scalar(count) or 0,
            "page": page, "page_size": page_size}


@router.post("/questions")
def create_question(payload: QuestionCreate, db: Session = Depends(get_db)) -> dict[str, object]:
    question = Question(
        course_id=payload.course_id, chapter_id=payload.chapter_id, type=payload.type,
        stem=payload.stem, options_json=payload.options, answer_json=payload.answer,
        explanation=payload.explanation, difficulty=payload.difficulty, source_type=payload.source_type,
        source_year=payload.source_year, generated_by_ai=False, verification_status="verified", confidence=1.0,
    )
    db.add(question); db.flush()
    for point_id in payload.knowledge_point_ids:
        db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=point_id, weight=1.0))
    db.commit(); db.refresh(question)
    return _question_payload(question, db)


@router.put("/questions/{question_id}")
def update_question(question_id: int, payload: QuestionCreate, db: Session = Depends(get_db)) -> dict[str, object]:
    question = db.get(Question, question_id)
    if not question: raise HTTPException(status_code=404, detail="题目不存在")
    question.course_id=payload.course_id;question.chapter_id=payload.chapter_id;question.type=payload.type
    question.stem=payload.stem;question.options_json=payload.options;question.answer_json=payload.answer
    question.explanation=payload.explanation;question.difficulty=payload.difficulty;question.source_type=payload.source_type
    question.source_year=payload.source_year;db.commit()
    return _question_payload(question, db)


@router.post("/questions/generate")
def generate_questions(payload: GenerateQuestionsRequest, db: Session = Depends(get_db)) -> dict[str, object]:
    point = db.get(KnowledgePoint, payload.knowledge_point_id)
    if not point or point.course_id != payload.course_id:
        raise HTTPException(status_code=404, detail="知识点不存在")
    created = []
    for index in range(payload.count):
        question = Question(
            course_id=payload.course_id, chapter_id=point.chapter_id, type=payload.type,
            stem=f"AI 生成待审核题 {index + 1}：{point.name}的关键判断是？",
            options_json=["选项 A", "选项 B", "选项 C", "选项 D"], answer_json="B",
            explanation=f"基于本地知识点“{point.name}”生成的待审核解析。", difficulty=payload.difficulty,
            source_type="local_rule_generated", generated_by_ai=True, verification_status="pending_review", confidence=.78,
        )
        db.add(question); db.flush(); db.add(QuestionKnowledgePoint(question_id=question.id, knowledge_point_id=point.id, weight=1.0));created.append(question.id)
    db.commit()
    return {"status": "completed", "provider": "local_rule", "created_ids": created,
            "verification_status": "pending_review", "requires_human_review": True}


@router.post("/questions/search-online")
async def search_questions_online(
    payload: SmartQuestionSearchRequest,
    db: Session = Depends(get_db),
) -> dict[str, object]:
    try:
        return await discover_question_candidates(
            db,
            api_key=payload.api_key.get_secret_value(),
            model=payload.model,
            course_id=payload.course_id,
            knowledge_point_id=payload.knowledge_point_id,
            count=payload.count,
            difficulty=payload.difficulty,
        )
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"联网检索或题库 Agent 校验失败：{type(error).__name__}") from error


@router.get("/questions/candidates")
def list_question_candidates(
    db: Session = Depends(get_db),
    status: str | None = None,
) -> list[dict[str, object]]:
    query = select(QuestionCandidate).order_by(QuestionCandidate.created_at.desc())
    if status:
        query = query.where(QuestionCandidate.verification_status == status)
    return [candidate_payload(item) for item in db.scalars(query.limit(100)).all()]


@router.post("/questions/candidates/{candidate_id}/import")
def import_question_candidate(candidate_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    try:
        question = import_candidate(db, candidate_id)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return _question_payload(question, db)


@router.post("/questions/{question_id}/verify")
def verify_question(question_id: int, db: Session = Depends(get_db)) -> dict[str, object]:
    question = db.get(Question, question_id)
    if not question: raise HTTPException(status_code=404, detail="题目不存在")
    question.verification_status="verified";question.confidence=max(question.confidence,.9);db.commit()
    return {"id":question.id,"verification_status":question.verification_status,"verified_by":"user"}


@router.post("/practice-sessions")
def create_practice(payload: PracticeCreate, db: Session = Depends(get_db)) -> dict[str, object]:
    user=db.scalar(select(User).limit(1))
    if not user: raise HTTPException(status_code=404,detail="用户不存在")
    ids=payload.question_ids
    if not ids:
        query=select(Question.id).where(
            Question.verification_status=="verified",
            Question.type=="single_choice",
        )
        if payload.course_id: query=query.where(Question.course_id==payload.course_id)
        if payload.lesson_id:
            query=query.where(Question.chapter_id==payload.lesson_id)
        elif payload.unit_id:
            lesson_ids=list(db.scalars(select(Chapter.id).where(Chapter.parent_id==payload.unit_id)).all())
            if lesson_ids:
                query=query.where(Question.chapter_id.in_(lesson_ids))
            else:
                query=query.where(Question.chapter_id==payload.unit_id)
        ids=list(db.scalars(query.order_by(Question.id).limit(payload.count)).all())
    if not ids:
        raise HTTPException(status_code=422, detail="当前课时还没有可训练题目")
    session=PracticeSession(user_id=user.id,mode=payload.mode,started_at=datetime.now(timezone.utc),status="active",settings_json={
        "question_ids":ids, "current_index":0, "course_id":payload.course_id,
        "unit_id":payload.unit_id, "lesson_id":payload.lesson_id,
    })
    db.add(session);db.commit();db.refresh(session)
    return {"id":session.id,"mode":session.mode,"status":session.status,"question_ids":ids}


@router.get("/practice-sessions/{session_id}")
def practice_session(session_id:int,db:Session=Depends(get_db))->dict[str,object]:
    session=db.get(PracticeSession,session_id)
    if not session:raise HTTPException(status_code=404,detail="练习不存在")
    ids=session.settings_json.get("question_ids",[]);questions=list(db.scalars(select(Question).where(Question.id.in_(ids))).all())
    by_id={q.id:q for q in questions};attempted=set(db.scalars(select(Attempt.question_id).where(Attempt.session_id==session.id)).all())
    return {"id":session.id,"mode":session.mode,"status":session.status,"started_at":session.started_at,
            "settings": session.settings_json,
            "questions":[_question_payload(by_id[qid],db,include_answer=False) for qid in ids if qid in by_id],"attempted_ids":list(attempted)}


@router.post("/practice-sessions/{session_id}/answer")
async def answer(session_id:int,payload:AnswerPayload,db:Session=Depends(get_db))->dict[str,object]:
    session=db.get(PracticeSession,session_id);question=db.get(Question,payload.question_id)
    if not session or not question:raise HTTPException(status_code=404,detail="练习或题目不存在")
    if db.scalar(select(Attempt).where(Attempt.session_id==session_id,Attempt.question_id==question.id)):
        raise HTTPException(status_code=409,detail="该题已经提交")
    grading: dict[str, Any] | None = None
    if question.type == "short_answer":
        try:
            grading = await grade_short_answer(db, question, str(payload.answer))
        except ValueError as error:
            raise HTTPException(status_code=422, detail=str(error)) from error
        except Exception as error:
            raise HTTPException(status_code=502, detail=f"简答题评分 Agent 暂时不可用：{type(error).__name__}") from error
        score = float(grading["score"])
        correct = score >= .6
    else:
        correct=payload.answer==question.answer_json;score=1.0 if correct else 0.0
    attempt=Attempt(session_id=session.id,question_id=question.id,answer_json=payload.answer,correct=correct,score=score,
                    duration_seconds=payload.duration_seconds,hint_level=payload.hint_level,submitted_at=datetime.now(timezone.utc))
    db.add(attempt);db.flush();user=db.get(User,session.user_id)
    link=db.scalar(select(QuestionKnowledgePoint).where(QuestionKnowledgePoint.question_id==question.id))
    mastery_before=.1;mastery_after=.1
    if user and link:
        state=db.scalar(select(MasteryState).where(MasteryState.user_id==user.id,MasteryState.knowledge_point_id==link.knowledge_point_id))
        if state:
            mastery_before=state.mastery;quality=answer_quality(correct_score=score,difficulty_factor=.8+question.difficulty*.4,hint_level=payload.hint_level)
            mastery_after=update_mastery(state.mastery,quality,correct);state.mastery=mastery_after;state.confidence=min(1,state.confidence+.03)
            state.last_practiced_at=datetime.now(timezone.utc);state.next_review_at=next_review(mastery_after)
            state.attempt_count+=1;state.correct_count+=int(correct)
    if not correct and user:
        wrong=db.scalar(select(WrongRecord).where(WrongRecord.user_id==user.id,WrongRecord.question_id==question.id))
        if wrong:wrong.attempt_id=attempt.id;wrong.wrong_count+=1;wrong.review_status="pending"
        else:db.add(WrongRecord(
            user_id=user.id,question_id=question.id,attempt_id=attempt.id,
            error_type="简答要点缺失" if grading else "未分类",
            root_cause=("；".join(grading.get("missing_points", [])) or grading.get("feedback", "关键要点不完整")) if grading else "等待更多答题记录后进行诊断",
            review_status="pending",next_review_at=next_review(mastery_after),wrong_count=1,
        ))
    if user:
        record_learning_evidence(
            db,
            user_id=user.id,
            source_type="practice_attempt",
            source_id=str(attempt.id),
            course_id=question.course_id,
            knowledge_point_id=link.knowledge_point_id if link else None,
            summary=f"练习作答{'正确' if correct else '错误'}，掌握度 {mastery_before:.0%}→{mastery_after:.0%}",
            payload={
                "session_id": session.id,
                "question_id": question.id,
                "correct": correct,
                "score": round(score, 4),
                "duration_seconds": payload.duration_seconds,
                "hint_level": payload.hint_level,
                "grading_status": "ai" if grading else "rule",
            },
            confidence=.9 if grading else 1.0,
        )
    db.commit()
    return {"correct":correct,"score":score,"answer":question.answer_json,"explanation":question.explanation,"attempt_id":attempt.id,
            "mastery_before":round(mastery_before,4),"mastery_after":round(mastery_after,4),"hint_level":payload.hint_level,
            "grading":grading}


@router.post("/practice-sessions/{session_id}/finish")
def finish_practice(session_id:int,db:Session=Depends(get_db))->dict[str,object]:
    session=db.get(PracticeSession,session_id)
    if not session:raise HTTPException(status_code=404,detail="练习不存在")
    attempts=list(db.scalars(select(Attempt).where(Attempt.session_id==session.id)).all());session.status="completed";session.ended_at=datetime.now(timezone.utc);db.commit()
    correct=sum(item.correct for item in attempts)
    return {"status":"completed","answered":len(attempts),"correct":correct,"accuracy":round(correct/max(1,len(attempts)),4),"duration_seconds":sum(item.duration_seconds for item in attempts)}


@router.get("/wrong-records")
def wrong_records(db:Session=Depends(get_db),error_type:str|None=None,review_status:str|None=None)->list[dict[str,object]]:
    user=db.scalar(select(User).limit(1));query=select(WrongRecord,Question).join(Question,Question.id==WrongRecord.question_id)
    if user:query=query.where(WrongRecord.user_id==user.id)
    if error_type:query=query.where(WrongRecord.error_type==error_type)
    if review_status:query=query.where(WrongRecord.review_status==review_status)
    rows=db.execute(query.order_by(WrongRecord.updated_at.desc())).all()
    return [{"id":wrong.id,"question":_question_payload(question,db),"error_type":wrong.error_type,"root_cause":wrong.root_cause,
             "review_status":wrong.review_status,"next_review_at":wrong.next_review_at,"wrong_count":wrong.wrong_count} for wrong,question in rows]


@router.post("/wrong-records/{wrong_id}/diagnose")
async def diagnose_wrong(wrong_id:int,db:Session=Depends(get_db))->dict[str,object]:
    wrong=db.get(WrongRecord,wrong_id)
    if not wrong:raise HTTPException(status_code=404,detail="错题不存在")
    question=db.get(Question,wrong.question_id)
    if not question:raise HTTPException(status_code=404,detail="题目不存在")
    # Resolve settings exactly as the existing assistant does; no new credential store.
    config=_provider_args(ProviderTestRequest(),db)
    if not config["api_key"]:
        raise HTTPException(status_code=422,detail="模型服务尚未配置，请先检查设置中的 AI 服务。")
    try:
        return await diagnose_wrong_record(db,wrong,question,config)
    except Exception as error:
        raise HTTPException(status_code=502,detail="AI 诊断未完成，请检查模型服务后重试；本次未返回替代诊断。") from error


@router.post("/wrong-records/{wrong_id}/review")
def review_wrong(wrong_id:int,payload:ReviewPayload,db:Session=Depends(get_db))->dict[str,object]:
    wrong=db.get(WrongRecord,wrong_id)
    if not wrong:raise HTTPException(status_code=404,detail="错题不存在")
    wrong.review_status="mastered" if payload.passed else "needs_review";wrong.next_review_at=datetime.now(timezone.utc)+timedelta(days=7 if payload.passed else 1);db.commit()
    return {"id":wrong.id,"review_status":wrong.review_status,"next_review_at":wrong.next_review_at}


@router.post("/wrong-records/generate-remediation-plan")
def remediation_plan(db:Session=Depends(get_db))->dict[str,object]:
    plan=db.scalar(select(Plan).where(Plan.status=="active"));wrongs=list(db.scalars(select(WrongRecord).where(WrongRecord.review_status!="mastered").limit(5)).all())
    if not plan:raise HTTPException(status_code=404,detail="活动计划不存在")
    created=[]
    for index,wrong in enumerate(wrongs):
        task=PlanTask(plan_id=plan.id,title=f"错题补救 #{wrong.id}",task_type="remediation",estimated_minutes=30,due_at=datetime.now(timezone.utc)+timedelta(days=index+1),priority=.9,status="todo",completion_criteria="完成同类题、变式题与延迟复测",order_index=100+index)
        db.add(task);db.flush();created.append(task.id)
    db.commit();return {"status":"completed","created_task_ids":created}


@router.post("/exams/generate")
def generate_exam(payload:ExamGenerateRequest,db:Session=Depends(get_db))->dict[str,object]:
    query=select(Question).where(Question.verification_status=="verified")
    if payload.course_ids:query=query.where(Question.course_id.in_(payload.course_ids))
    questions=list(db.scalars(query.limit(payload.question_count)).all());exam=Exam(title="薄弱点模拟卷",course_scope_json=payload.course_ids,duration_minutes=payload.duration_minutes,total_score=150,status="published",settings_json={"generated":True,"method":"verified_question_selection"})
    db.add(exam);db.flush();score=150/max(1,len(questions))
    for index,q in enumerate(questions):db.add(ExamQuestion(exam_id=exam.id,question_id=q.id,score=score,order_index=index))
    db.commit();return {"id":exam.id,"question_count":len(questions),"status":exam.status}


@router.get("/exams")
def exams(db:Session=Depends(get_db))->list[dict[str,object]]:
    rows=db.scalars(select(Exam).order_by(Exam.id)).all();return [{"id":e.id,"title":e.title,"duration_minutes":e.duration_minutes,"total_score":e.total_score,"status":e.status,"question_count":db.scalar(select(func.count(ExamQuestion.question_id)).where(ExamQuestion.exam_id==e.id)) or 0} for e in rows]


@router.get("/exams/{exam_id}")
def exam_detail(exam_id:int,db:Session=Depends(get_db))->dict[str,object]:
    exam=db.get(Exam,exam_id)
    if not exam:raise HTTPException(status_code=404,detail="试卷不存在")
    links=db.scalars(select(ExamQuestion).where(ExamQuestion.exam_id==exam.id).order_by(ExamQuestion.order_index)).all();questions=[db.get(Question,link.question_id) for link in links]
    return {"id":exam.id,"title":exam.title,"duration_minutes":exam.duration_minutes,"total_score":exam.total_score,"status":exam.status,"questions":[_question_payload(q,db,include_answer=False) for q in questions if q]}


@router.post("/exams/{exam_id}/start")
def start_exam(exam_id:int,db:Session=Depends(get_db))->dict[str,object]:
    exam=db.get(Exam,exam_id);user=db.scalar(select(User).limit(1))
    if not exam or not user:raise HTTPException(status_code=404,detail="试卷不存在")
    attempt=ExamAttempt(exam_id=exam.id,user_id=user.id,started_at=datetime.now(timezone.utc),answers_json={},report_json={});db.add(attempt);db.commit();db.refresh(attempt)
    return {"attempt_id":attempt.id,"started_at":attempt.started_at,"duration_minutes":exam.duration_minutes}


@router.post("/exams/{exam_id}/autosave")
def autosave_exam(exam_id:int,payload:ExamAutosave,db:Session=Depends(get_db))->dict[str,object]:
    attempt=db.get(ExamAttempt,payload.attempt_id)
    if not attempt or attempt.exam_id!=exam_id:raise HTTPException(status_code=404,detail="考试记录不存在")
    attempt.answers_json=payload.answers;db.commit();return {"status":"saved","answer_count":len(payload.answers),"saved_at":datetime.now(timezone.utc)}


@router.post("/exams/{exam_id}/submit")
def submit_exam(exam_id:int,payload:ExamSubmit,db:Session=Depends(get_db))->dict[str,object]:
    attempt=db.get(ExamAttempt,payload.attempt_id);exam=db.get(Exam,exam_id)
    if not attempt or not exam:raise HTTPException(status_code=404,detail="考试记录不存在")
    links=list(db.scalars(select(ExamQuestion).where(ExamQuestion.exam_id==exam.id)).all());score=0.0;correct=0
    for link in links:
        question=db.get(Question,link.question_id)
        if question and payload.answers.get(str(question.id))==question.answer_json:score+=link.score;correct+=1
    attempt.answers_json=payload.answers;attempt.score=round(score,2);attempt.submitted_at=datetime.now(timezone.utc);attempt.report_json={"correct":correct,"total":len(links),"accuracy":round(correct/max(1,len(links)),4),"suggestions":["优先复习错题关联知识点","生成补救计划"]};db.commit()
    return {"status":"submitted","score":attempt.score,"report":attempt.report_json}


@router.get("/exams/{exam_id}/report")
def exam_report(exam_id:int,db:Session=Depends(get_db))->dict[str,object]:
    attempt=db.scalar(select(ExamAttempt).where(ExamAttempt.exam_id==exam_id,ExamAttempt.submitted_at.is_not(None)).order_by(ExamAttempt.submitted_at.desc()))
    if not attempt:raise HTTPException(status_code=404,detail="尚无已提交报告")
    return {"attempt_id":attempt.id,"score":attempt.score,"submitted_at":attempt.submitted_at,"report":attempt.report_json}
