<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import katex from "katex";
import "katex/dist/katex.min.css";
import { Plus, RotateCcw, Save } from "lucide-vue-next";
import { message } from "ant-design-vue";
import { api } from "@/services/api";

interface Card {
  id: number;
  course_id: number;
  chapter_id: number | null;
  knowledge_point_id: number | null;
  title: string;
  latex: string;
  explanation: string;
  conditions: string;
  common_mistakes: string;
  memory_state: string;
}
interface Course { id: number; name: string }

const cards = ref<Card[]>([]);
const courses = ref<Course[]>([]);
const selected = ref<Card | null>(null);
const latex = ref("");
const error = ref("");
const saving = ref(false);
const scheduling = ref(false);
const createOpen = ref(false);
const creating = ref(false);
const draft = ref({ course_id: 0, title: "", latex: "", explanation: "", conditions: "", common_mistakes: "" });
const rendered = computed(() => {
  try {
    error.value = "";
    return katex.renderToString(latex.value, { throwOnError: true, displayMode: true });
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "LaTeX 语法错误";
    return "";
  }
});
const memoryStateLabel = (state: string) => ({
  learning: "学习中",
  reviewing: "待复习",
  mastered: "已掌握",
} as Record<string, string>)[state] || "学习中";

async function load(selectId?: number) {
  [cards.value, courses.value] = await Promise.all([
    api.get<Card[]>("/formula-cards").then((response) => response.data),
    api.get<Course[]>("/courses").then((response) => response.data),
  ]);
  const savedId = Number(localStorage.getItem("yantu.formula-card.selected"));
  const card = cards.value.find((item) => item.id === selectId) || selected.value && cards.value.find((item) => item.id === selected.value?.id) || cards.value.find((item) => item.id === savedId) || cards.value[0];
  if (card) open(card);
}
function open(card: Card) {
  selected.value = card;
  latex.value = card.latex;
  localStorage.setItem("yantu.formula-card.selected", String(card.id));
}
function startCreate() {
  draft.value = { course_id: courses.value[0]?.id || 0, title: "", latex: "", explanation: "", conditions: "", common_mistakes: "" };
  createOpen.value = true;
}
async function createCard() {
  if (!draft.value.course_id || !draft.value.title.trim() || !draft.value.latex.trim()) return;
  creating.value = true;
  try {
    const result = (await api.post("/formula-cards", draft.value)).data;
    createOpen.value = false;
    await load(result.id);
    message.success("公式卡已创建");
  } finally {
    creating.value = false;
  }
}
async function saveCard() {
  if (!selected.value || error.value) return;
  saving.value = true;
  try {
    await api.put(`/formula-cards/${selected.value.id}`, {
      course_id: selected.value.course_id,
      chapter_id: selected.value.chapter_id,
      knowledge_point_id: selected.value.knowledge_point_id,
      title: selected.value.title,
      latex: latex.value,
      explanation: selected.value.explanation,
      conditions: selected.value.conditions,
      common_mistakes: selected.value.common_mistakes,
    });
    selected.value.latex = latex.value;
    message.success("公式卡已保存");
  } finally {
    saving.value = false;
  }
}
async function scheduleReview() {
  if (!selected.value) return;
  scheduling.value = true;
  try {
    const result = (await api.post(`/formula-cards/${selected.value.id}/schedule`)).data;
    selected.value.memory_state = "reviewing";
    message.success(result.status === "already_scheduled" ? "今日复习任务已存在" : "已加入今日复习");
  } finally {
    scheduling.value = false;
  }
}
onMounted(() => void load());
</script>

<template>
  <div class="page-stack">
    <header class="page-heading">
      <div><p class="eyebrow">KaTeX 即时渲染</p><h1>公式与知识卡片</h1><p>公式、适用条件与易错点保存在本地，并可直接进入今日复习。</p></div>
      <a-button type="primary" @click="startCreate"><Plus :size="15" />新建卡片</a-button>
    </header>
    <section class="formula-layout">
      <aside><button v-for="card in cards" :key="card.id" :class="{ active: selected?.id === card.id }" @click="open(card)"><span>{{ card.title }}</span><small>{{ memoryStateLabel(card.memory_state) }}</small></button></aside>
      <main v-if="selected">
        <input v-model="selected.title" class="formula-title" />
        <label>LaTeX</label><textarea v-model="latex" spellcheck="false" />
        <a-alert v-if="error" type="error" show-icon message="LaTeX 语法错误" :description="error" />
        <div v-else class="formula-preview" v-html="rendered" />
        <dl><div><dt>解释</dt><dd>{{ selected.explanation }}</dd></div><div><dt>适用条件</dt><dd>{{ selected.conditions }}</dd></div><div><dt>常见错误</dt><dd>{{ selected.common_mistakes }}</dd></div></dl>
        <footer><a-button :loading="scheduling" @click="scheduleReview"><RotateCcw :size="14" />加入今日复习</a-button><a-button type="primary" :loading="saving" :disabled="!!error" @click="saveCard"><Save :size="14" />保存卡片</a-button></footer>
      </main>
    </section>
    <a-modal v-model:open="createOpen" title="新建公式卡" ok-text="创建卡片" :confirm-loading="creating" @ok="createCard">
      <a-form layout="vertical">
        <a-form-item label="所属课程" required><a-select v-model:value="draft.course_id" :options="courses.map((item) => ({ label: item.name, value: item.id }))" /></a-form-item>
        <a-form-item label="标题" required><a-input v-model:value="draft.title" /></a-form-item>
        <a-form-item label="LaTeX" required><a-textarea v-model:value="draft.latex" :rows="3" /></a-form-item>
        <a-form-item label="解释"><a-textarea v-model:value="draft.explanation" :rows="2" /></a-form-item>
        <a-form-item label="适用条件"><a-input v-model:value="draft.conditions" /></a-form-item>
        <a-form-item label="常见错误"><a-input v-model:value="draft.common_mistakes" /></a-form-item>
      </a-form>
    </a-modal>
  </div>
</template>
