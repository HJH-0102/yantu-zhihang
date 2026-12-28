<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import {
  ArrowRight,
  BadgeCheck,
  BrainCircuit,
  CalendarClock,
  Check,
  Clock3,
  FlaskConical,
  Gauge,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Target,
  UserRoundSearch,
  Workflow,
} from "lucide-vue-next";
import { useDashboardStore } from "@/stores/dashboard";
import { api } from "@/services/api";
import { message } from "ant-design-vue";
import { useRouter } from "vue-router";

const dashboard = useDashboardStore();
const router = useRouter();
const now = ref(Date.now());
const examOpen = ref(false);
const examYear = ref(2027);
const examStage = ref<"initial" | "interview">("initial");
const examDate = ref("");
const adviceOpen = ref(false);
const creatingAdviceTask = ref(false);
const strategyOpen = ref(false);
const strategyDailyMinutes = ref(300);
const selectedStrategy = ref<"recovery" | "balanced" | "sprint">("recovery");
const strategyPreview = ref<{ diff: Array<{ title: string; estimated_minutes: number; reason: string }>; planned_minutes: number; capacity_minutes: number; buffer_minutes: number } | null>(null);
const strategyBusy = ref(false);
const profileSummary = ref({ dimensions: 0, evidence: 0 });
const latestBundle = ref<{
  id: number;
  status: string;
  pipeline: Array<{ status: string }>;
  learning_path: Array<{ task_id?: number }>;
  verification: { status?: string; evidence_count?: number };
  resources: Array<{ usage_status: string }>;
} | null>(null);
let clock = 0;
const countdown = computed(() => dashboard.data?.exam_target.days_remaining ?? 0);
const nextTask = computed(() => dashboard.data?.tasks.find((task) => task.status !== "done") ?? null);
const primaryActionLabel = computed(() => {
  if (!nextTask.value) return localStorage.getItem("yantu.lastLearningRoute") ? "继续上次学习" : "安排今日任务";
  return dashboard.data?.active_timer ? "查看进行中的任务" : "开始今日任务";
});
const todaySeconds = computed(() => {
  const base = dashboard.data?.today_seconds ?? 0;
  return base + (dashboard.data?.active_timer ? Math.max(0, Math.floor((now.value - dashboard.loadedAt) / 1000)) : 0);
});
const todayDuration = computed(() => {
  const hours = Math.floor(todaySeconds.value / 3600);
  const minutes = Math.floor((todaySeconds.value % 3600) / 60);
  return `${hours}h ${minutes}m`;
});
const activeClock = computed(() => {
  const seconds = (dashboard.data?.active_timer?.elapsed_seconds ?? 0) + Math.max(0, Math.floor((now.value - dashboard.loadedAt) / 1000));
  return [Math.floor(seconds / 3600), Math.floor((seconds % 3600) / 60), seconds % 60].map((item) => String(item).padStart(2, "0")).join(":");
});
const studyPercent = computed(() =>
  Math.min(
    100,
    Math.round(
      (100 * (todaySeconds.value / 60)) /
        Math.max(1, dashboard.data?.daily_goal_minutes ?? 300),
    ),
  ),
);
function taskScheduleLabel(task: { due_at: string | null }): string {
  if (!task.due_at) return "未设置日期";
  const due = new Date(task.due_at);
  const today = new Date();
  const dueDay = new Date(due.getFullYear(), due.getMonth(), due.getDate()).getTime();
  const todayDay = new Date(today.getFullYear(), today.getMonth(), today.getDate()).getTime();
  return dueDay < todayDay ? "已逾期" : "今天";
}
function riskGuidance(risk: string): string {
  if (risk.includes("逾期")) return "前往备考计划重新安排日期或完成优先任务。";
  if (risk.includes("掌握度")) return "优先进入对应课程复习，并完成一次针对性练习。";
  return "查看相关学习证据后再调整计划。";
}
async function continueToday(): Promise<void> {
  const task = nextTask.value;
  if (!task) {
    await router.push(localStorage.getItem("yantu.lastLearningRoute") || "/plan");
    return;
  }
  if (!dashboard.data?.active_timer) {
    await dashboard.startTimer(task.id);
    message.success(`已开始计时：${task.title}`);
  }
  const route = task.task_type === "lab"
    ? `/code-lab?task=${task.id}${task.course_id ? `&course=${task.course_id}` : ""}`
    : task.task_type === "practice" || task.task_type === "exam"
      ? `/questions?resume=1${task.course_id ? `&course=${task.course_id}` : ""}`
      : task.course_id
        ? `/courses/${task.course_id}/workspace?task=${task.id}${task.knowledge_point_id ? `&point=${task.knowledge_point_id}` : ""}`
        : "/plan";
  await router.push(route);
}
const strategyScenarios = computed(() => {
  const effect = dashboard.data?.learning_effect;
  const mastery = Number(effect?.mastery_average ?? 0);
  const accuracy = Number(dashboard.data?.correct_rate ?? 0);
  const gap = Math.max(0, 100 - mastery);
  const evidence = Number(effect?.profile_evidence_count ?? 0);
  const definitions = [
    {
      key: "recovery" as const,
      label: "补弱优先",
      ratio: 0.62,
      icon: FlaskConical,
      summary: "把时间投向错题复测与低掌握知识点，适合近期波动较大时稳定基础。",
      reason: "低掌握度 + 已提交练习证据优先",
    },
    {
      key: "balanced" as const,
      label: "均衡推进",
      ratio: 0.48,
      icon: Gauge,
      summary: "讲解、练习和复习按比例推进，适合作为默认长期节奏。",
      reason: "掌握度、考试重要度与容量共同约束",
    },
    {
      key: "sprint" as const,
      label: "冲刺实战",
      ratio: 0.35,
      icon: Target,
      summary: "增加模拟卷与代码实操，适合临近目标日期、需要验证迁移能力时使用。",
      reason: "考试窗口 + 实战迁移能力优先",
    },
  ];
  return definitions.map((item) => {
    const weekly = Math.max(210, Math.round(Number(strategyDailyMinutes.value || 300) * 7));
    const capacity = Math.round(weekly * 0.85);
    const gain = Math.max(1, Math.min(12, Math.round((gap * (0.035 + item.ratio * 0.025)) + (accuracy < 60 ? 1.5 : 0) + (evidence > 6 ? 0.6 : 0))));
    const predicted = Math.min(99, Math.round(mastery + gain));
    const risk = item.key === "sprint" && mastery < 55 ? "基础风险偏高" : item.key === "recovery" && accuracy >= 75 ? "进度可能偏慢" : "风险可控";
    return { ...item, weekly, capacity, gain, predicted, risk };
  });
});
const activeStrategy = computed(() => strategyScenarios.value.find((item) => item.key === selectedStrategy.value) ?? strategyScenarios.value[0]);
const learningLoop = computed(() => {
  const bundle = latestBundle.value;
  const completedAgents = bundle?.pipeline.filter((item) => item.status === "completed").length ?? 0;
  const scheduled = bundle?.learning_path.filter((item) => item.task_id).length ?? 0;
  const completedResources = bundle?.resources.filter((item) => item.usage_status === "completed").length ?? 0;
  return [
    {
      key: "profile",
      label: "画像证据",
      detail: profileSummary.value.dimensions
        ? `${profileSummary.value.dimensions} 维 · ${profileSummary.value.evidence} 条证据`
        : "开始一次画像访谈",
      route: "/profile",
      icon: UserRoundSearch,
      state: profileSummary.value.dimensions ? "ready" : "pending",
    },
    {
      key: "diagnosis",
      label: "薄弱点诊断",
      detail: dashboard.data
        ? `${dashboard.data.advice.knowledge_point_name} · ${dashboard.data.advice.mastery_percent}%`
        : "等待学习数据",
      route: `/courses/${dashboard.data?.mastery[0]?.course_id ?? 1}/knowledge-graph`,
      icon: Gauge,
      state: dashboard.data?.advice.knowledge_point_id ? "ready" : "pending",
    },
    {
      key: "agents",
      label: "多 Agent 生成",
      detail: bundle ? `${completedAgents}/${bundle.pipeline.length} 个角色完成` : "生成六类学习资源",
      route: "/resource-studio",
      icon: BrainCircuit,
      state: bundle?.status === "completed" ? "ready" : bundle ? "active" : "pending",
    },
    {
      key: "verification",
      label: "独立安全审核",
      detail: bundle?.verification?.status
        ? `${bundle.verification.status === "passed" ? "已通过" : "需核对"} · ${bundle.verification.evidence_count ?? 0} 条依据`
        : "事实、来源与答案自洽",
      route: bundle?.id ? `/resource-studio?bundle=${bundle.id}` : "/resource-studio",
      icon: ShieldCheck,
      state: bundle?.verification?.status === "passed" ? "ready" : bundle ? "active" : "pending",
    },
    {
      key: "path",
      label: "学习路径",
      detail: scheduled ? `${scheduled} 项已进入计划` : bundle ? `${bundle.learning_path.length} 项等待安排` : "按掌握度动态排序",
      route: "/plan",
      icon: Workflow,
      state: scheduled ? "ready" : bundle ? "active" : "pending",
    },
    {
      key: "feedback",
      label: "效果回写",
      detail: completedResources ? `${completedResources} 项已形成学习证据` : "完成后更新掌握度",
      route: "/profile",
      icon: BadgeCheck,
      state: completedResources ? "ready" : bundle ? "active" : "pending",
    },
  ];
});

async function loadLearningLoop() {
  const [profileResult, bundleResult] = await Promise.allSettled([
    api.get<Array<{ evidence_count: number }>>("/profile/dimensions"),
    api.get<typeof latestBundle.value extends infer T ? T[] : never>("/resource-bundles"),
  ]);
  if (profileResult.status === "fulfilled") {
    profileSummary.value = {
      dimensions: profileResult.value.data.length,
      evidence: profileResult.value.data.reduce((total, item) => total + item.evidence_count, 0),
    };
  }
  if (bundleResult.status === "fulfilled") latestBundle.value = bundleResult.value.data[0] ?? null;
}

function suggestedDate(year: number, stage: "initial" | "interview") {
  if (stage === "interview") return `${year}-03-20`;
  const current = new Date(year - 1, 11, 1);
  const offset = (6 - current.getDay() + 7) % 7;
  const day = 1 + offset + 14;
  return `${year - 1}-12-${String(day).padStart(2, "0")}`;
}
function openExamSettings() {
  if (!dashboard.data) return;
  examYear.value = dashboard.data.exam_year;
  examStage.value = dashboard.data.exam_target.stage;
  examDate.value = dashboard.data.exam_target.date;
  examOpen.value = true;
}
function useSuggestedDate() {
  examDate.value = suggestedDate(examYear.value, examStage.value);
}
async function saveExamTarget() {
  await dashboard.updateExamTarget({ exam_year: examYear.value, stage: examStage.value, date: examDate.value });
  examOpen.value = false;
}
async function toggleFocus() {
  if (dashboard.data?.active_timer) await dashboard.stopTimer();
  else await dashboard.startTimer();
}
async function toggleTaskTimer(taskId: number) {
  if (dashboard.data?.active_timer?.task_id === taskId) await dashboard.stopTimer();
  else await dashboard.startTimer(taskId);
}
async function createAdviceTask() {
  if (!dashboard.data) return;
  creatingAdviceTask.value = true;
  try {
    const result = (await api.post("/ai/actions", {
      action: "create_task",
      payload: {
        title: dashboard.data.advice.task_title,
        estimated_minutes: dashboard.data.advice.estimated_minutes,
        knowledge_point_id: dashboard.data.advice.knowledge_point_id,
      },
    })).data;
    message.success(`补救任务已创建（#${result.task_id}）`);
    await dashboard.load();
  } finally {
    creatingAdviceTask.value = false;
  }
}
function openStrategyLab() {
  strategyDailyMinutes.value = dashboard.data?.daily_goal_minutes ?? 300;
  strategyPreview.value = null;
  strategyOpen.value = true;
}
async function previewStrategy() {
  strategyBusy.value = true;
  try {
    const response = await api.post<typeof strategyPreview.value>("/plans/generate", {
      available_minutes: Math.max(210, Math.round(strategyDailyMinutes.value * 7)),
      preview: true,
      strategy: selectedStrategy.value,
    });
    strategyPreview.value = response.data;
  } finally {
    strategyBusy.value = false;
  }
}
async function applyStrategy() {
  strategyBusy.value = true;
  try {
    const response = await api.post<{ created: number }>("/plans/generate", {
      available_minutes: Math.max(210, Math.round(strategyDailyMinutes.value * 7)),
      preview: false,
      strategy: selectedStrategy.value,
    });
    message.success(`${activeStrategy.value.label}已写入计划，新增 ${response.data.created} 项任务`);
    strategyOpen.value = false;
    await dashboard.load();
  } finally {
    strategyBusy.value = false;
  }
}
onMounted(() => {
  void Promise.all([dashboard.load(), loadLearningLoop()]);
  clock = window.setInterval(() => (now.value = Date.now()), 1000);
});
onBeforeUnmount(() => window.clearInterval(clock));
</script>

<template>
  <div class="dashboard page-stack" data-testid="page-dashboard">
    <a-skeleton
      v-if="dashboard.loading && !dashboard.data"
      active
      :paragraph="{ rows: 12 }"
    />
    <a-result
      v-else-if="dashboard.error && !dashboard.data"
      status="error"
      title="总览数据未能加载"
      :sub-title="`${dashboard.error.message} · 错误 ID ${dashboard.error.id}`"
    >
      <template #extra
        ><a-button type="primary" @click="dashboard.load"
          ><RefreshCw :size="15" />重试</a-button
        ><a-button href="#/diagnostics">系统诊断</a-button></template
      >
    </a-result>
    <template v-else-if="dashboard.data">
      <a-alert
        v-if="dashboard.error"
        type="error"
        show-icon
        closable
        :message="dashboard.error.message"
        :description="`错误 ID：${dashboard.error.id}`"
      />
      <section class="dashboard-lead">
        <div>
          <p class="eyebrow">
            {{
              new Date().toLocaleDateString("zh-CN", {
                month: "long",
                day: "numeric",
              })
            }}
            · {{ dashboard.data.exam_year }} 考研 · 距离{{ dashboard.data.exam_target.label }}
          </p>
          <div class="countdown">
            <strong>{{ countdown }}</strong
            ><span>天</span>
          </div>
          <p>
            目标：{{ dashboard.data.target_major }} ·
            {{ dashboard.data.target_school }}
          </p>
          <button class="countdown-setting" @click="openExamSettings">
            <CalendarClock :size="14" />{{ dashboard.data.exam_target.date }}
          </button>
          <a-button class="dashboard-primary-action" type="primary" size="large" :loading="dashboard.timerBusy" @click="continueToday">
            <Play :size="16" />{{ primaryActionLabel }}
          </a-button>
        </div>
        <div class="lead-summary">
          <span>今日投入</span
          ><strong>{{ todayDuration }}</strong>
          <div class="summary-bar">
            <i :style="{ width: `${studyPercent}%` }" />
          </div>
          <small v-if="dashboard.data.active_timer">{{ dashboard.data.active_timer.task_title }} · {{ activeClock }}</small>
          <small v-else>今日目标 {{ dashboard.data.daily_goal_minutes / 60 }} 小时 · 仅统计实际计时</small>
          <a-button size="small" :loading="dashboard.timerBusy" @click="toggleFocus">
            <Square v-if="dashboard.data.active_timer" :size="13" />
            <Play v-else :size="13" />
            {{ dashboard.data.active_timer ? "结束计时" : "开始计时" }}
          </a-button>
        </div>
        <div class="lead-summary">
          <span>全部计划完成率</span
          ><strong>{{ dashboard.data.completion_rate }}%</strong>
          <div class="summary-bar green">
            <i :style="{ width: `${dashboard.data.completion_rate}%` }" />
          </div>
          <small>由完整计划任务实时计算</small>
        </div>
        <div class="lead-summary">
          <span>累计练习正确率</span>
          <strong>{{ dashboard.data.correct_rate }}%</strong>
          <div class="summary-bar amber"><i :style="{ width: `${dashboard.data.correct_rate}%` }" /></div>
          <small>{{ dashboard.data.correct_rate ? "基于已提交练习与模拟考试" : "完成一次练习后生成真实指标" }}</small>
        </div>
      </section>

      <section class="effect-strip" aria-label="学习成效证据">
        <header><div><span>最近 7 天</span><strong>学习成效回写</strong></div><div class="effect-strip-actions"><a-button size="small" @click="openStrategyLab"><FlaskConical :size="13" />策略沙盘</a-button><RouterLink to="/profile">查看画像证据 <ArrowRight :size="13" /></RouterLink></div></header>
        <div class="effect-metrics">
          <article><Clock3 :size="15" /><strong>{{ dashboard.data.learning_effect.study_minutes_7d }}<small>分钟</small></strong><span>真实学习投入</span></article>
          <article><Target :size="15" /><strong>{{ dashboard.data.learning_effect.practice_attempts_7d }}<small>题</small></strong><span>已提交练习</span></article>
          <article><Gauge :size="15" /><strong>{{ dashboard.data.learning_effect.mastery_average }}<small>%</small></strong><span>平均掌握度</span></article>
          <article><BadgeCheck :size="15" /><strong>{{ dashboard.data.learning_effect.profile_evidence_count }}<small>条</small></strong><span>画像证据</span></article>
        </div>
      </section>

      <section class="learning-loop" aria-label="个性化学习闭环">
        <header>
          <div>
            <span>证据驱动的学习资源生产线</span>
            <h2>一次学习，推动下一轮内容更适合你</h2>
          </div>
          <RouterLink to="/agent-trace">查看完整执行轨迹 <ArrowRight :size="14" /></RouterLink>
        </header>
        <div class="learning-loop-track">
          <RouterLink
            v-for="(step, index) in learningLoop"
            :key="step.key"
            :to="step.route"
            :class="['learning-loop-step', step.state]"
          >
            <span class="loop-index">{{ String(index + 1).padStart(2, "0") }}</span>
            <span class="loop-icon"><component :is="step.icon" :size="16" /></span>
            <span class="loop-copy"><strong>{{ step.label }}</strong><small>{{ step.detail }}</small></span>
            <ArrowRight v-if="index < learningLoop.length - 1" class="loop-arrow" :size="14" />
          </RouterLink>
        </div>
        <footer>
          <span><i class="ready" /> 已形成证据</span>
          <span><i class="active" /> 正在完善</span>
          <span><i /> 下一步</span>
          <p>模型负责理解与生成，掌握度和计划写入由确定性规则控制。</p>
        </footer>
      </section>

      <section class="dashboard-grid">
        <div class="work-panel task-panel">
          <header>
            <div>
              <h2>今日任务</h2>
              <span
                >{{ dashboard.doneCount }}/{{
                  dashboard.data.tasks.length
                }}
                已完成</span
              >
            </div>
            <RouterLink to="/plan"
              >查看计划 <ArrowRight :size="14"
            /></RouterLink>
          </header>
          <a-empty
            v-if="!dashboard.data.tasks.length"
            description="今天还没有任务"
            ><a-button type="primary" href="#/plan"
              >创建今日任务</a-button
            ></a-empty
          >
          <div v-else class="task-list">
            <article
              v-for="task in dashboard.data.tasks"
              :key="task.id"
              :class="['task-row', task.status]"
            >
              <button
                class="task-check"
                :aria-label="`完成${task.title}`"
                :disabled="
                  task.status === 'done' || dashboard.completing === task.id
                "
                @click="dashboard.completeTask(task.id)"
              >
                <Check :size="14" />
              </button>
              <div>
                <strong>{{ task.title }}</strong>
                <p>
                  {{ task.course }} · <Clock3 :size="13" />
                  预计 {{ task.estimated_minutes }} 分钟<span v-if="task.actual_minutes"> · 实际 {{ task.actual_minutes }} 分钟</span> ·
                  {{ task.priority >= 0.8 ? "高" : "中" }}优先级 ·
                  <span :class="{ 'task-overdue': taskScheduleLabel(task) === '已逾期' }">{{ taskScheduleLabel(task) }}</span>
                </p>
              </div>
              <button
                v-if="task.status !== 'done'"
                type="button"
                class="task-start"
                :title="dashboard.data.active_timer?.task_id === task.id ? '结束计时' : '开始计时'"
                :aria-label="dashboard.data.active_timer?.task_id === task.id ? `结束“${task.title}”计时` : `开始“${task.title}”计时`"
                :disabled="dashboard.timerBusy || !!dashboard.data.active_timer && dashboard.data.active_timer.task_id !== task.id"
                @click="toggleTaskTimer(task.id)"
              >
                <Square v-if="dashboard.data.active_timer?.task_id === task.id" :size="15" />
                <Play v-else :size="15" />
              </button>
            </article>
          </div>
        </div>

        <div class="work-panel mastery-panel">
          <header>
            <div>
              <h2>学科掌握</h2>
              <span>来自数据库中的知识点状态</span>
            </div>
            <RouterLink to="/profile">证据</RouterLink>
          </header>
          <div class="mastery-list">
            <div v-for="item in dashboard.data.mastery" :key="item.course_id">
              <span>{{ item.course }}</span>
              <div><i :style="{ width: `${item.mastery}%` }" /></div>
              <strong>{{ item.mastery }}</strong>
            </div>
          </div>
        </div>

        <div class="work-panel risk-panel">
          <header>
            <div>
              <h2>风险提醒</h2>
              <span>{{ dashboard.data.risks.length ? `${dashboard.data.risks.length} 项需要处理` : "当前状态稳定" }}</span>
            </div>
            <ShieldAlert :size="18" />
          </header>
          <a-empty v-if="!dashboard.data.risks.length" :image-style="{ height: '42px' }" description="当前没有高优先级风险" />
          <article v-for="(risk, index) in dashboard.data.risks" :key="risk">
            <span :class="['risk-level', index ? 'mid' : 'high']">{{
              index ? "中" : "高"
            }}</span>
            <div>
              <strong>{{ risk }}</strong>
              <p>{{ riskGuidance(risk) }}</p>
            </div>
          </article>
        </div>

        <div class="work-panel ai-advice">
          <header>
            <div>
              <h2>今日建议</h2>
              <span>本地学习评估 · 依据可追溯</span>
            </div>
            <Sparkles :size="18" />
          </header>
          <strong class="advice-title">{{ dashboard.data.advice.title }}</strong>
          <p>{{ dashboard.data.advice.summary }}</p>
          <div>
            <a-button type="primary" :loading="creatingAdviceTask" @click="createAdviceTask">创建补救任务</a-button
            ><a-button @click="adviceOpen = true">查看依据</a-button>
          </div>
        </div>
      </section>

      <a-modal
        v-model:open="examOpen"
        title="考试目标"
        ok-text="保存"
        @ok="saveExamTarget"
      >
        <a-form layout="vertical">
          <a-form-item label="考研年份">
            <a-input-number v-model:value="examYear" :min="2024" :max="2035" style="width: 100%" @change="useSuggestedDate" />
          </a-form-item>
          <a-form-item label="当前目标">
            <a-segmented
              v-model:value="examStage"
              block
              :options="[{ label: '初试', value: 'initial' }, { label: '复试', value: 'interview' }]"
              @change="useSuggestedDate"
            />
          </a-form-item>
          <a-form-item label="目标日期">
            <input v-model="examDate" class="native-date-input" type="date" />
          </a-form-item>
        </a-form>
      </a-modal>
      <a-drawer v-model:open="adviceOpen" title="今日建议依据" :width="390">
        <div class="advice-evidence">
          <span>建议对象</span>
          <h3>{{ dashboard.data.advice.knowledge_point_name }}</h3>
          <div><strong>{{ dashboard.data.advice.mastery_percent }}%</strong><small>当前掌握度</small></div>
          <ul><li v-for="item in dashboard.data.advice.evidence" :key="item">{{ item }}</li></ul>
          <p>建议由本地掌握度、错题记录、练习时间和知识点重要度确定性生成，大模型不能直接改写掌握度。</p>
          <a-button type="primary" block :loading="creatingAdviceTask" @click="createAdviceTask">创建 {{ dashboard.data.advice.estimated_minutes }} 分钟补救任务</a-button>
        </div>
      </a-drawer>
      <a-drawer v-model:open="strategyOpen" title="学习策略沙盘" :width="720">
        <div class="strategy-lab">
          <header class="strategy-lab-intro">
            <div><span class="eyebrow">可解释干预实验</span><h2>先比较，再把策略写入计划</h2><p>沙盘只读取本地掌握度、练习正确率、画像证据和每日目标，不让模型直接改写学习结果。</p></div>
            <FlaskConical :size="28" />
          </header>
          <div class="strategy-controls">
            <label><span>每日可投入（分钟）</span><a-input-number v-model:value="strategyDailyMinutes" :min="30" :max="960" /></label>
            <label><span>选择干预策略</span><a-segmented v-model:value="selectedStrategy" block :options="strategyScenarios.map((item) => ({ label: item.label, value: item.key }))" /></label>
          </div>
          <section class="strategy-cards">
            <button v-for="item in strategyScenarios" :key="item.key" :class="['strategy-card', { active: selectedStrategy === item.key }]" @click="selectedStrategy = item.key">
              <component :is="item.icon" :size="18" /><strong>{{ item.label }}</strong><span>{{ item.summary }}</span><small>{{ item.reason }}</small>
              <footer><b>{{ item.predicted }}%</b><span>预计掌握度</span><i>{{ item.gain >= 0 ? '+' : '' }}{{ item.gain }}%</i><span>预计提升</span></footer>
            </button>
          </section>
          <a-alert type="info" show-icon :message="`${activeStrategy.label} · ${activeStrategy.risk}`" :description="`按每日 ${strategyDailyMinutes} 分钟计算，周容量 ${activeStrategy.capacity} 分钟（已保留 15% 缓冲），预计练习占比 ${Math.round(activeStrategy.ratio * 100)}%。`" />
          <section class="strategy-evidence"><header><strong>决策依据</strong><span>本地确定性规则</span></header><div><span>当前平均掌握度</span><b>{{ dashboard.data.learning_effect.mastery_average }}%</b></div><div><span>已提交练习正确率</span><b>{{ dashboard.data.correct_rate }}%</b></div><div><span>画像证据</span><b>{{ dashboard.data.learning_effect.profile_evidence_count }} 条</b></div></section>
          <section v-if="strategyPreview" class="strategy-preview"><header><strong>计划预览</strong><span>{{ strategyPreview.planned_minutes }} 分钟 · 缓冲 {{ strategyPreview.buffer_minutes }} 分钟</span></header><article v-for="item in strategyPreview.diff" :key="item.title"><span>新增</span><div><strong>{{ item.title }}</strong><small>{{ item.estimated_minutes }} 分钟 · {{ item.reason }}</small></div></article></section>
          <footer class="strategy-actions"><a-button :loading="strategyBusy" @click="previewStrategy"><RefreshCw :size="14" />生成可审阅预览</a-button><a-button type="primary" :disabled="!strategyPreview" :loading="strategyBusy" @click="applyStrategy"><Check :size="14" />确认写入计划</a-button></footer>
        </div>
      </a-drawer>
    </template>
  </div>
</template>
