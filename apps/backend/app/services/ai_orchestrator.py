from datetime import datetime,timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.core import RouterAgent,VerificationAgent
from app.agents.schemas import RouterInput,VerificationInput
from app.ai.factory import create_provider
from app.models import AgentStep,AiRun,ChatMessage,ChatSession,Course,KnowledgePoint,MasteryState,Question,QuestionKnowledgePoint,User
from app.search.providers import LocalSearchProvider
from app.services.evidence_service import (
    add_reading_context, retrieval_limit, retrieval_required, select_final_citations,
)
from app.services.learning_evidence import record_learning_evidence
from app.services.learning_evidence import recent_learning_evidence


def explain_confidence(citations:list[dict[str,Any]],verification_status:str)->tuple[float,dict[str,Any]]:
    evidence_count=len(citations)
    evidence_score=min(.30,evidence_count*.06)
    verification_score={"passed":.14,"warning":.02,"failed":-.16}.get(verification_status,0)
    confidence=round(max(.20,min(.96,.46+evidence_score+verification_score)),2)
    label="高可信" if confidence>=.85 else "中等可信" if confidence>=.68 else "需核对"
    evidence_text=f"{evidence_count} 条本地证据" if evidence_count else "无本地证据"
    verification_text={"passed":"规则审核通过","warning":"规则审核存在提示","failed":"规则审核未通过"}.get(verification_status,"尚未完成规则审核")
    return confidence,{
        "label":label,
        "evidence_count":evidence_count,
        "verification_status":verification_status,
        "explanation":f"依据{evidence_text}与{verification_text}综合计算，不代表绝对正确率。",
    }


def _learning_loop_context(
    db: Session, *, message: str, task_type: str, context_type: str,
    context_id: str | None, citations: list[dict[str, Any]],
) -> dict[str, Any] | None:
    is_visual = "[屏幕截图理解]" in message
    normalized = message.casefold()
    learning_request = task_type in {"question", "knowledge", "plan"} or any(
        keyword in normalized
        for keyword in ("学习", "练习", "错题", "知识点", "掌握", "复习", "下一步")
    )
    if not is_visual and not learning_request:
        return None
    user = db.scalar(select(User).order_by(User.id))
    if not user:
        return None
    recent_evidence = recent_learning_evidence(db, user_id=user.id, limit=12)
    point = None
    if context_type == "knowledge_point" and context_id and context_id.isdigit():
        point = db.get(KnowledgePoint, int(context_id))
    if point is None:
        candidates = list(db.scalars(
            select(KnowledgePoint).where(KnowledgePoint.status == "active")
            .order_by(KnowledgePoint.importance.desc()).limit(300)
        ).all())
        point = next((item for item in candidates if item.name.casefold() in normalized), None)
    if point is None:
        recent_point_id = next(
            (item.knowledge_point_id for item in reversed(recent_evidence) if item.knowledge_point_id),
            None,
        )
        point = db.get(KnowledgePoint, recent_point_id) if recent_point_id else None
    if point is None:
        row = db.execute(
            select(KnowledgePoint, MasteryState)
            .join(MasteryState, MasteryState.knowledge_point_id == KnowledgePoint.id)
            .where(MasteryState.user_id == user.id)
            .order_by(MasteryState.mastery.asc(), KnowledgePoint.importance.desc())
            .limit(1)
        ).first()
        point = row[0] if row else None
    if point is None:
        return None
    course = db.get(Course, point.course_id)
    state = db.scalar(select(MasteryState).where(
        MasteryState.user_id == user.id,
        MasteryState.knowledge_point_id == point.id,
    ))
    question_count = int(db.scalar(
        select(Question.id).join(
            QuestionKnowledgePoint,
            QuestionKnowledgePoint.question_id == Question.id,
        ).where(
            QuestionKnowledgePoint.knowledge_point_id == point.id,
            Question.verification_status == "verified",
        ).limit(5)
    ) is not None)
    evidence_count = sum(1 for item in recent_evidence if item.knowledge_point_id == point.id)
    return {
        "source": "screen_capture" if is_visual else "assistant_question",
        "knowledge_point_id": point.id,
        "knowledge_point": point.name,
        "course_id": point.course_id,
        "course": course.name if course else "关联课程",
        "mastery_percent": round(float(state.mastery if state else .1) * 100),
        "evidence_count": evidence_count or len(citations),
        "practice_available": bool(question_count),
        "actions": ["start_practice", "add_learning_task"],
        "next_step": "先完成同类练习，再依据作答结果更新掌握度与计划优先级。",
    }


async def prepare_run(db:Session,*,message:str,provider_name:str,model:str,context_type:str,context_id:str|None,use_local_search:bool)->tuple[AiRun,list[dict[str,Any]],str]:
    started=datetime.now(timezone.utc);run=AiRun(task_type="chat",provider=provider_name,model=model or "default",status="running",input_summary=message[:500],started_at=started)
    db.add(run);db.flush();router=RouterAgent();route=await router.run({"context_type":context_type},RouterInput(query=message,context_type=context_type))
    run.task_type=route.task_type
    db.add(AgentStep(run_id=run.id,agent_name=router.name,order_index=0,status="completed",input_summary=message[:200],output_summary=route.model_dump_json(),tool_calls_json=[],citations_json=[],started_at=started,ended_at=datetime.now(timezone.utc)))
    citations=[]
    should_retrieve = use_local_search and retrieval_required(message, route.task_type, context_type)
    if should_retrieve:
        point=db.get(KnowledgePoint,int(context_id)) if context_type=="knowledge_point" and context_id and context_id.isdigit() else None
        results=await LocalSearchProvider(db,course_id=point.course_id if point else None).search(message,retrieval_limit(message));citations=[{"document_name":item.title,"page_number":item.page_number,"heading_path":item.heading_path,"excerpt":item.excerpt,"source_id":item.source_id,"source_type":item.source_type,"url":item.url,"citation_kind":"retrieved_excerpt"} for item in results]
        citations=add_reading_context(db,message,citations)
    retrieval_mode="full_document_read" if any(item.get("citation_kind")=="full_document_read" for item in citations) else "excerpt_search" if should_retrieve else "not_required"
    db.add(AgentStep(run_id=run.id,agent_name="RetrievalAgent",order_index=1,status="completed",input_summary=message[:200],output_summary=f"资料读取模式：{retrieval_mode}；候选证据 {len(citations)} 条",tool_calls_json=[{"tool":"local_materials","mode":retrieval_mode,"candidate_count":len(citations)}],citations_json=[],started_at=started,ended_at=datetime.now(timezone.utc)))
    db.commit();db.refresh(run)
    return run,citations,route.task_type


async def finalize_run(db:Session,run:AiRun,*,content:str,citations:list[dict[str,Any]],provider:str,model:str,session_id:int|None,context_type:str,context_id:str|None,response_mode:str="text",display_message:str|None=None,attachment_preview:str|None=None)->dict[str,Any]:
    citations=select_final_citations(citations,query=run.input_summary,content=content)
    verification=await VerificationAgent().run({},VerificationInput(content=content,citations=citations));now=datetime.now(timezone.utc)
    confidence,confidence_detail=explain_confidence(citations,verification.status)
    user = db.query(User).first()
    learning_loop = _learning_loop_context(
        db, message=run.input_summary, task_type=run.task_type,
        context_type=context_type, context_id=context_id, citations=citations,
    )
    order_index = 2
    if learning_loop:
        if learning_loop["source"] == "screen_capture":
            db.add(AgentStep(run_id=run.id,agent_name="VisionContextAgent",order_index=order_index,status="completed",input_summary="读取截图理解结果",output_summary=f"已将截图内容关联到 {learning_loop['course']} / {learning_loop['knowledge_point']}",tool_calls_json=[{"tool":"image_understanding","result":"visual_context_ready"}],citations_json=[],started_at=run.started_at,ended_at=now));order_index+=1
        db.add(AgentStep(run_id=run.id,agent_name="LearningDiagnosisAgent",order_index=order_index,status="completed",input_summary=run.input_summary,output_summary=f"诊断知识点：{learning_loop['knowledge_point']}；当前掌握度 {learning_loop['mastery_percent']}%",tool_calls_json=[{"tool":"mastery_snapshot","knowledge_point_id":learning_loop["knowledge_point_id"]}],citations_json=citations,started_at=now,ended_at=now));order_index+=1
    db.add(AgentStep(run_id=run.id,agent_name="TutorAgent",order_index=order_index,status="completed",input_summary=run.input_summary,output_summary=content[:500],tool_calls_json=[],citations_json=citations,started_at=run.started_at,ended_at=now));order_index+=1
    if learning_loop:
        db.add(AgentStep(run_id=run.id,agent_name="PracticeDesignAgent",order_index=order_index,status="completed",input_summary=learning_loop["knowledge_point"],output_summary="已准备同类练习入口与计划回写动作",tool_calls_json=[{"tool":"verified_question_bank","available":learning_loop["practice_available"]},{"tool":"plan_action_builder"}],citations_json=citations,started_at=now,ended_at=now));order_index+=1
        intervention = record_learning_evidence(
            db,
            user_id=user.id,
            source_type="assistant_intervention",
            source_id=str(run.id),
            course_id=learning_loop["course_id"],
            knowledge_point_id=learning_loop["knowledge_point_id"],
            summary=f"完成一次{response_mode == 'scaffold' and '分步辅导' or '知识辅导'}，已生成后续练习与计划入口",
            payload={
                "response_mode": response_mode,
                "verification_status": verification.status,
                "learning_loop": learning_loop,
                "answer_length": len(content),
            },
            confidence=confidence,
        )
        db.flush()
        db.add(AgentStep(run_id=run.id,agent_name="LearningWritebackAgent",order_index=order_index,status="completed",input_summary="记录本轮辅导结果",output_summary=f"已写入学习证据 #{intervention.id}，供后续会话与计划使用",tool_calls_json=[{"tool":"learning_evidence","event_id":intervention.id}],citations_json=[],started_at=now,ended_at=now));order_index+=1
    db.add(AgentStep(run_id=run.id,agent_name="VerificationAgent",order_index=order_index,status="completed",input_summary="检查引用与禁止表述",output_summary=verification.model_dump_json(),tool_calls_json=[],citations_json=citations,started_at=now,ended_at=now))
    run.status="completed";run.output_summary=content[:1000];run.ended_at=now;run.provider=provider;run.model=model;run.token_usage=max(1,len(content)//2)
    if user:
        session=db.get(ChatSession,session_id) if session_id else None
        visible_message=(display_message or run.input_summary).strip()
        if not session:session=ChatSession(user_id=user.id,title=visible_message[:60],context_type=context_type,context_id=context_id);db.add(session);db.flush()
        user_metadata={"context_type":context_type}
        if attachment_preview and attachment_preview.startswith(("data:image/jpeg;base64,", "data:image/png;base64,")):
            user_metadata["image_preview"]=attachment_preview
        db.add(ChatMessage(session_id=session.id,role="user",content=visible_message,citations_json=[],metadata_json=user_metadata))
        db.add(ChatMessage(session_id=session.id,role="assistant",content=content,citations_json=citations,metadata_json={"run_id":run.id,"provider":provider,"model":model,"confidence":confidence,"confidence_detail":confidence_detail,"generated_at":now.isoformat(),"response_mode":response_mode,"verification":verification.model_dump(),"learning_loop":learning_loop}))
    db.commit()
    return {"run_id":run.id,"session_id":session.id if user else None,"content":content,"citations":citations,"confidence":confidence,"confidence_detail":confidence_detail,"provider":provider,"model":model,"generated_at":now,"verification":verification.model_dump(),"learning_loop":learning_loop}
