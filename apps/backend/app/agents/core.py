from app.agents.base import Agent
from app.agents.schemas import RouterInput,RouterOutput,VerificationInput,VerificationOutput


class RouterAgent(Agent[RouterInput,RouterOutput]):
    name="RouterAgent";description="识别任务并选择业务 Agent";input_schema=RouterInput;output_schema=RouterOutput
    async def run(self,context:dict[str,object],input_data:RouterInput)->RouterOutput:
        query=input_data.query
        if "择校" in query:task,agent="school_recommendation","SchoolRecommendationAgent"
        elif "计划" in query:task,agent="plan","PlanningAgent"
        elif "代码" in query:task,agent="code_analysis","CodeMentorAgent"
        elif "面试" in query or "复试" in query:task,agent="interview","InterviewAgent"
        else:task,agent="chat","TutorAgent"
        return RouterOutput(task_type=task,agent_name=agent,reason_summary="根据用户显式关键词和当前页面上下文路由")


class VerificationAgent(Agent[VerificationInput,VerificationOutput]):
    name="VerificationAgent";description="检查引用、绝对承诺和可展示输出";input_schema=VerificationInput;output_schema=VerificationOutput
    async def run(self,context:dict[str,object],input_data:VerificationInput)->VerificationOutput:
        warnings=[]
        if any(word in input_data.content for word in ["保证录取","稳上","准确概率"]):warnings.append("输出包含禁止的绝对录取表述")
        if not input_data.citations:warnings.append("未基于本地资料，已标记为通用解释")
        return VerificationOutput(status="failed" if warnings and "禁止" in warnings[0] else ("warning" if warnings else "passed"),warnings=warnings)

