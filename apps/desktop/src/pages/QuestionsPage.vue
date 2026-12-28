<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import { message } from "ant-design-vue";
import {
  CheckCircle2,
  BookOpen,
  ChevronDown,
  ExternalLink,
  Filter,
  Globe2,
  LibraryBig,
  Play,
  Search,
  ShieldCheck,
  Sparkles,
} from "lucide-vue-next";
import { api } from "@/services/api";

interface Question {
  id: number;
  course_id: number;
  chapter_id: number | null;
  type: string;
  stem: string;
  options: string[];
  difficulty: number;
  source_type: string;
  source_year: number | null;
  generated_by_ai: boolean;
  verification_status: string;
  confidence: number;
  knowledge_point_ids: number[];
  source?: { title: string; url: string; domain: string; official: boolean };
}

interface Lesson { id: number; title: string; mastery: number; question_count: number }
interface Unit { id: number; title: string; lesson_count: number; question_count: number; lessons: Lesson[] }
interface Course { id: number; name: string; lesson_count: number }

interface Candidate {
  id: number;
  stem: string;
  options: string[];
  answer: string;
  explanation: string;
  option_analysis: Record<string, string>;
  difficulty: number;
  confidence: number;
  verification_status: string;
  extraction_mode: string;
  imported_question_id: number | null;
  source: {
    title: string;
    url: string;
    domain: string;
    official: boolean;
    excerpt: string;
  };
}

const router = useRouter();
const route = useRoute();
const questions = ref<Question[]>([]);
const total = ref(0);
const currentPage = ref(Math.max(1, Number(localStorage.getItem("yantu.questions.page")) || 1));
const pageSize = 20;
const loading = ref(true);
const savedFilters = (() => {
  try { return JSON.parse(localStorage.getItem("yantu.questions.filters") || "{}"); }
  catch { return {}; }
})();
const filters = reactive({
  search: String(route.query.search || savedFilters.search || ""),
  course_id: savedFilters.course_id as number | undefined,
  type: savedFilters.type as string | undefined,
  verification_status: savedFilters.verification_status as string | undefined,
});
const courses = ref<Course[]>([]);
const selectedBookId = ref<number | undefined>(Number(localStorage.getItem("yantu.questions.book")) || undefined);
const curriculum = ref<Unit[]>([]);
const curriculumLoading = ref(false);
const curriculumExpanded = ref(localStorage.getItem("yantu.questions.curriculumExpanded") === "true");
const smartOpen = ref(false);
const searching = ref(false);
const searchError = ref("");
const candidates = ref<Candidate[]>([]);
const target = ref<{ course: string; point: string; mastery: number } | null>(null);
const BOOK_ORDER = ["数据结构", "计算机组成原理", "操作系统", "计算机网络"];
const books = computed(() => courses.value
  .filter((course) => BOOK_ORDER.includes(course.name))
  .sort((left, right) => BOOK_ORDER.indexOf(left.name) - BOOK_ORDER.indexOf(right.name)));
const selectedBook = computed(() => books.value.find((course) => course.id === selectedBookId.value));
const curriculumStats = computed(() => ({
  units: curriculum.value.length,
  lessons: curriculum.value.reduce((count, unit) => count + unit.lesson_count, 0),
  questions: curriculum.value.reduce((count, unit) => count + unit.question_count, 0),
}));

function errorText(error: unknown): string {
  const value = error as { response?: { data?: { detail?: string } }; message?: string };
  return value.response?.data?.detail || value.message || "操作失败";
}

function sourceLabel(question: Question): string {
  if (question.source?.official) return "权威公开来源";
  if (question.source_type === "question_bank_markdown") return "本地资料题库";
  if (question.source_type === "subject_question_bank_markdown") return "408 学科题库";
  if (question.source_type === "academic_web") return "高校教学平台";
  if (question.generated_by_ai) return "题库 Agent 校验题";
  return "本地题库";
}

function questionTypeLabel(type: string): string {
  return ({
    single_choice: "单选题",
    multiple_choice: "多选题",
    true_false: "判断题",
    short_answer: "简答题",
  } as Record<string, string>)[type] || "综合题";
}

async function load(resetPage = false) {
  if (resetPage) currentPage.value = 1;
  loading.value = true;
  try {
    const shouldLoadCatalog = courses.value.length === 0;
    const [questionResponse, courseResponse] = await Promise.all([
      api.get("/questions", { params: { ...filters, page: currentPage.value, page_size: pageSize } }),
      shouldLoadCatalog ? api.get("/courses") : Promise.resolve({ data: courses.value }),
    ]);
    questions.value = questionResponse.data.items;
    total.value = questionResponse.data.total;
    courses.value = courseResponse.data;
    if (!books.value.some((course) => course.id === selectedBookId.value)) {
      selectedBookId.value = books.value[0]?.id;
    }
    if (shouldLoadCatalog) await loadCurriculum();
  } finally {
    loading.value = false;
  }
}

async function changePage(page: number) {
  currentPage.value = page;
  localStorage.setItem("yantu.questions.page", String(page));
  await load();
  document.querySelector(".question-filters")?.scrollIntoView({ block: "start" });
}

async function loadCurriculum() {
  const courseId = selectedBookId.value;
  if (!courseId) return;
  curriculumLoading.value = true;
  try {
    curriculum.value = (await api.get<{ units: Unit[] }>(`/courses/${courseId}/curriculum`)).data.units;
  } finally {
    curriculumLoading.value = false;
  }
}

async function selectBook(courseId: number) {
  if (courseId === selectedBookId.value) return;
  selectedBookId.value = courseId;
  curriculum.value = [];
  await loadCurriculum();
}

async function practiceLesson(lesson: Lesson) {
  const courseId = selectedBookId.value;
  if (!courseId) return;
  const session = (await api.post("/practice-sessions", {
    mode: "lesson",
    course_id: courseId,
    lesson_id: lesson.id,
    count: Math.max(3, Math.min(20, lesson.question_count || 3)),
  })).data;
  await router.push(`/practice/${session.id}`);
}

function openSmartSearch() {
  candidates.value = [];
  target.value = null;
  searchError.value = "";
  smartOpen.value = true;
}

async function searchOnline() {
  const apiKey = window.yantu
    ? await window.yantu.getSecret("deepseek.api_key")
    : "";
  if (!apiKey) {
    message.error("Agent 服务凭据不可用，请重新启动客户端");
    return;
  }
  searching.value = true;
  searchError.value = "";
  try {
    const response = await api.post(
      "/questions/search-online",
      {
        course_id: filters.course_id,
        count: 3,
        difficulty: 0.6,
        api_key: apiKey,
        model: "deepseek-v4-flash",
      },
      { timeout: 90_000 },
    );
    candidates.value = response.data.candidates;
    target.value = {
      course: response.data.course.name,
      point: response.data.knowledge_point.name,
      mastery: response.data.knowledge_point.mastery,
    };
  } catch (error) {
    searchError.value = errorText(error);
  } finally {
    searching.value = false;
  }
}

async function importCandidate(candidate: Candidate) {
  const response = await api.post(
    `/questions/candidates/${candidate.id}/import`,
  );
  candidate.imported_question_id = response.data.id;
  candidate.verification_status = "imported";
    message.success("已加入本地题库");
    await load();
}

async function openSource(url: string) {
  if (url.startsWith("local-document://")) {
    await router.push("/data-center");
    return;
  }
  if (window.yantu) await window.yantu.openExternal(url);
  else window.open(url, "_blank", "noopener,noreferrer");
}

async function verify(id: number) {
  await api.post(`/questions/${id}/verify`);
  await load();
}

async function practice(question: Question) {
  const session = (await api.post("/practice-sessions", question.type === "short_answer"
    ? { mode: "short_answer", question_ids: [question.id] }
    : question.chapter_id
    ? { mode: "lesson", course_id: question.course_id, lesson_id: question.chapter_id, count: 3 }
    : { mode: "sequential", question_ids: [question.id] })).data;
  await router.push(`/practice/${session.id}`);
}

onMounted(() => void load());
watch(() => route.query.search, (value) => {
  const next = String(value || "");
  if (next !== filters.search) {
    filters.search = next;
    void load(true);
  }
});
watch(selectedBookId, (value) => {
  if (value) localStorage.setItem("yantu.questions.book", String(value));
});
watch(curriculumExpanded, (value) => localStorage.setItem("yantu.questions.curriculumExpanded", String(value)));
watch(filters, (value) => localStorage.setItem("yantu.questions.filters", JSON.stringify(value)), { deep: true });
</script>

<template>
  <div class="page-stack" data-testid="page-questions">
    <header class="page-heading">
      <div>
        <p class="eyebrow">本地题库与联网补题</p>
        <h1>智能题库</h1>
        <p>根据掌握度定位薄弱知识点，检索公开资料并由题库 Agent 校验答案。</p>
      </div>
      <a-button type="primary" @click="openSmartSearch">
        <Globe2 :size="15" />智能联网补题
      </a-button>
    </header>

    <section class="curriculum-browser">
      <header>
        <div><strong>408 课程训练地图</strong><span>按书籍、单元和课时组织已验证的可练题目</span></div>
        <a-spin v-if="curriculumLoading" size="small" />
        <button
          v-else
          type="button"
          class="curriculum-toggle"
          :aria-expanded="curriculumExpanded"
          @click="curriculumExpanded = !curriculumExpanded"
        >
          {{ curriculumExpanded ? "收起课时" : "展开课时" }}<ChevronDown :size="14" :class="{ expanded: curriculumExpanded }" />
        </button>
      </header>
      <nav class="curriculum-books" aria-label="408 书目">
        <button
          v-for="book in books"
          :key="book.id"
          :class="{ active: book.id === selectedBookId }"
          :aria-current="book.id === selectedBookId ? 'page' : undefined"
          @click="selectBook(book.id)"
        >
          <BookOpen :size="15" />
          <span><strong>{{ book.name }}</strong><small>{{ book.lesson_count }} 个课时</small></span>
        </button>
      </nav>
      <div v-if="selectedBook" class="curriculum-book-meta">
        <strong>{{ selectedBook.name }}</strong>
        <span>{{ curriculumStats.units }} 单元</span>
        <span>{{ curriculumStats.lessons }} 课时</span>
        <span>{{ curriculumStats.questions }} 道可练题</span>
      </div>
      <div v-if="curriculumExpanded && curriculum.length" class="curriculum-units">
        <article v-for="unit in curriculum" :key="unit.id" class="curriculum-unit">
          <header><strong>{{ unit.title }}</strong><small>{{ unit.lesson_count }} 个课时 · {{ unit.question_count }} 题</small></header>
          <div class="curriculum-lessons">
            <button v-for="lesson in unit.lessons" :key="lesson.id" @click="practiceLesson(lesson)">
              <span><b>{{ lesson.title }}</b><small>掌握 {{ lesson.mastery }}% · {{ lesson.question_count }} 题</small></span>
              <Play :size="13" />
            </button>
          </div>
        </article>
      </div>
      <a-empty v-else-if="curriculumExpanded && !curriculumLoading && !curriculum.length" description="当前书目暂无可练课时" />
    </section>

    <section class="question-filters">
      <a-input
        v-model:value="filters.search"
        placeholder="搜索题干"
        @press-enter="load(true)"
      >
        <template #prefix><Search :size="14" /></template>
      </a-input>
      <a-select
        v-model:value="filters.course_id"
        allow-clear
        placeholder="全部课程"
        :options="courses.map((course) => ({ label: course.name, value: course.id }))"
        @change="load(true)"
      />
      <a-select
        v-model:value="filters.type"
        allow-clear
        placeholder="全部题型"
        :options="[
          { label: '单选', value: 'single_choice' },
          { label: '多选', value: 'multiple_choice' },
          { label: '判断', value: 'true_false' },
          { label: '简答', value: 'short_answer' },
        ]"
        @change="load(true)"
      />
      <a-select
        v-model:value="filters.verification_status"
        allow-clear
        placeholder="全部审核状态"
        :options="[
          { label: '已验证', value: 'verified' },
          { label: '待审核', value: 'pending_review' },
        ]"
        @change="load(true)"
      />
      <a-button @click="load(true)"><Filter :size="14" />筛选</a-button>
    </section>

    <a-skeleton v-if="loading" active />
    <a-empty v-else-if="!questions.length" description="当前筛选没有题目">
      <a-button
        @click="
          filters.search = '';
          filters.verification_status = undefined;
          load(true);
        "
      >清除筛选</a-button>
    </a-empty>
    <section v-else class="question-list">
      <article v-for="question in questions" :key="question.id">
        <header>
          <span>{{ questionTypeLabel(question.type) }}</span>
          <span>难度 {{ question.difficulty }}</span>
          <span>{{ sourceLabel(question) }}</span>
          <span :class="question.verification_status">
            {{ question.verification_status === "verified" ? "已验证" : "待审核" }}
          </span>
        </header>
        <h2>{{ question.stem }}</h2>
        <div class="question-options">
          <span v-for="(option, index) in question.options" :key="option">
            {{ String.fromCharCode(65 + index) }}. {{ option }}
          </span>
        </div>
        <footer>
          <button
            v-if="question.source?.url"
            class="source-link"
            @click="openSource(question.source.url)"
          >
            <ExternalLink :size="13" />{{ question.source.domain }}
          </button>
          <small v-else-if="question.generated_by_ai">
            题库 Agent 校验 · 可信度 {{ Math.round(question.confidence * 100) }}%
          </small>
          <span v-else />
          <a-button
            v-if="question.verification_status === 'pending_review'"
            size="small"
            type="primary"
            @click="verify(question.id)"
          >
            <CheckCircle2 :size="14" />审核通过
          </a-button>
          <a-button v-else size="small" type="primary" @click="practice(question)">
            <Play :size="14" />开始练习
          </a-button>
        </footer>
      </article>
    </section>
    <a-pagination
      :current="currentPage"
      :total="total"
      :page-size="pageSize"
      :show-size-changer="false"
      show-less-items
      @change="changePage"
    />

    <a-modal
      v-model:open="smartOpen"
      title="智能联网补题"
      :width="820"
      :footer="null"
    >
      <div class="smart-question-panel">
        <a-alert
          type="info"
          show-icon
          message="权威公开来源优先"
          description="系统自动选择掌握度最低的知识点，检索教育主管部门、高校官网和高校教学平台，再由题库 Agent 校验唯一答案与每个选项。"
        />
        <div class="smart-search-bar">
          <div v-if="target" class="smart-target">
            <span>{{ target.course }}</span>
            <strong>{{ target.point }}</strong>
            <small>当前掌握度 {{ Math.round(target.mastery * 100) }}%</small>
          </div>
          <div v-else>
            <strong>自动诊断薄弱知识点</strong>
            <p>选中课程时只在该课程内诊断；未选择时从全部课程中选择。</p>
          </div>
          <a-button type="primary" :loading="searching" @click="searchOnline">
            <Sparkles :size="15" />{{ searching ? "正在检索与校验" : "开始智能检索" }}
          </a-button>
        </div>
        <a-alert v-if="searchError" type="error" show-icon :message="searchError" />
        <a-spin :spinning="searching" tip="正在搜索公开网页，并由题库 Agent 进行答案校验...">
          <div v-if="candidates.length" class="candidate-list">
            <article v-for="candidate in candidates" :key="candidate.id">
              <header>
                <span><ShieldCheck :size="13" />唯一答案已校验</span>
                <span>可信度 {{ Math.round(candidate.confidence * 100) }}%</span>
                <button @click="openSource(candidate.source.url)">
                  <ExternalLink :size="13" />{{ candidate.source.domain }}
                </button>
              </header>
              <h3>{{ candidate.stem }}</h3>
              <div class="candidate-options">
                <p v-for="(option, index) in candidate.options" :key="option">
                  <b>{{ String.fromCharCode(65 + index) }}</b>{{ option }}
                </p>
              </div>
              <a-collapse ghost>
                <a-collapse-panel key="analysis" header="查看答案与逐项分析">
                  <strong>正确答案：{{ candidate.answer }}</strong>
                  <p v-for="key in ['A', 'B', 'C', 'D']" :key="key">
                    {{ key }}：{{ candidate.option_analysis[key] }}
                  </p>
                  <small>来源：{{ candidate.source.title }}</small>
                </a-collapse-panel>
              </a-collapse>
              <footer>
                <span><LibraryBig :size="13" />确认后写入本地题库并关联该知识点</span>
                <a-button
                  type="primary"
                  :disabled="!!candidate.imported_question_id"
                  @click="importCandidate(candidate)"
                >
                  <CheckCircle2 :size="14" />
                  {{ candidate.imported_question_id ? "已加入题库" : "加入题库" }}
                </a-button>
              </footer>
            </article>
          </div>
        </a-spin>
      </div>
    </a-modal>
  </div>
</template>
