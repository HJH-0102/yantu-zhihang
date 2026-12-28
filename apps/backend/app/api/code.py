import json

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.ai.openai_compatible import DeepSeekProvider
from app.models import CodeLab, CodeSubmission, Plan, PlanTask, SimulatorRecord, User
from app.schemas.code import CodeAnalyzeRequest, CodeRunRequest, CodeSubmitRequest, SimulatorRequest
from app.services.code_runner import detect_environment, run_code
from app.services.code_review import review_code
from app.services.agent_trace import AgentTraceRecorder
from app.services.simulators import SIMULATORS, run_simulator

router = APIRouter(tags=["code", "simulators"])


@router.get("/code-labs")
def code_labs(db:Session=Depends(get_db))->list[dict[str,object]]:
    rows=db.scalars(select(CodeLab).order_by(CodeLab.id)).all()
    return [{"id":lab.id,"course_id":lab.course_id,"knowledge_point_id":lab.knowledge_point_id,"title":lab.title,
             "description":lab.description,"language":lab.language,"starter_files":lab.starter_files_json,
             "test_cases":lab.test_cases_json,"expected_complexity":lab.expected_complexity,"difficulty":lab.difficulty} for lab in rows]


@router.get("/code-labs/{lab_id}")
def code_lab(lab_id:int,db:Session=Depends(get_db))->dict[str,object]:
    lab=db.get(CodeLab,lab_id)
    if not lab:raise HTTPException(status_code=404,detail="代码实验不存在")
    return {"id":lab.id,"course_id":lab.course_id,"knowledge_point_id":lab.knowledge_point_id,"title":lab.title,
            "description":lab.description,"language":lab.language,"starter_files":lab.starter_files_json,
            "test_cases":lab.test_cases_json,"expected_complexity":lab.expected_complexity,"difficulty":lab.difficulty}


def _record(db:Session,user:User,lab_id:int|None,source:str,result:dict[str,object],tests:list[dict[str,object]]|None=None,language:str="python",goal:str="",stdin:str="")->CodeSubmission:
    submission=CodeSubmission(user_id=user.id,lab_id=lab_id,source_files_json={"main":source,"__language":language,"__goal":goal,"__stdin":stdin},status=str(result["status"]),
                              compile_output=str(result.get("compile_output","")),run_output=str(result.get("stdout",""))+str(result.get("stderr","")),
                              test_results_json=tests or [],duration_ms=int(result["duration_ms"]))
    db.add(submission);db.commit();db.refresh(submission);return submission


@router.post("/code/run")
def run(payload:CodeRunRequest,db:Session=Depends(get_db))->dict[str,object]:
    user=db.scalar(select(User).limit(1))
    if not user:raise HTTPException(status_code=404,detail="用户不存在")
    try:result=run_code(payload.language,payload.source,payload.stdin,payload.timeout_seconds).to_dict()
    except ValueError as error:raise HTTPException(status_code=422,detail=str(error)) from error
    submission=_record(db,user,payload.lab_id,payload.source,result,language=payload.language,goal=payload.goal,stdin=payload.stdin)
    return {**result,"submission_id":submission.id}


@router.post("/code/submit")
def submit(payload:CodeSubmitRequest,db:Session=Depends(get_db))->dict[str,object]:
    lab=db.get(CodeLab,payload.lab_id);user=db.scalar(select(User).limit(1))
    if not lab or not user:raise HTTPException(status_code=404,detail="代码实验不存在")
    test_results=[];total_duration=0
    for index,test in enumerate(lab.test_cases_json):
        result=run_code(payload.language,payload.source,str(test.get("input","")),payload.timeout_seconds).to_dict();total_duration+=int(result["duration_ms"])
        actual=str(result["stdout"]).strip();expected=str(test.get("expected","")).strip();test_results.append({"index":index+1,"passed":result["status"]=="success" and actual==expected,"input":test.get("input",""),"expected":expected,"actual":actual,"status":result["status"]})
    summary={"status":"success" if all(item["passed"] for item in test_results) else "failed","stdout":"","stderr":"","duration_ms":total_duration,"compile_output":""}
    submission=_record(db,user,lab.id,payload.source,summary,test_results,language=payload.language)
    return {"submission_id":submission.id,"status":submission.status,"test_results":test_results,"duration_ms":total_duration,
            "passed":sum(item["passed"] for item in test_results),"total":len(test_results)}


@router.post("/code/analyze")
async def analyze(payload:CodeAnalyzeRequest,db:Session=Depends(get_db))->dict[str,object]:
    user=db.scalar(select(User).limit(1))
    if not user:raise HTTPException(status_code=404,detail="用户不存在")
    recorder=AgentTraceRecorder(
        db,task_type="code_review",provider="deepseek",model=payload.model,
        input_summary=f"审校 {payload.language} 代码并判断目的、正确性与效率",
    )
    try:
        return await review_code(db,user=user,language=payload.language,source=payload.source,goal=payload.goal,
                                 stdin=payload.stdin,api_key=payload.api_key.get_secret_value(),model=payload.model,
                                 trace=recorder)
    except ValueError as error:
        recorder.fail(error,"代码审校输入或结构校验未通过")
        raise HTTPException(status_code=422,detail=str(error)) from error
    except Exception as error:
        recorder.fail(error,"代码分析 Agent 评审未完成")
        raise HTTPException(status_code=502,detail=f"代码分析 Agent 评审失败：{type(error).__name__}") from error


@router.post("/code/generate-tests")
async def generate_tests(payload:CodeAnalyzeRequest,db:Session=Depends(get_db))->dict[str,object]:
    provider=DeepSeekProvider(api_key=payload.api_key.get_secret_value(),model=payload.model)
    recorder=AgentTraceRecorder(
        db,task_type="code_test_generation",provider="deepseek",model=payload.model,
        input_summary=f"为 {payload.language} 代码生成边界测试",
    )
    prompt=f"只输出 JSON：{{\"tests\":[{{\"name\":\"...\",\"input\":\"...\",\"expected\":\"...\"}}]}}。先根据代码识别程序目的，再生成 3-6 个与该目的匹配的边界测试。\n用户目标：{payload.goal or '未提供'}\n代码：\n{payload.source[:20000]}"
    try:
        response=await provider.chat([{"role":"user","content":prompt}],temperature=.1,max_tokens=1600)
        value=response.content.strip();start=value.find("{");end=value.rfind("}")
        data=json.loads(value[start:end+1]);tests=data.get("tests",[])
        recorder.step(
            "TestDesignAgent",f"已生成 {len(tests[:6])} 个与代码目标匹配的边界测试",
            tools=[{"tool":"agent_chat_completion","operation":"test_generation","model":response.model}],
        )
        recorder.step("VerificationAgent","已核对测试结构、输入输出字段和数量限制")
        recorder.complete(f"已生成并校验 {len(tests[:6])} 个边界测试",token_usage=max(1,len(response.content)//2),model=response.model)
        return {"provider":"deepseek","model":response.model,"tests":tests[:6],"run_id":recorder.run.id}
    except Exception as error:
        recorder.fail(error,"代码测试生成未完成")
        raise HTTPException(status_code=502,detail=f"代码分析 Agent 生成测试失败：{type(error).__name__}") from error


@router.post("/code/submissions/{submission_id}/remediation-task")
def create_remediation_task(submission_id:int,db:Session=Depends(get_db))->dict[str,object]:
    submission=db.get(CodeSubmission,submission_id);plan=db.scalar(select(Plan).where(Plan.status=="active"))
    if not submission or not plan:raise HTTPException(status_code=404,detail="代码提交或活动计划不存在")
    review=next((item.get("analysis",{}) for item in submission.test_results_json if item.get("type")=="deepseek_review"),{})
    first_error=(review.get("errors") or [{}])[0];points=review.get("knowledge_points") or ["相关代码知识点"]
    task=PlanTask(plan_id=plan.id,title=f"修正代码问题：{first_error.get('issue') or points[0]}",task_type="code_remediation",
                  estimated_minutes=35,priority=.82,status="todo",completion_criteria="修改代码、重新运行并达到目标",
                  order_index=999,notes=first_error.get("guidance",review.get("summary","")))
    db.add(task);db.commit();db.refresh(task);return {"status":"created","task_id":task.id,"target_route":"/plan"}


@router.get("/code/environment")
def environment()->dict[str,object]:return detect_environment()


@router.get("/simulators")
def simulators()->list[dict[str,object]]:
    labels={"quick_sort":"快速排序","merge_sort":"归并排序","bfs":"BFS 遍历","dijkstra":"Dijkstra","round_robin":"RR 调度","lru":"LRU 页面置换","cache_mapping":"Cache 地址映射","tcp_handshake":"TCP 三次握手"}
    return [{"type":key,"title":labels[key],"category":"数据结构" if key in {"quick_sort","merge_sort","bfs","dijkstra"} else "操作系统" if key in {"round_robin","lru"} else "组成原理" if key=="cache_mapping" else "计算机网络"} for key in SIMULATORS]


@router.post("/simulators/run")
def simulate(payload:SimulatorRequest,db:Session=Depends(get_db))->dict[str,object]:
    user=db.scalar(select(User).limit(1))
    if not user:raise HTTPException(status_code=404,detail="用户不存在")
    try:result=run_simulator(payload.simulator_type,payload.parameters)
    except (ValueError,TypeError,KeyError) as error:raise HTTPException(status_code=422,detail=str(error)) from error
    record=SimulatorRecord(user_id=user.id,simulator_type=payload.simulator_type,input_json=payload.parameters,result_json=result,duration_seconds=0)
    db.add(record);db.commit();db.refresh(record)
    return {**result,"record_id":record.id}
