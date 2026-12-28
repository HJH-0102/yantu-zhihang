<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { Bot, CheckCircle2, Clock3, RefreshCw, Route, Trash2 } from "lucide-vue-next";
import { api } from "@/services/api";

interface Run {
  id: number;
  task_type: string;
  provider: string;
  model: string;
  status: string;
  input_summary: string;
  output_summary: string;
  started_at: string;
  ended_at: string | null;
  error: string | null;
  token_usage: number;
}

const TASK_LABELS: Record<string, string> = {
  chat: "学习问答",
  school: "院校分析",
  knowledge: "知识讲解",
  question: "题目解析",
  document: "资料检索",
  document_ingestion: "资料解析",
  question_bank_ingestion: "题库资料抽取",
  question_bank_batch_ingestion: "四学科题库归档",
  short_answer_grading: "简答题智能评分",
  error_diagnosis: "错题可能原因分析",
  document_ingestion_detail: "资料解析明细",
  document_chapter_summary: "章节总结",
  resource_generation: "资源生成",
  personalized_resource_bundle: "个性化资源生成",
  profile_dialogue: "画像访谈",
  school_intelligence: "院校情报更新",
  yanzhao_sync: "研招通知同步",
  code_review: "代码智能审校",
  code_test_generation: "代码测试生成",
  interview_question: "复试首题生成",
  interview_follow_up: "复试回答追问",
  interview_report: "复试八维报告",
  speech_synthesis: "在线语音合成",
  speech_transcription: "实时语音转写",
  speech_assessment: "语音能力测评",
};
const STATUS_LABELS: Record<string, string> = {
  completed: "已完成",
  running: "执行中",
  failed: "失败",
  cancelled: "已取消",
  partial: "部分完成",
  warning: "需核对",
};
const AGENT_LABELS: Record<string, string> = {
  RouterAgent: "任务路由 Agent",
  RetrievalAgent: "资料检索 Agent",
  VisionContextAgent: "视觉感知 Agent",
  LearningDiagnosisAgent: "学情诊断 Agent",
  TutorAgent: "学习辅导 Agent",
  PracticeDesignAgent: "练习设计 Agent",
  VerificationAgent: "事实核验 Agent",
  SchoolRecommendationAgent: "院校分析 Agent",
  DocumentIntakeAgent: "资料接收 Agent",
  DocumentOcrAgent: "文档 OCR Agent",
  DocumentParseAgent: "文本解析 Agent",
  DocumentChunkingAgent: "内容分块 Agent",
  DocumentIndexAgent: "本地索引 Agent",
  "题目抽取 Agent": "题目抽取 Agent",
  "题目补全 Agent": "题目补全 Agent",
  "目录归档 Agent": "目录归档 Agent",
  "答案核验 Agent": "答案核验 Agent",
  AnswerRubricAgent: "评分量表 Agent",
  AnswerEvaluationAgent: "作答评价 Agent",
  WrongEvidenceReader: "错题记录读取",
  WrongDiagnosisAgent: "错因分析 Agent",
  DocumentSegmentationAgent: "语义分段 Agent",
  CurriculumRoutingAgent: "课程目录路由 Agent",
  ChapterMappingAgent: "章节归并 Agent",
  ChapterOrchestratorAgent: "章节编排 Agent",
  ChapterSummaryAgent: "章节总结 Agent",
  SchoolContextAgent: "关注院校读取 Agent",
  TrustedSearchAgent: "可信来源检索 Agent",
  SourceVerificationAgent: "来源核验 Agent",
  NotificationSynthesisAgent: "情报归纳 Agent",
  CodeExecutionAgent: "代码执行 Agent",
  CodeReviewAgent: "代码审校 Agent",
  KnowledgeLinkingAgent: "知识关联 Agent",
  TestDesignAgent: "测试设计 Agent",
  InterviewContextAgent: "复试上下文 Agent",
  InterviewTranscriptAgent: "问答记录 Agent",
  InterviewQuestionAgent: "模拟提问 Agent",
  InterviewFollowUpAgent: "回答追问 Agent",
  InterviewTranslationAgent: "双语转换 Agent",
  InterviewEvidenceAgent: "复试证据汇总 Agent",
  InterviewReportAgent: "八维评价 Agent",
  SpeechAssessmentAgent: "语音测评 Agent",
  ReportVerificationAgent: "报告核验 Agent",
  ExternalServiceAgent: "外部服务调用 Agent",
};

const route = useRoute();
const runs = ref<Run[]>([]);
const selected = ref<any>(null);
const loading = ref(true);
const clearing = ref(false);
const deletingRunId = ref<number | null>(null);

const taskLabel = (value: string) => TASK_LABELS[value] || value.replaceAll("_", " ");
const statusLabel = (value: string) => STATUS_LABELS[value] || value;
const agentLabel = (value: string) => AGENT_LABELS[value] || value.replace(/Agent$/, " Agent");
const runtimeLabel = (run: Run) => {
  if (run.provider === "local_agent_pipeline") return "本地解析 Agent 工具链";
  if (["online_speech", "xfyun_speech"].includes(run.provider)) return "在线语音服务";
  return "Agent 核心模型";
};

async function load(): Promise<void> {
  loading.value = true;
  try {
    runs.value = (await api.get("/ai/runs")).data;
    const requested = Number(route.query.run || 0);
    const target = runs.value.find((item) => item.id === requested) || runs.value[0];
    if (requested && !runs.value.some((item) => item.id === requested)) {
      selected.value = (await api.get(`/ai/runs/${requested}`)).data;
    } else if (target) await detail(target);
    else selected.value = null;
  } finally {
    loading.value = false;
  }
}

async function detail(run: Run): Promise<void> {
  selected.value = (await api.get(`/ai/runs/${run.id}`)).data;
}

async function clearRuns(): Promise<void> {
  clearing.value = true;
  try {
    selected.value = null;
    await api.delete("/ai/runs");
    await load();
  } finally {
    clearing.value = false;
  }
}

async function deleteRun(run: Run): Promise<void> {
  if (!['completed', 'failed', 'cancelled'].includes(run.status)) return;
  deletingRunId.value = run.id;
  const deletedIndex = runs.value.findIndex((item) => item.id === run.id);
  const wasSelected = selected.value?.run.id === run.id;
  try {
    await api.delete(`/ai/runs/${run.id}`);
    runs.value = runs.value.filter((item) => item.id !== run.id);
    if (wasSelected) {
      const next = runs.value[Math.min(deletedIndex, runs.value.length - 1)];
      if (next) await detail(next);
      else selected.value = null;
    }
  } finally {
    deletingRunId.value = null;
  }
}

onMounted(() => void load());
</script>

<template>
  <div class="page-stack trace-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">结构化执行摘要</p>
        <h1>多智能体执行轨迹</h1>
        <p>展示路由、工具、引用和验证结论，不展示模型私密思维链。</p>
      </div>
      <div class="heading-actions">
        <a-button @click="load"><RefreshCw :size="14" />刷新</a-button>
        <a-popconfirm
          title="清空已结束的执行轨迹？"
          description="正在执行的任务会保留，此操作无法撤销。"
          ok-text="确认清空"
          cancel-text="取消"
          @confirm="clearRuns"
        >
          <a-button class="clear-list-button" title="清空执行轨迹" :loading="clearing" :disabled="!runs.length">
            <Trash2 :size="14" />清空
          </a-button>
        </a-popconfirm>
      </div>
    </header>

    <a-skeleton v-if="loading" active />
    <a-empty v-else-if="!runs.length" description="完成一次 Agent 任务后会生成轨迹">
      <a-button type="primary" href="#/assistant">打开 AI 助手</a-button>
    </a-empty>
    <section v-else class="trace-layout">
      <aside>
        <article v-for="run in runs" :key="run.id" class="trace-run-item" :class="{ active: selected?.run.id === run.id }">
          <button class="trace-run-select" @click="detail(run)">
            <div><span>{{ taskLabel(run.task_type) }}</span><small>#{{ run.id }}</small></div>
            <strong>{{ run.input_summary }}</strong>
            <footer><span>{{ runtimeLabel(run) }}</span><span :class="run.status">{{ statusLabel(run.status) }}</span></footer>
          </button>
          <a-popconfirm
            v-if="['completed', 'failed', 'cancelled'].includes(run.status)"
            title="删除这条执行轨迹？"
            description="只删除当前记录，此操作无法撤销。"
            ok-text="确认删除"
            cancel-text="取消"
            @confirm="deleteRun(run)"
          >
            <a-button
              class="trace-run-delete"
              type="text"
              danger
              size="small"
              title="删除当前轨迹"
              :loading="deletingRunId === run.id"
              @click.stop
            >
              <Trash2 v-if="deletingRunId !== run.id" :size="13" />
            </a-button>
          </a-popconfirm>
        </article>
      </aside>
      <main v-if="selected">
        <header>
          <div><Route :size="18" /><div><h2>{{ selected.run.input_summary }}</h2><span>{{ runtimeLabel(selected.run) }}<template v-if="selected.run.token_usage"> · {{ selected.run.token_usage }} Token</template></span></div></div>
          <span><Clock3 :size="13" />{{ new Date(selected.run.started_at).toLocaleString() }}</span>
        </header>
        <div class="trace-flow">
          <article v-for="step in selected.steps" :key="step.id">
            <div class="trace-node"><Bot :size="16" /></div>
            <div>
              <header><strong>{{ agentLabel(step.agent_name) }}</strong><span :class="step.status"><CheckCircle2 :size="13" />{{ statusLabel(step.status) }}</span></header>
              <p>{{ step.output_summary }}</p>
              <details v-if="step.tool_calls.length"><summary>工具调用（{{ step.tool_calls.length }}）</summary><pre>{{ JSON.stringify(step.tool_calls, null, 2) }}</pre></details>
              <details v-if="step.citations.length"><summary>引用（{{ step.citations.length }}）</summary><p v-for="citation in step.citations" :key="citation.source_id">{{ citation.document_name }} · #{{ citation.source_id }}</p></details>
            </div>
          </article>
        </div>
        <a-alert type="info" show-icon :message="selected.privacy" />
      </main>
    </section>
  </div>
</template>
