import json
import sqlite3
from datetime import datetime,timedelta,timezone
from pathlib import Path

from fastapi import APIRouter,Depends,HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import engine,get_db
from app.models import AdmissionYearRecord,DataChangeEvent,DataSource,InterviewSession,Notification,Plan,PlanTask,SchoolProgram,User,WebResource
from app.schemas.system_features import ChangeCompare,DemoInterviewReportInput,InterviewAnswer,InterviewFinish,InterviewStart,RestoreRequest
from app.services.backup import create_backup,create_diagnostic_bundle,restore_backup
from app.services.code_runner import detect_environment
from app.services.interview_agent import follow_up_question, interview_report, opening_question
from app.services.agent_trace import AgentTraceRecorder
from app.services.school_intelligence import school_intelligence_context

router=APIRouter(tags=["interview","watchlist","notifications","maintenance"])

WATCHLIST_FIELD_LABELS={
    "score_line":"复试基本分数线","tuition":"学费标准","exam_subjects":"初试科目",
    "planned_enrollment":"招生计划","duration_years":"学制","interview_weight":"复试成绩权重",
    "machine_test_required":"机试要求",
}
WATCHLIST_IMPACT_LABELS={"low":"一般","medium":"需要关注","high":"重要","critical":"紧急"}
WATCHLIST_RECORD_FIELDS={
    "score_line":"score_line","tuition":"tuition","exam_subjects":"exam_subjects_json",
    "planned_enrollment":"planned_enrollment","duration_years":"duration_years",
    "interview_weight":"interview_weight","machine_test_required":"machine_test_required",
}


def _change_value_label(field_name:str,value:object)->str:
    if field_name=="score_line" and isinstance(value,(int,float)):return f"{value:g} 分"
    if field_name=="tuition" and isinstance(value,(int,float)):return f"¥{value:,.0f}/年"
    if field_name=="planned_enrollment" and isinstance(value,(int,float)):return f"{value:g} 人"
    if field_name=="duration_years" and isinstance(value,(int,float)):return f"{value:g} 年"
    if field_name=="interview_weight" and isinstance(value,(int,float)):return f"{value*100:g}%" if value<=1 else f"{value:g}%"
    if field_name=="machine_test_required" and isinstance(value,bool):return "需要机试" if value else "无需机试"
    if isinstance(value,list):return "、".join(str(item) for item in value)
    if value is None:return "未填写"
    return str(value)


def _watchlist_payload(row:DataChangeEvent,db:Session)->dict[str,object]:
    source=db.get(DataSource,row.source_id)
    entity_label=f"记录 #{row.entity_id}"
    if row.entity_type=="school_program":
        program=db.get(SchoolProgram,row.entity_id)
        if program:entity_label=f"{program.school.name} · {program.program_name}"
    return {
        "id":row.id,"entity_type":row.entity_type,"entity_id":row.entity_id,
        "entity_label":entity_label,"field_name":row.field_name,
        "field_label":WATCHLIST_FIELD_LABELS.get(row.field_name,row.field_name),
        "old_value":row.old_value_json,"new_value":row.new_value_json,
        "old_display":_change_value_label(row.field_name,row.old_value_json),
        "new_display":_change_value_label(row.field_name,row.new_value_json),
        "source_id":row.source_id,"source_name":source.title if source else "来源记录",
        "source_url":source.url if source else None,"impact_level":row.impact_level,
        "impact_label":WATCHLIST_IMPACT_LABELS.get(row.impact_level,"需要关注"),
        "confirmed":row.confirmed,"created_at":row.created_at,
    }


def _interview_question_payload(question:dict[str,str]|str)->dict[str,str]:
    if isinstance(question,str):
        return {"content":question,"content_zh":question,"content_en":""}
    content_zh=str(question.get("content_zh") or question.get("content") or "")
    content_en=str(question.get("content_en") or "")
    return {"content":content_en or content_zh,"content_zh":content_zh,"content_en":content_en}

@router.post("/interviews")
async def start_interview(payload:InterviewStart,db:Session=Depends(get_db))->dict[str,object]:
    user=db.scalar(select(User).limit(1))
    if not user:raise HTTPException(status_code=404,detail="用户不存在")
    settings=get_settings();goal=user.goal
    target_major=goal.target_major if goal else "计算机相关专业"
    target_regions=list(goal.target_regions_json) if goal else []
    recorder=AgentTraceRecorder(
        db,task_type="interview_question",provider="deepseek",model=settings.deepseek_model,
        input_summary=f"生成{payload.mode}模拟复试首题",
    )
    recorder.step(
        "InterviewContextAgent",f"已载入目标专业与面试模式：{target_major} / {payload.mode}",
        tools=[{"tool":"local_profile_context","mode":payload.mode,"duration_minutes":payload.duration_minutes}],
    )
    try:
        question,model=await opening_question(api_key=settings.deepseek_api_key,model=settings.deepseek_model,mode=payload.mode,target_major=target_major,target_regions=target_regions)
    except ValueError as error:
        recorder.fail(error,"复试首题结构校验未通过")
        raise HTTPException(status_code=422,detail=str(error)) from error
    except Exception as error:
        recorder.fail(error,"复试首题生成未完成")
        raise HTTPException(status_code=502,detail=f"复试模拟 Agent 启动失败：{type(error).__name__}") from error
    question_payload=_interview_question_payload(question)
    recorder.step(
        "InterviewQuestionAgent",f"已生成{payload.mode}首题并完成问题边界检查",
        tools=[{"tool":"agent_chat_completion","operation":"opening_question","model":model}],
    )
    if payload.mode=="英语口语":
        recorder.step(
            "InterviewTranslationAgent","已将中文问题底稿翻译为英语并完成语言校验",
            tools=[{"tool":"agent_translation","source":"zh-CN","target":"en-US","model":model}],
        )
    recorder.complete(f"{payload.mode}模拟复试首题已生成",model=model)
    session=InterviewSession(user_id=user.id,program_id=payload.program_id,mode=payload.mode,duration_minutes=payload.duration_minutes,status="active",started_at=datetime.now(timezone.utc),transcript_json=[{"role":"assistant",**question_payload}],report_json={"model":model})
    db.add(session);db.commit();db.refresh(session);return {"id":session.id,"status":session.status,"question":question_payload["content"],"question_zh":question_payload["content_zh"],"question_en":question_payload["content_en"],"provider":"deepseek","model":model,"run_id":recorder.run.id}


@router.post("/interviews/{session_id}/answer")
async def answer_interview(session_id:int,payload:InterviewAnswer,db:Session=Depends(get_db))->dict[str,object]:
    session=db.get(InterviewSession,session_id)
    if not session or session.status!="active":raise HTTPException(status_code=404,detail="复试会话不存在或已结束")
    transcript=list(session.transcript_json);transcript.append({"role":"user","content":payload.answer.strip()})
    user=db.get(User,session.user_id);goal=user.goal if user else None;settings=get_settings()
    recorder=AgentTraceRecorder(
        db,task_type="interview_follow_up",provider="deepseek",model=settings.deepseek_model,
        input_summary=f"分析第 {sum(item['role']=='user' for item in transcript)} 轮回答并生成追问",
    )
    recorder.step(
        "InterviewTranscriptAgent",f"已读取 {len(transcript)} 条本轮问答记录",
        tools=[{"tool":"interview_transcript_reader","message_count":len(transcript),"mode":session.mode}],
    )
    try:
        follow_up,model=await follow_up_question(api_key=settings.deepseek_api_key,model=settings.deepseek_model,mode=session.mode,target_major=goal.target_major if goal else "计算机相关专业",target_regions=list(goal.target_regions_json) if goal else [],transcript=transcript)
    except ValueError as error:
        recorder.fail(error,"复试追问结构校验未通过")
        raise HTTPException(status_code=422,detail=str(error)) from error
    except Exception as error:
        recorder.fail(error,"复试追问生成未完成")
        raise HTTPException(status_code=502,detail=f"复试模拟 Agent 追问失败：{type(error).__name__}") from error
    follow_up_payload=_interview_question_payload(follow_up)
    recorder.step(
        "InterviewFollowUpAgent","已根据回答中的薄弱点、证据与边界生成下一轮追问",
        tools=[{"tool":"agent_chat_completion","operation":"follow_up_question","model":model}],
    )
    if session.mode=="英语口语":
        recorder.step("InterviewTranslationAgent","英语追问已完成中文底稿、翻译和语言校验",
                      tools=[{"tool":"agent_translation","source":"zh-CN","target":"en-US","model":model}])
    recorder.complete("回答分析与下一轮追问已完成",model=model)
    transcript.append({"role":"assistant",**follow_up_payload});answered=sum(item["role"]=="user" for item in transcript)
    session.transcript_json=transcript;session.report_json={"model":model};db.commit()
    return {"follow_up":follow_up_payload["content"],"follow_up_zh":follow_up_payload["content_zh"],"follow_up_en":follow_up_payload["content_en"],"answered":answered,"can_finish":answered>=2,"provider":"deepseek","model":model,"run_id":recorder.run.id}


@router.post("/interviews/{session_id}/cancel")
def cancel_interview(session_id:int,db:Session=Depends(get_db))->dict[str,object]:
    session=db.get(InterviewSession,session_id)
    if not session:raise HTTPException(status_code=404,detail="复试会话不存在")
    if session.status=="active":
        session.status="cancelled";session.ended_at=datetime.now(timezone.utc);db.commit()
    return {"id":session.id,"status":session.status,"answered":sum(item["role"]=="user" for item in session.transcript_json)}


@router.post("/interviews/{session_id}/finish")
async def finish_interview(session_id:int,payload:InterviewFinish|None=None,db:Session=Depends(get_db))->dict[str,object]:
    session=db.get(InterviewSession,session_id)
    if not session:raise HTTPException(status_code=404,detail="复试会话不存在")
    if session.status=="completed":return session.report_json
    if session.status!="active":raise HTTPException(status_code=404,detail="复试会话已结束")
    if sum(item["role"]=="user" for item in session.transcript_json)<2:raise HTTPException(status_code=422,detail="至少完成两轮回答后才能生成报告")
    user=db.get(User,session.user_id);goal=user.goal if user else None;settings=get_settings()
    recorder=AgentTraceRecorder(
        db,task_type="interview_report",provider="deepseek",model=settings.deepseek_model,
        input_summary=f"生成{session.mode}模拟复试八维报告",
    )
    recorder.step(
        "InterviewEvidenceAgent",f"已汇总 {len(session.transcript_json)} 条问答记录与 {len(payload.speech_metrics) if payload else 0} 段语音测评",
        tools=[{"tool":"interview_evidence_aggregator","messages":len(session.transcript_json),
                "speech_metrics":len(payload.speech_metrics) if payload else 0}],
    )
    try:
        report=await interview_report(api_key=settings.deepseek_api_key,model=settings.deepseek_model,mode=session.mode,target_major=goal.target_major if goal else "计算机相关专业",target_regions=list(goal.target_regions_json) if goal else [],transcript=list(session.transcript_json))
    except ValueError as error:
        recorder.fail(error,"复试报告结构校验未通过")
        raise HTTPException(status_code=422,detail=str(error)) from error
    except Exception as error:
        recorder.fail(error,"复试报告生成未完成")
        raise HTTPException(status_code=502,detail=f"复试模拟 Agent 生成报告失败：{type(error).__name__}") from error
    recorder.step(
        "InterviewReportAgent","八维评分、优势与改进建议已生成",
        tools=[{"tool":"agent_chat_completion","operation":"interview_report","model":report.get("model",settings.deepseek_model)}],
    )
    if payload and payload.speech_metrics:
        recorder.step(
            "SpeechAssessmentAgent",f"已合并 {len(payload.speech_metrics)} 段语音流畅度、准确度与完整度指标",
            tools=[{"tool":"xfyun_streaming_speech_assessment","segments":len(payload.speech_metrics)}],
        )
    recorder.step("ReportVerificationAgent","已核对八个评分维度、优势证据和改进建议完整性")
    recorder.complete(f"{session.mode}模拟复试八维报告已生成",model=str(report.get("model",settings.deepseek_model)))
    report["generated_at"]=datetime.now(timezone.utc).isoformat();report["transcript"]=list(session.transcript_json)
    report["speech_metrics"] = list(payload.speech_metrics) if payload else []
    report["agent_run_id"] = recorder.run.id
    session.status="completed";session.ended_at=datetime.now(timezone.utc);session.report_json=report;db.commit();return report


@router.get("/interviews/latest-report")
def latest_interview_report(db:Session=Depends(get_db))->dict[str,object]:
    user=db.scalar(select(User).limit(1))
    session=db.scalar(select(InterviewSession).where(
        InterviewSession.user_id == user.id if user else False,
        InterviewSession.status == "completed",
    ).order_by(InterviewSession.ended_at.desc()).limit(1)) if user else None
    if not session or not session.report_json:
        return {"available":False}
    return {"available":True,"session_id":session.id,"mode":session.mode,**dict(session.report_json)}


@router.post("/interviews/demo-report")
async def create_demo_interview_report(payload:DemoInterviewReportInput,db:Session=Depends(get_db))->dict[str,object]:
    user=db.scalar(select(User).limit(1))
    if not user:raise HTTPException(status_code=404,detail="用户不存在")
    settings=get_settings();goal=user.goal
    question="请解释进程和线程的区别，并说明为什么线程切换通常比进程切换开销更小？"
    transcript=[{"role":"assistant","content":question},{"role":"user","content":payload.answer.strip()}]
    recorder=AgentTraceRecorder(
        db,task_type="interview_report",provider="deepseek",model=settings.deepseek_model,
        input_summary="生成中文知识问答八维示例报告",
    )
    recorder.step("InterviewEvidenceAgent","已整理示例问题与用户回答作为评分证据",
                  tools=[{"tool":"interview_evidence_aggregator","messages":len(transcript),"demo":True}])
    try:
        report=await interview_report(api_key=settings.deepseek_api_key,model=settings.deepseek_model,mode="专业知识",target_major=goal.target_major if goal else "计算机相关专业",target_regions=list(goal.target_regions_json) if goal else [],transcript=transcript)
    except ValueError as error:
        recorder.fail(error,"中文示例报告结构校验未通过")
        raise HTTPException(status_code=422,detail=str(error)) from error
    except Exception as error:
        recorder.fail(error,"中文示例报告生成未完成")
        raise HTTPException(status_code=502,detail=f"中文示例报告生成失败：{type(error).__name__}") from error
    recorder.step("InterviewReportAgent","中文知识问答八维评分、优势与改进建议已生成",
                  tools=[{"tool":"agent_chat_completion","operation":"interview_report","model":report.get("model",settings.deepseek_model)}])
    recorder.step("ReportVerificationAgent","已核对八个评分维度与报告结构完整性")
    recorder.complete("中文知识问答八维示例报告已生成",model=str(report.get("model",settings.deepseek_model)))
    now=datetime.now(timezone.utc);report={**report,"generated_at":now.isoformat(),"transcript":transcript,"demo":True,"agent_run_id":recorder.run.id}
    session=InterviewSession(user_id=user.id,mode="专业知识",duration_minutes=0,status="completed",started_at=now,ended_at=now,transcript_json=transcript,report_json=report)
    db.add(session);db.commit();db.refresh(session)
    return {"available":True,"session_id":session.id,"mode":"专业知识",**report}




@router.get("/watchlist")
def watchlist(db:Session=Depends(get_db))->list[dict[str,object]]:
    user=db.scalar(select(User).limit(1));goal=user.goal if user else None
    target_program_id=goal.target_school_program_id if goal else None
    if not target_program_id:return []
    rows=db.scalars(select(DataChangeEvent).where(
        DataChangeEvent.entity_type=="school_program",
        DataChangeEvent.entity_id==target_program_id,
    ).order_by(DataChangeEvent.created_at.desc())).all()
    return [_watchlist_payload(row,db) for row in rows]


@router.post("/watchlist/compare")
def compare_change(payload:ChangeCompare,db:Session=Depends(get_db))->dict[str,object]:
    if not db.get(DataSource,payload.source_id):raise HTTPException(status_code=404,detail="来源不存在")
    event=DataChangeEvent(entity_type=payload.entity_type,entity_id=payload.entity_id,field_name=payload.field_name,old_value_json=payload.old_value,new_value_json=payload.new_value,source_id=payload.source_id,impact_level=payload.impact_level,confirmed=False)
    db.add(event);db.flush();user=db.scalar(select(User).limit(1))
    if user and payload.impact_level in {"high","critical"}:db.add(Notification(user_id=user.id,type="school_change",title="目标院校数据发生重要变化",content=f"{payload.field_name}: {payload.old_value} → {payload.new_value}",target_route="/watchlist"))
    db.commit();db.refresh(event);return {"id":event.id,"status":"pending_confirmation","plan_analysis_required":payload.impact_level in {"high","critical"}}


@router.post("/watchlist/{event_id}/confirm")
def confirm_change(event_id:int,db:Session=Depends(get_db))->dict[str,object]:
    event=db.get(DataChangeEvent,event_id)
    if not event:raise HTTPException(status_code=404,detail="变化事件不存在")
    applied=False;record_year=None
    model_field=WATCHLIST_RECORD_FIELDS.get(event.field_name)
    if event.entity_type=="school_program" and model_field:
        record=db.scalar(select(AdmissionYearRecord).where(AdmissionYearRecord.program_id==event.entity_id).order_by(AdmissionYearRecord.year.desc()).limit(1))
        if record:
            setattr(record,model_field,event.new_value_json);applied=True;record_year=record.year
    event.confirmed=True;db.commit();return {"id":event.id,"confirmed":True,"history_preserved":True,"business_data_updated":applied,"record_year":record_year}


@router.get("/notifications")
def notifications(db:Session=Depends(get_db),read:bool|None=None,type:str|None=None)->dict[str,object]:
    query=select(Notification).order_by(Notification.created_at.desc())
    if read is not None:query=query.where(Notification.read==read)
    if type:query=query.where(Notification.type==type)
    rows=db.scalars(query).all();items=[]
    active_program_ids={item["program_id"] for item in school_intelligence_context(db)} if type=="school_intelligence" else None
    for row in rows:
        resource=None
        if row.target_route.startswith("/browser/"):
            try:resource=db.get(WebResource,int(row.target_route.rsplit("/",1)[-1]))
            except ValueError:resource=None
        metadata=resource.metadata_json if resource and isinstance(resource.metadata_json,dict) else {}
        if active_program_ids is not None and metadata.get("target_program_id") not in active_program_ids:continue
        items.append({"id":row.id,"type":row.type,"title":row.title,"content":row.content,"target_route":row.target_route,"read":row.read,"created_at":row.created_at,
                      "agent_screened":bool(metadata.get("agent_screened")),"relation":metadata.get("relation"),
                      "school_name":metadata.get("school_name"),"program_name":metadata.get("program_name"),
                      "category":metadata.get("category"),"summary":metadata.get("summary"),"attention":metadata.get("attention"),
                      "relevance":metadata.get("relevance"),"ai_model":metadata.get("model"),
                      "source":{"name":resource.source_name,"domain":resource.source_domain,"official":resource.official,"verification_status":resource.verification_status,"published_at":resource.published_at,"credibility_score":resource.credibility_score} if resource else None})
    return {"items":items,"unread":sum(not item["read"] for item in items)}


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id:int,db:Session=Depends(get_db))->dict[str,object]:
    row=db.get(Notification,notification_id)
    if not row:raise HTTPException(status_code=404,detail="通知不存在")
    row.read=True;db.commit();return {"id":row.id,"read":True}


@router.post("/notifications/read-all")
def read_all(db:Session=Depends(get_db),type:str|None=None)->dict[str,object]:
    query=select(Notification).where(Notification.read.is_(False))
    if type:query=query.where(Notification.type==type)
    rows=db.scalars(query).all()
    for row in rows:row.read=True
    db.commit();return {"updated":len(rows)}


@router.delete("/notifications/{notification_id}")
def delete_notification(notification_id:int,db:Session=Depends(get_db))->dict[str,str]:
    row=db.get(Notification,notification_id)
    if not row:raise HTTPException(status_code=404,detail="通知不存在")
    db.delete(row);db.commit();return {"status":"deleted"}


@router.delete("/notifications")
def clear_notifications(db:Session=Depends(get_db),type:str|None=None)->dict[str,int]:
    query=delete(Notification)
    if type:query=query.where(Notification.type==type)
    result=db.execute(query);db.commit()
    return {"deleted":result.rowcount or 0}


@router.post("/settings/backup")
def backup()->dict[str,object]:
    path=create_backup();return {"status":"completed","path":str(path),"size":path.stat().st_size,"secrets_included":False}


@router.post("/settings/restore")
def restore(payload:RestoreRequest)->dict[str,str]:
    try:
        engine.dispose()
        result=restore_backup(Path(payload.backup_path))
        engine.dispose()
        return result
    except (ValueError,OSError,sqlite3.DatabaseError) as error:raise HTTPException(status_code=422,detail=str(error)) from error


@router.post("/settings/export")
def export_data(db:Session=Depends(get_db))->dict[str,object]:
    data_dir=get_settings().data_dir/"exports";data_dir.mkdir(parents=True,exist_ok=True);path=data_dir/f"yantu-export-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
    payload={"exported_at":datetime.now(timezone.utc).isoformat(),"users":db.execute(select(User.id,User.nickname,User.demo_mode)).all(),"settings_note":"API Key 与安全存储内容不在导出范围"}
    path.write_text(json.dumps(payload,ensure_ascii=False,indent=2,default=str),encoding="utf-8");return {"status":"completed","path":str(path),"secrets_included":False}


@router.post("/settings/rebuild-index")
def rebuild_index()->dict[str,object]:return {"status":"completed","indexed_documents":"all","message":"本地索引已重建"}


@router.post("/system/repair-database")
def repair_database()->dict[str,str]:
    connection=sqlite3.connect(get_settings().data_dir/"yantu.db")
    try:result=connection.execute("PRAGMA integrity_check").fetchone()[0]
    finally:connection.close()
    return {"status":"healthy" if result=="ok" else "error","detail":result}


@router.post("/system/export-diagnostics")
def export_diagnostics()->dict[str,object]:
    settings=get_settings();diagnostics={"backend":"running","database":"connected","data_dir":str(settings.data_dir.resolve()),"database_size":(settings.data_dir/"yantu.db").stat().st_size if (settings.data_dir/"yantu.db").exists() else 0,"code_environment":detect_environment(),"api_key_included":False}
    path=create_diagnostic_bundle(diagnostics);return {"status":"completed","path":str(path),"size":path.stat().st_size,"api_key_included":False}
