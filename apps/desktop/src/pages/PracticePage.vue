<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { useRoute, useRouter } from "vue-router";
import { Bookmark, ChevronRight, Lightbulb, Timer } from "lucide-vue-next";
import { message } from "ant-design-vue";
import { api } from "@/services/api";

interface Question { id: number; type: string; stem: string; options: string[]; difficulty: number; source_type: string; source_year: number | null }
interface Grading { score: number; verdict: string; matched_points: string[]; missing_points: string[]; feedback: string; agent_run_id: number }
const route = useRoute();
const router = useRouter();
const questions = ref<Question[]>([]);
const index = ref(0);
const answer = ref("");
const hintLevel = ref(0);
const result = ref<{ correct: boolean; score: number; answer: string; explanation: string; mastery_before: number; mastery_after: number; grading: Grading | null } | null>(null);
const loading = ref(true);
const loadError = ref("");
const submitting = ref(false);
const started = Date.now();
const bookmarked = ref<number[]>(JSON.parse(localStorage.getItem("yantu.bookmarked-question-ids") || "[]"));
const current = computed(() => questions.value[index.value]);
const progress = computed(() => questions.value.length ? Math.round(100 * (index.value + (result.value ? 1 : 0)) / questions.value.length) : 0);
const isBookmarked = computed(() => !!current.value && bookmarked.value.includes(current.value.id));
const typeLabel = (value: string) => ({ single_choice: "单选题", short_answer: "简答题" }[value] || value);
const sourceLabel = (value: string) => ({
  question_bank_markdown: "本地资料题库",
  subject_question_bank_markdown: "408 学科题库",
  official_web: "公开来源题库",
  academic_web: "高校教学题库",
}[value] || "本地题库");

async function load() {
  loading.value = true;
  loadError.value = "";
  try {
    const response = (await api.get(`/practice-sessions/${route.params.sessionId}`)).data;
    questions.value = Array.isArray(response.questions) ? response.questions : [];
    if (!questions.value.length) loadError.value = "当前练习没有可用题目";
  } catch (error) {
    const detail = (error as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    loadError.value = detail || "练习会话已失效或暂时无法加载";
  } finally {
    loading.value = false;
  }
}
async function submit() {
  if (!current.value || !answer.value) return;
  submitting.value = true;
  try {
    result.value = (await api.post(`/practice-sessions/${route.params.sessionId}/answer`, {
      question_id: current.value.id,
      answer: answer.value,
      duration_seconds: Math.round((Date.now() - started) / 1000),
      hint_level: hintLevel.value,
    })).data;
  } catch (error) {
    const detail = (error as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    message.error(detail || "提交失败，请稍后重试");
  } finally {
    submitting.value = false;
  }
}
async function next() {
  if (index.value < questions.value.length - 1) {
    index.value += 1; answer.value = ""; hintLevel.value = 0; result.value = null;
  } else {
    await api.post(`/practice-sessions/${route.params.sessionId}/finish`);
    await router.push("/wrong-book");
  }
}
function toggleBookmark() {
  if (!current.value) return;
  const wasBookmarked = isBookmarked.value;
  bookmarked.value = wasBookmarked
    ? bookmarked.value.filter((id) => id !== current.value?.id)
    : [...bookmarked.value, current.value.id];
  localStorage.setItem("yantu.bookmarked-question-ids", JSON.stringify(bookmarked.value));
  message.success(wasBookmarked ? "已取消收藏" : "题目已收藏");
}
onMounted(() => void load());
</script>

<template>
  <div class="practice-page">
    <header><div><strong>专项练习</strong><span>{{ index + 1 }}/{{ questions.length }}</span></div><a-progress :percent="progress" :show-info="false" /><div><Timer :size="15" />自动保存</div></header>
    <a-skeleton v-if="loading" active />
    <a-result v-else-if="loadError" status="warning" title="无法继续本次练习" :sub-title="loadError">
      <template #extra><a-button type="primary" href="#/questions">返回题库重新选择</a-button></template>
    </a-result>
    <main v-else-if="current">
      <div class="practice-meta"><span>{{ typeLabel(current.type) }}</span><span>难度 {{ current.difficulty }}</span><span>{{ current.source_year ? `${current.source_year} · ` : "" }}{{ sourceLabel(current.source_type) }}</span></div>
      <h1>{{ current.stem }}</h1>
      <div v-if="current.options.length" class="practice-options"><button v-for="(option, optionIndex) in current.options" :key="option" :class="{ selected: answer === String.fromCharCode(65 + optionIndex) }" :disabled="!!result" @click="answer = String.fromCharCode(65 + optionIndex)"><span>{{ String.fromCharCode(65 + optionIndex) }}</span>{{ option }}</button></div>
      <a-textarea v-else v-model:value="answer" class="short-answer-input" :disabled="!!result" :rows="8" placeholder="在此填写解题思路、关键步骤和结论" />
      <div class="hint-bar"><button :disabled="hintLevel >= 4 || !!result" @click="hintLevel++"><Lightbulb :size="15" />使用提示（{{ hintLevel }}/4）</button><button :class="{ active: isBookmarked }" @click="toggleBookmark"><Bookmark :size="15" :fill="isBookmarked ? 'currentColor' : 'none'" />{{ isBookmarked ? "已收藏" : "收藏" }}</button></div>
      <section v-if="result" :class="['answer-result', result.correct ? 'correct' : 'wrong']">
        <h2>{{ result.grading ? `Agent 评分 ${Math.round(result.grading.score * 100)} 分` : result.correct ? "回答正确" : "回答错误" }}</h2>
        <template v-if="result.grading">
          <p>{{ result.grading.feedback }}</p>
          <p v-if="result.grading.matched_points.length"><strong>已覆盖：</strong>{{ result.grading.matched_points.join("；") }}</p>
          <p v-if="result.grading.missing_points.length"><strong>待补充：</strong>{{ result.grading.missing_points.join("；") }}</p>
          <a :href="`#/agent-trace?run=${result.grading.agent_run_id}`">查看评分轨迹</a>
        </template>
        <p><strong>参考答案：</strong>{{ result.answer }}</p><p>{{ result.explanation }}</p>
        <div>掌握度 {{ Math.round(result.mastery_before * 100) }}% → {{ Math.round(result.mastery_after * 100) }}%</div>
      </section>
      <footer><a-button v-if="!result" type="primary" size="large" :loading="submitting" :disabled="!answer.trim()" @click="submit">{{ current.options.length ? "提交答案" : "交由 Agent 评分" }}</a-button><a-button v-else type="primary" size="large" @click="next">{{ index === questions.length - 1 ? "完成练习" : "下一题" }}<ChevronRight :size="16" /></a-button></footer>
    </main>
  </div>
</template>
