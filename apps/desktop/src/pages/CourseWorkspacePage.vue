<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import MarkdownIt from "markdown-it";
import { message } from "ant-design-vue";
import { Bot, BookOpen, ExternalLink, FileText, Save, Search, Sparkles } from "lucide-vue-next";
import MathFormula from "@/components/MathFormula.vue";
import { api } from "@/services/api";
import { selectLectureSources, type CourseWorkspaceSource } from "@/services/domains/courseWorkspaceSources";
const route = useRoute();
const router = useRouter();
const courseId = Number(route.params.courseId);
const workspaceStorageKey = `yantu.courseWorkspace.${courseId}`;
interface ChapterItem {
  id: number;
  parent_id: number | null;
  title: string;
  order_index: number;
}
const chapters = ref<ChapterItem[]>([]);
const points = ref<
  Array<{
    id: number;
    chapter_id: number;
    name: string;
    definition: string;
    mastery: number;
  }>
>([]);
const notes = ref<
  Array<{
    id: number;
    title: string;
    content_markdown: string;
    updated_at: string;
  }>
>([]);
const selectedPoint = ref<number | null>(null);
const selectedNote = ref<number | null>(null);
const noteTitle = ref("");
const noteContent = ref("");
const saved = ref(true);
type WorkspaceTab = "note" | "lecture" | "resources" | "formulas";
type SourceItem = CourseWorkspaceSource;
interface FormulaCard {
  id: number;
  knowledge_point_id: number | null;
  title: string;
  latex: string;
  explanation: string;
  conditions: string;
}
interface AgentResponse {
  run_id: number;
  content: string;
  confidence: number;
  citations: Array<{
    document_name: string;
    heading_path: string[];
    excerpt: string;
    url?: string;
  }>;
}
const requestedTab = String(route.query.tab || "");
const activeTab = ref<WorkspaceTab>(
  (["note", "lecture", "resources", "formulas"] as WorkspaceTab[]).includes(requestedTab as WorkspaceTab)
    ? requestedTab as WorkspaceTab
    : (["note", "lecture", "resources", "formulas"] as WorkspaceTab[]).includes(localStorage.getItem(`${workspaceStorageKey}.tab`) as WorkspaceTab)
      ? localStorage.getItem(`${workspaceStorageKey}.tab`) as WorkspaceTab
      : "lecture",
);
const sources = ref<SourceItem[]>([]);
const formulas = ref<FormulaCard[]>([]);
const contextLoading = ref(false);
const agentLoading = ref(false);
const agentAction = ref("");
const agentError = ref("");
const agentResult = ref<AgentResponse | null>(null);
let saveTimer: number | undefined;
let scrollTimer: number | undefined;
const contentScroller = ref<HTMLElement | null>(null);
const directoryScroller = ref<HTMLElement | null>(null);
const md = new MarkdownIt({ html: false, linkify: true });
const preview = computed(() => md.render(noteContent.value));
const currentPoint = computed(() => points.value.find((point) => point.id === selectedPoint.value));
const currentLesson = computed(() => chapters.value.find((chapter) => chapter.id === currentPoint.value?.chapter_id));
const lectureSources = computed(() => selectLectureSources(
  sources.value,
  currentLesson.value?.title,
  currentPoint.value?.name,
));
const directorySections = computed(() => {
  // The database still contains legacy flat chapters alongside the formal
  // unit -> lesson curriculum. Only units with child lessons belong here.
  const childrenByParent = new Map<number, ChapterItem[]>();
  for (const chapter of chapters.value) {
    if (chapter.parent_id !== null) {
      const children = childrenByParent.get(chapter.parent_id) || [];
      children.push(chapter);
      childrenByParent.set(chapter.parent_id, children);
    }
  }
  return chapters.value
    .filter((chapter) => chapter.parent_id === null && childrenByParent.has(chapter.id))
    .sort((a, b) => a.order_index - b.order_index || a.id - b.id)
    .map((unit) => ({
      ...unit,
      points: (childrenByParent.get(unit.id) || [])
        .sort((a, b) => a.order_index - b.order_index || a.id - b.id)
        .flatMap((lesson) => points.value.filter((point) => point.chapter_id === lesson.id))
        .map((point) => ({ point, lesson: chapters.value.find((item) => item.id === point.chapter_id) }))
        .map(({ point, lesson }) => ({
          ...point,
          // Keep the formal lesson title as the navigation label when the
          // knowledge-point name is only a generated duplicate.
          displayName: lesson?.title || point.name,
        })),
    }));
});
const agentHtml = computed(() => md.render(agentResult.value?.content || ""));
const visibleFormulas = computed(() => {
  const exact = formulas.value.filter((card) => card.knowledge_point_id === selectedPoint.value);
  return exact.length ? exact : formulas.value.slice(0, 6);
});
async function load() {
  const [c, p, n, f] = await Promise.all([
    api.get(`/courses/${courseId}/chapters`),
    api.get(`/courses/${courseId}/knowledge-points`),
    api.get(`/courses/${courseId}/notes`),
    api.get("/formula-cards", { params: { course_id: courseId } }),
  ]);
  chapters.value = c.data;
  points.value = p.data;
  notes.value = n.data;
  formulas.value = f.data;
  const routePoint = Number(route.query.point) || Number(localStorage.getItem(`${workspaceStorageKey}.point`));
  const visiblePointIds = new Set(directorySections.value.flatMap((section) => section.points.map((item) => item.id)));
  if (points.value.length) {
    selectedPoint.value = points.value.some((point) => point.id === routePoint && visiblePointIds.has(point.id))
      ? routePoint
      : points.value.find((point) => visiblePointIds.has(point.id))?.id || points.value[0].id;
  }
  const savedNote = Number(localStorage.getItem(`${workspaceStorageKey}.note`));
  if (notes.value.length) openNote(notes.value.find((note) => note.id === savedNote) || notes.value[0]);
  await loadContext();
  await nextTick();
  restoreScroll();
  restoreDirectoryScroll();
}

function scrollKey(tab = activeTab.value, point = selectedPoint.value) {
  return `${workspaceStorageKey}.scroll.${point || "course"}.${tab}`;
}

function rememberScroll() {
  const key = scrollKey();
  const top = contentScroller.value?.scrollTop || 0;
  window.clearTimeout(scrollTimer);
  scrollTimer = window.setTimeout(() => {
    localStorage.setItem(key, String(top));
  }, 120);
}

function restoreScroll() {
  if (contentScroller.value) contentScroller.value.scrollTop = Number(localStorage.getItem(scrollKey()) || 0);
}

function directoryScrollKey() {
  return `${workspaceStorageKey}.directoryScroll`;
}

function rememberDirectoryScroll() {
  if (directoryScroller.value) {
    localStorage.setItem(directoryScrollKey(), String(directoryScroller.value.scrollTop));
  }
}

function restoreDirectoryScroll() {
  const scroller = directoryScroller.value;
  if (!scroller) return;
  scroller.scrollTop = Number(localStorage.getItem(directoryScrollKey()) || 0);
  const active = scroller.querySelector<HTMLElement>("button.active");
  if (!active) return;
  const visibleTop = scroller.scrollTop;
  const visibleBottom = visibleTop + scroller.clientHeight;
  const itemTop = active.offsetTop;
  const itemBottom = itemTop + active.offsetHeight;
  if (itemTop < visibleTop) scroller.scrollTop = itemTop;
  else if (itemBottom > visibleBottom) scroller.scrollTop = itemBottom - scroller.clientHeight;
}

async function switchTab(tab: WorkspaceTab) {
  if (tab === activeTab.value) return;
  rememberScroll();
  activeTab.value = tab;
  await router.replace({ query: { ...route.query, point: selectedPoint.value || undefined, tab } });
  await nextTick();
  restoreScroll();
}

async function loadContext() {
  if (!currentPoint.value) return;
  contextLoading.value = true;
  try {
    sources.value = (await api.get<SourceItem[]>("/search", {
      params: {
        q: [currentLesson.value?.title, currentPoint.value.name, currentPoint.value.definition]
          .filter(Boolean)
          .join(" "),
        course_id: courseId,
        limit: 8,
      },
    })).data;
  } finally {
    contextLoading.value = false;
  }
}

async function selectPoint(pointId: number) {
  if (selectedPoint.value === pointId) return;
  rememberDirectoryScroll();
  selectedPoint.value = pointId;
  activeTab.value = "lecture";
  agentResult.value = null;
  agentError.value = "";
  await router.replace({ query: { ...route.query, point: String(pointId), tab: "lecture" } });
  await loadContext();
  await nextTick();
  restoreScroll();
}

function errorText(error: unknown): string {
  const value = error as { response?: { data?: { detail?: string } }; message?: string };
  return value.response?.data?.detail || value.message || "Agent 操作失败";
}

async function openSource(url?: string) {
  if (!url) {
    activeTab.value = "resources";
    return;
  }
  if (window.yantu) await window.yantu.openExternal(url);
  else window.open(url, "_blank", "noopener,noreferrer");
}

async function runAgent(action: "explain" | "practice" | "formula" | "sources") {
  const point = currentPoint.value;
  if (!point || agentLoading.value) return;
  if (action === "sources") {
    await loadContext();
    activeTab.value = "resources";
    message.success(`已找到 ${sources.value.length} 条本地教材依据`);
    return;
  }
  const prompts = {
    explain: `${point.name} ${point.definition}\n请基于本地教材，用更简单的话解释这个知识点。先给直观类比，再说明核心机制、边界和常见误区，控制在 500 字以内。`,
    practice: `${point.name} ${point.definition}\n请基于本地教材生成一道可作答的 408 递进练习，给出题目、选项或作答要求、提示，并在明确分隔后给出答案与逐项分析，控制在 500 字以内。`,
    formula: `${point.name} ${point.definition}\n请从本地教材和当前知识点中提取需要记忆的公式、复杂度或关键关系。逐条说明符号含义、适用条件和常见误用；没有数学公式时请给出可记忆的复杂度关系，控制在 500 字以内。`,
  };
  agentLoading.value = true;
  agentAction.value = action;
  agentError.value = "";
  agentResult.value = null;
  try {
    const response = await api.post<AgentResponse>("/ai/chat", {
      message: prompts[action],
      task_type: `workspace_${action}`,
      context_type: "knowledge_point",
      context_id: String(point.id),
      use_local_search: true,
      response_mode: action === "practice" ? "practice" : "text",
      page_context: [
        `课程：数据结构`,
        `当前知识点：${point.name}`,
        `定义：${point.definition}`,
        `当前笔记：${noteContent.value.slice(0, 1200) || "暂无"}`,
        ...lectureSources.value.slice(0, 3).map((source) => `本地讲义：${source.excerpt.slice(0, 800)}`),
      ].join("\n"),
    }, { timeout: 60_000 });
    agentResult.value = response.data;
  } catch (error) {
    agentError.value = errorText(error);
  } finally {
    agentLoading.value = false;
  }
}
function openNote(note: {
  id: number;
  title: string;
  content_markdown: string;
}) {
  selectedNote.value = note.id;
  localStorage.setItem(`${workspaceStorageKey}.note`, String(note.id));
  noteTitle.value = note.title;
  noteContent.value = note.content_markdown;
  saved.value = true;
}
async function save() {
  if (!selectedNote.value) return;
  await api.put(`/notes/${selectedNote.value}`, {
    title: noteTitle.value,
    content_markdown: noteContent.value,
  });
  saved.value = true;
}
watch([noteTitle, noteContent], () => {
  if (!selectedNote.value) return;
  saved.value = false;
  window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => void save(), 800);
});
watch(activeTab, (value) => localStorage.setItem(`${workspaceStorageKey}.tab`, value));
watch(selectedPoint, (value) => {
  if (value) localStorage.setItem(`${workspaceStorageKey}.point`, String(value));
});
watch(() => route.query.point, async (value) => {
  const pointId = Number(value);
  if (!points.value.some((point) => point.id === pointId) || selectedPoint.value === pointId) return;
  selectedPoint.value = pointId;
  activeTab.value = "lecture";
  agentResult.value = null;
  await loadContext();
});
onMounted(() => void load());
onBeforeUnmount(() => {
  if (contentScroller.value) localStorage.setItem(scrollKey(), String(contentScroller.value.scrollTop));
  rememberDirectoryScroll();
  window.clearTimeout(saveTimer);
  window.clearTimeout(scrollTimer);
});
</script>
<template>
  <div class="course-workspace">
    <aside ref="directoryScroller" class="workspace-tree" @scroll.passive="rememberDirectoryScroll">
      <header><BookOpen :size="16" /><strong>课程目录</strong></header>
      <section v-for="chapter in directorySections" :key="chapter.id">
        <p>{{ chapter.title }}</p>
          <button
          v-for="point in chapter.points"
          :key="point.id"
          :class="{ active: selectedPoint === point.id }"
          @click="selectPoint(point.id)"
        >
          <span>{{ point.displayName }}</span
          ><small>{{ point.mastery }}%</small>
        </button>
      </section>
    </aside>
    <main class="workspace-editor">
      <header>
        <div v-if="activeTab === 'note'"><FileText :size="15" /><input v-model="noteTitle" /></div>
        <div v-else><BookOpen :size="15" /><strong>{{ currentPoint?.name }}</strong></div>
        <span v-if="activeTab === 'note'"><Save :size="13" />{{ saved ? "已保存" : "正在保存" }}</span>
        <span v-else><Search :size="13" />本地教材 · {{ sources.length }} 条依据</span>
      </header>
      <div class="editor-tabs">
        <button :class="{ active: activeTab === 'note' }" @click="switchTab('note')">笔记</button>
        <button :class="{ active: activeTab === 'lecture' }" @click="switchTab('lecture')">讲义</button>
        <button :class="{ active: activeTab === 'resources' }" @click="switchTab('resources')">资料</button>
        <button :class="{ active: activeTab === 'formulas' }" @click="switchTab('formulas')">公式</button>
      </div>
      <div v-if="activeTab === 'note'" ref="contentScroller" class="note-split" @scroll="rememberScroll">
        <textarea v-model="noteContent" aria-label="Markdown 笔记编辑器" />
        <article class="markdown-preview" v-html="preview" />
      </div>
      <section v-else-if="activeTab === 'lecture'" ref="contentScroller" class="workspace-content-view" @scroll="rememberScroll">
        <a-spin v-if="contextLoading" />
        <a-empty v-else-if="!lectureSources.length" description="本地教材暂未匹配到该课时" />
        <article v-for="(source, index) in lectureSources" v-else :key="`${source.document_id}-${index}`" class="lecture-section">
          <header>
            <div><span>讲义 {{ String(index + 1).padStart(2, '0') }}</span><strong>{{ source.heading_path.at(-1) || currentPoint?.name }}</strong></div>
            <button v-if="source.source_url" type="button" title="核对开源教材" aria-label="在浏览器中核对开源教材" @click="openSource(source.source_url)"><ExternalLink :size="13" /></button>
          </header>
          <p>{{ source.excerpt }}</p>
        </article>
      </section>
      <section v-else-if="activeTab === 'resources'" ref="contentScroller" class="workspace-content-view source-records" @scroll="rememberScroll">
        <a-empty v-if="!sources.length" description="暂无本地来源" />
        <article v-for="(source, index) in sources" v-else :key="`${source.document_id}-${index}`">
          <div><FileText :size="15" /><span><strong>{{ source.title }}</strong><small>{{ source.heading_path.join(' / ') || '正文索引' }}</small></span></div>
          <p>{{ source.excerpt }}</p>
          <button v-if="source.source_url" @click="openSource(source.source_url)"><ExternalLink :size="13" />核对原项目</button>
        </article>
      </section>
      <section v-else ref="contentScroller" class="workspace-content-view formula-records" @scroll="rememberScroll">
        <a-empty v-if="!visibleFormulas.length" description="当前课程暂无公式卡" />
        <article v-for="formula in visibleFormulas" v-else :key="formula.id">
          <header><strong>{{ formula.title }}</strong><span>{{ formula.knowledge_point_id === selectedPoint ? '当前知识点' : '课程公式' }}</span></header>
          <MathFormula :latex="formula.latex" />
          <p>{{ formula.explanation }}</p>
          <small>{{ formula.conditions }}</small>
        </article>
      </section>
    </main>
    <aside class="workspace-ai">
      <header><Bot :size="16" /><strong>学习 Agent</strong></header>
      <div class="context-chip">当前知识点</div>
      <strong>{{ currentPoint?.name }}</strong>
      <p>{{ currentPoint?.definition }}</p>
      <button :disabled="agentLoading" @click="runAgent('explain')"><Sparkles :size="14" />{{ agentLoading && agentAction === 'explain' ? '正在解释' : '用更简单的话解释' }}</button>
      <button :disabled="agentLoading" @click="runAgent('practice')">{{ agentLoading && agentAction === 'practice' ? '正在生成' : '生成练习' }}</button>
      <button :disabled="agentLoading" @click="runAgent('formula')">{{ agentLoading && agentAction === 'formula' ? '正在提取' : '提取公式' }}</button>
      <button :disabled="agentLoading" @click="runAgent('sources')">查找来源</button>
      <a-alert v-if="agentError" type="error" show-icon :message="agentError" />
      <article v-if="agentResult" class="workspace-agent-result">
        <header><span>Agent 结果</span><small>运行 #{{ agentResult.run_id }} · {{ agentResult.citations.length ? `${agentResult.citations.length} 条本地依据` : "通用知识说明" }}</small></header>
        <div v-html="agentHtml" />
        <footer v-if="agentResult.citations.length">
          <span>引用依据 {{ agentResult.citations.length }}</span>
          <button v-for="(citation, index) in agentResult.citations" :key="index" @click="openSource(citation.url)">
            {{ citation.heading_path.at(-1) || citation.document_name }}
          </button>
        </footer>
      </article>
      <div v-else class="workspace-agent-status">
        <span>{{ sources.length ? `已关联 ${sources.length} 条本地教材依据` : '正在等待本地教材上下文' }}</span>
      </div>
    </aside>
  </div>
</template>
