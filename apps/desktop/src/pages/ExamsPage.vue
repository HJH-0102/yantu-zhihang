<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Clock3, FileCheck2, Play, Save, ShieldCheck, Sparkles, X } from "lucide-vue-next";
import { api } from "@/services/api";

interface Exam {
  id: number;
  title: string;
  duration_minutes: number;
  total_score: number;
  status: string;
  question_count: number;
}

interface ExamQuestion { id: number; stem: string; options: string[] }
interface ActiveExam extends Exam { questions: ExamQuestion[] }

const exams = ref<Exam[]>([]);
const loading = ref(true);
const generating = ref(false);
const startingId = ref<number | null>(null);
const error = ref("");
const active = ref<ActiveExam | null>(null);
const attemptId = ref<number | null>(null);
const answers = ref<Record<string, string>>({});
const report = ref<any>(null);
let autosaveTimer: number | undefined;

const totalQuestions = computed(() => exams.value.reduce((sum, item) => sum + item.question_count, 0));
const averageDuration = computed(() => exams.value.length
  ? Math.round(exams.value.reduce((sum, item) => sum + item.duration_minutes, 0) / exams.value.length)
  : 0);

function stopAutosave() {
  if (autosaveTimer !== undefined) window.clearInterval(autosaveTimer);
  autosaveTimer = undefined;
}

async function load() {
  loading.value = true;
  error.value = "";
  try {
    exams.value = (await api.get<Exam[]>("/exams")).data;
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "模拟卷加载失败";
  } finally {
    loading.value = false;
  }
}

async function start(exam: Exam) {
  stopAutosave();
  startingId.value = exam.id;
  error.value = "";
  report.value = null;
  answers.value = {};
  try {
    active.value = (await api.get<ActiveExam>(`/exams/${exam.id}`)).data;
    attemptId.value = (await api.post(`/exams/${exam.id}/start`)).data.attempt_id;
    autosaveTimer = window.setInterval(() => void autosave(), 10_000);
  } catch (caught) {
    active.value = null;
    attemptId.value = null;
    error.value = caught instanceof Error ? caught.message : "试卷暂时无法开始";
  } finally {
    startingId.value = null;
  }
}

async function autosave() {
  if (active.value && attemptId.value) {
    await api.post(`/exams/${active.value.id}/autosave`, { attempt_id: attemptId.value, answers: answers.value });
  }
}

async function submit() {
  if (!active.value || !attemptId.value) return;
  report.value = (await api.post(`/exams/${active.value.id}/submit`, {
    attempt_id: attemptId.value,
    answers: answers.value,
  })).data;
  stopAutosave();
}

async function generate() {
  generating.value = true;
  error.value = "";
  try {
    await api.post("/exams/generate", { course_ids: [1, 2, 3, 4], question_count: 20, duration_minutes: 180 });
    await load();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "AI 组卷失败，请稍后重试";
  } finally {
    generating.value = false;
  }
}

function closeExam() {
  stopAutosave();
  active.value = null;
  attemptId.value = null;
  report.value = null;
  answers.value = {};
}

onMounted(() => void load());
onBeforeUnmount(stopAutosave);
</script>

<template>
  <div class="page-stack exams-page">
    <header class="page-heading">
      <div><p class="eyebrow">自动保存与断点记录</p><h1>模拟考试</h1><p>预置 408 模拟卷支持客观题自动评分、报告和补救计划。</p></div>
      <a-button type="primary" :loading="generating" @click="generate"><Sparkles :size="15" />AI 组卷</a-button>
    </header>

    <a-alert v-if="error" type="error" show-icon :message="error"><template #action><a-button size="small" @click="load">重试</a-button></template></a-alert>
    <a-skeleton v-if="loading" active :paragraph="{ rows: 8 }" />
    <div v-else class="exam-workspace">
      <section class="exam-grid" aria-label="可用模拟卷">
        <a-empty v-if="!exams.length" description="暂时没有可用模拟卷" />
        <article v-for="exam in exams" :key="exam.id">
          <FileCheck2 :size="24" />
          <div><span>408 模拟卷</span><h2>{{ exam.title }}</h2><p><Clock3 :size="14" />{{ exam.duration_minutes }} 分钟 · {{ exam.total_score }} 分 · {{ exam.question_count }} 题</p></div>
          <a-button type="primary" :loading="startingId === exam.id" @click="start(exam)"><Play :size="14" />开始考试</a-button>
        </article>
      </section>

      <aside class="exam-readiness">
        <header><ShieldCheck :size="19" /><div><strong>考试环境已就绪</strong><span>答题进度保存在本机</span></div></header>
        <dl>
          <div><dt>可用试卷</dt><dd>{{ exams.length }} 套</dd></div>
          <div><dt>覆盖题目</dt><dd>{{ totalQuestions }} 题</dd></div>
          <div><dt>平均用时</dt><dd>{{ averageDuration }} 分钟</dd></div>
        </dl>
        <ul>
          <li><Save :size="14" />答题过程每 10 秒自动保存</li>
          <li><FileCheck2 :size="14" />交卷后生成评分与错题补救建议</li>
        </ul>
      </aside>
    </div>

    <div v-if="active" class="exam-fullscreen" role="dialog" aria-modal="true" aria-label="模拟考试">
      <header class="exam-fullscreen-header">
        <div class="exam-fullscreen-title">
          <FileCheck2 :size="20" />
          <div><strong>模拟考试</strong><span>{{ active.title }}</span></div>
        </div>
        <div class="exam-fullscreen-progress">
          <span>已答 {{ Object.keys(answers).length }}/{{ active.questions.length }}</span>
          <span>每 10 秒自动保存</span>
        </div>
        <button class="exam-fullscreen-close" type="button" title="退出考试" aria-label="退出考试" @click="closeExam">
          <X :size="19" />
          <span>退出</span>
        </button>
      </header>
      <main class="exam-fullscreen-main">
        <section v-if="!report" class="exam-paper">
          <div class="exam-paper-head"><h2>{{ active.title }}</h2><span>共 {{ active.questions.length }} 题 · {{ active.duration_minutes }} 分钟 · {{ active.total_score }} 分</span></div>
          <article v-for="(question, questionIndex) in active.questions" :key="question.id" class="exam-question">
            <h3>{{ questionIndex + 1 }}. {{ question.stem }}</h3>
            <a-radio-group v-model:value="answers[String(question.id)]"><a-radio v-for="(option, optionIndex) in question.options" :key="option" :value="String.fromCharCode(65 + optionIndex)">{{ String.fromCharCode(65 + optionIndex) }}. {{ option }}</a-radio></a-radio-group>
          </article>
          <footer class="exam-submit-bar"><span>提交后将生成评分与错题补救建议</span><a-button type="primary" size="large" @click="submit">提交试卷</a-button></footer>
        </section>
        <section v-else class="exam-result-panel">
          <a-result status="success" :title="`得分 ${report.score}`" :sub-title="`正确 ${report.report.correct}/${report.report.total}，正确率 ${Math.round(report.report.accuracy * 100)}%`">
            <template #extra><a-button type="primary" href="#/wrong-book">查看错题与补救建议</a-button></template>
          </a-result>
        </section>
      </main>
    </div>
  </div>
</template>
