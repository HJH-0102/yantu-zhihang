<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import {
  Building2,
  CalendarDays,
  CheckCircle2,
  Clock3,
  Code2,
  GripVertical,
  ListChecks,
  Lock,
  Play,
  Plus,
  Sparkles,
  Square,
  Unlock,
} from "lucide-vue-next";
import {
  createPlanTask,
  generatePlan,
  loadDashboardData,
  loadPlanTargetImpact,
  loadPlans,
  startTaskTimer,
  stopTaskTimer,
  updatePlanTask,
} from "@/services/domains/learningService";

interface Task {
  id: number;
  plan_id: number;
  title: string;
  task_type: string;
  course: string | null;
  course_id: number | null;
  estimated_minutes: number;
  actual_minutes: number;
  due_at: string | null;
  priority: number;
  status: string;
  order_index: number;
  locked_from_ai: boolean;
  completion_criteria: string;
  notes: string;
}
interface Plan {
  id: number;
  title: string;
  start_date: string;
  end_date: string;
  status: string;
  source_type: string;
  tasks: Task[];
}
interface TargetImpact {
  label: string;
  subjects: string[];
  courses: string[];
  machine_test: boolean;
  covered_courses: string[];
  uncovered_courses: string[];
  relevant_task_count: number;
  total_task_count: number;
}
const plan = ref<Plan | null>(null);
const loading = ref(true);
const error = ref("");
const view = ref(localStorage.getItem("yantu.plan.view") || "看板");
const createOpen = ref(false);
const previewOpen = ref(false);
const preview = ref<{
  diff: Array<{
    id: string;
    title: string;
    estimated_minutes: number;
    reason: string;
  }>;
  planned_minutes: number;
  capacity_minutes: number;
  buffer_minutes: number;
} | null>(null);
const timerTask = ref<number | null>(null);
const weeklyCapacity = ref(2100);
const targetImpact = ref<TargetImpact | null>(null);
const draft = reactive({
  title: "",
  estimated_minutes: 30,
  priority: 0.6,
  task_type: "study",
});
const columns = [
  { key: "todo", label: "待开始" },
  { key: "doing", label: "进行中" },
  { key: "done", label: "已完成" },
];
const grouped = computed(() =>
  Object.fromEntries(
    columns.map((c) => [
      c.key,
      plan.value?.tasks
        .filter((t) => t.status === c.key)
        .sort((a, b) => a.order_index - b.order_index) || [],
    ]),
  ),
);
async function load() {
  loading.value = true;
  error.value = "";
  try {
    const [plans, dashboard, impact] = await Promise.all([
      loadPlans<Plan>(),
      loadDashboardData<{ daily_goal_minutes?: number }>(),
      loadPlanTargetImpact<TargetImpact>(),
    ]);
    plan.value = plans[0] || null;
    targetImpact.value = impact;
    const daily = Math.max(30, Number(dashboard.daily_goal_minutes || 300));
    weeklyCapacity.value = Math.min(10080, Math.max(30, Math.round(daily * 7)));
  } catch (e) {
    error.value = e instanceof Error ? e.message : "计划加载失败";
  } finally {
    loading.value = false;
  }
}
async function createTask() {
  if (!plan.value || !draft.title) return;
  await createPlanTask({ ...draft, plan_id: plan.value.id });
  createOpen.value = false;
  draft.title = "";
  await load();
}
async function move(task: Task, status: string) {
  await updatePlanTask(task.id, {
    status,
    order_index: grouped.value[status]?.length || 0,
  });
  await load();
}
function dragStart(event: DragEvent, task: Task) {
  event.dataTransfer?.setData("text/task-id", String(task.id));
}
async function drop(event: DragEvent, status: string) {
  const id = Number(event.dataTransfer?.getData("text/task-id"));
  const task = plan.value?.tasks.find((t) => t.id === id);
  if (task) await move(task, status);
}
async function toggleLock(task: Task) {
  await updatePlanTask(task.id, { locked_from_ai: !task.locked_from_ai });
  await load();
}
async function generatePreview() {
  preview.value = await generatePlan(weeklyCapacity.value, true);
  previewOpen.value = true;
}
async function applyGenerate() {
  await generatePlan(weeklyCapacity.value, false);
  previewOpen.value = false;
  await load();
}
async function toggleTimer(task: Task) {
  if (timerTask.value === task.id) {
    await stopTaskTimer(task.id);
    timerTask.value = null;
  } else {
    await startTaskTimer(task.id);
    timerTask.value = task.id;
  }
  await load();
}
watch(view, (value) => localStorage.setItem("yantu.plan.view", value));
onMounted(() => void load());
</script>
<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <p class="eyebrow">动态计划 · 15% 缓冲</p>
        <h1>{{ plan?.title || "备考计划" }}</h1>
        <p>AI 调整先预览差异，锁定任务不会被移动。</p>
      </div>
      <div class="heading-actions">
        <a-button @click="createOpen = true"
          ><Plus :size="15" />新建任务</a-button
        ><a-button type="primary" @click="generatePreview"
          ><Sparkles :size="15" />AI 生成计划</a-button
        >
      </div>
    </header>
    <a-alert v-if="error" type="error" :message="error" show-icon />
    <div class="plan-toolbar">
      <a-segmented
        v-model:value="view"
        :options="[
          { label: '周看板', value: '看板', icon: CalendarDays },
          { label: '今日清单', value: '清单', icon: ListChecks },
          { label: '时间线', value: '时间线', icon: Clock3 },
        ]"
      /><span>自动保存已开启</span>
    </div>
    <section v-if="targetImpact" class="plan-target-context">
      <div>
        <Building2 :size="17" />
        <span><strong>{{ targetImpact.label }}</strong><small>{{ targetImpact.subjects.length ? targetImpact.subjects.join(" · ") : "按当前专业课程范围生成计划" }}</small></span>
      </div>
      <div>
        <CheckCircle2 :size="16" />
        <span><strong>{{ targetImpact.relevant_task_count }} / {{ targetImpact.total_task_count }}</strong><small>目标相关任务</small></span>
      </div>
      <div>
        <Code2 :size="16" />
        <span><strong>{{ targetImpact.machine_test ? "需要机试" : "未要求机试" }}</strong><small>{{ targetImpact.courses.length ? `覆盖 ${targetImpact.covered_courses.length}/${targetImpact.courses.length} 门目标课程` : "按当前课程学习" }}</small></span>
      </div>
    </section>
    <a-skeleton v-if="loading" active /><a-empty
      v-else-if="!plan"
      description="尚未创建计划"
    />
    <section v-else-if="view === '看板'" class="kanban">
      <div
        v-for="column in columns"
        :key="column.key"
        class="kanban-column"
        @dragover.prevent
        @drop="drop($event, column.key)"
      >
        <header>
          <strong>{{ column.label }}</strong
          ><span>{{ grouped[column.key].length }}</span>
        </header>
        <article
          v-for="task in grouped[column.key]"
          :key="task.id"
          draggable="true"
          @dragstart="dragStart($event, task)"
        >
          <GripVertical :size="15" />
          <div>
            <strong>{{ task.title }}</strong>
            <p>{{ task.course }} · {{ task.estimated_minutes }} 分钟</p>
            <div class="task-progress">
              <i
                :style="{
                  width: `${Math.min(100, (task.actual_minutes / task.estimated_minutes) * 100)}%`,
                }"
              />
            </div>
          </div>
          <button
            type="button"
            :title="task.locked_from_ai ? '解除锁定' : '锁定 AI 调整'"
            :aria-label="task.locked_from_ai ? '解除锁定' : '锁定 AI 调整'"
            @click="toggleLock(task)"
          >
            <Lock v-if="task.locked_from_ai" :size="14" /><Unlock
              v-else
              :size="14"
            /></button
          ><button
            type="button"
            :title="timerTask === task.id ? '结束计时' : '开始计时'"
            :aria-label="timerTask === task.id ? '结束计时' : '开始计时'"
            @click="toggleTimer(task)"
          >
            <Square v-if="timerTask === task.id" :size="14" /><Play
              v-else
              :size="14"
            />
          </button>
        </article>
        <button class="add-column-task" @click="createOpen = true">
          <Plus :size="14" />添加任务
        </button>
      </div>
    </section>
    <section v-else class="plan-list">
      <article v-for="task in plan.tasks" :key="task.id">
        <span :class="['task-status', task.status]" />
        <div>
          <strong>{{ task.title }}</strong>
          <p>{{ task.course }} · {{ task.completion_criteria }}</p>
        </div>
        <span>{{ task.estimated_minutes }} 分钟</span
        ><span>{{
          task.due_at
            ? new Date(task.due_at).toLocaleDateString()
            : "无截止时间"
        }}</span>
      </article>
    </section>
    <a-modal
      v-model:open="createOpen"
      title="新建计划任务"
      ok-text="保存任务"
      @ok="createTask"
      ><a-form layout="vertical"
        ><a-form-item label="标题" required
          ><a-input v-model:value="draft.title" /></a-form-item
        ><a-form-item label="预计时长"
          ><a-input-number
            v-model:value="draft.estimated_minutes"
            :min="5"
            :max="600"
          />
          分钟</a-form-item
        ><a-form-item label="优先级"
          ><a-slider
            v-model:value="draft.priority"
            :min="0"
            :max="1"
            :step="0.1" /></a-form-item></a-form></a-modal
    ><a-modal
      v-model:open="previewOpen"
      title="计划生成差异预览"
      width="680px"
      ok-text="应用所选任务"
      cancel-text="取消"
      @ok="applyGenerate"
      ><a-alert
        v-if="preview"
        type="info"
        show-icon
        :message="`计划 ${preview.planned_minutes} 分钟 / 容量 ${preview.capacity_minutes} 分钟`"
        :description="`保留缓冲 ${preview.buffer_minutes} 分钟，未超过可用时间的 85%。`" />
      <div class="diff-list">
        <article v-for="item in preview?.diff" :key="item.id">
          <span>新增</span>
          <div>
            <strong>{{ item.title }}</strong>
            <p>{{ item.estimated_minutes }} 分钟 · {{ item.reason }}</p>
          </div>
          <a-checkbox :checked="true" />
        </article></div
    ></a-modal>
  </div>
</template>
