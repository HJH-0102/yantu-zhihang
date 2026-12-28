<script setup lang="ts">
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  watch,
} from "vue";
import EditorWorker from "monaco-editor/esm/vs/editor/editor.worker?worker";
import { Terminal } from "@xterm/xterm";
import "@xterm/xterm/css/xterm.css";
import { message } from "ant-design-vue";
import { useRoute } from "vue-router";
import {
  Bot,
  CheckCircle2,
  ClipboardCheck,
  FileCode2,
  ListChecks,
  LoaderCircle,
  Play,
  Sparkles,
  TestTube2,
  Wrench,
  XCircle,
} from "lucide-vue-next";
import { api } from "@/services/api";
import { typographyPx } from "@/theme/typography";
import { freeCodeStarter } from "@/utils/codeStarters";

(self as unknown as { MonacoEnvironment: unknown }).MonacoEnvironment = {
  getWorker: () => new EditorWorker(),
};
interface Lab {
  id: number;
  title: string;
  description: string;
  language: string;
  starter_files: Record<string, string>;
  test_cases: Array<{ name?: string; input: string; expected: string }>;
  expected_complexity: string;
  difficulty: number;
}
interface Review {
  submission_id: number;
  execution: {
    status: string;
    stdout: string;
    stderr: string;
    duration_ms: number;
  };
  analysis: {
    summary: string;
    inferred_goal: string;
    correctness: "correct" | "partial" | "incorrect";
    goal_match_score: number;
    execution_analysis: string;
    efficiency_assessment: string;
    time_complexity: string;
    space_complexity: string;
    bottlenecks: string[];
    optimizations: string[];
    errors: Array<{ issue: string; location: string; guidance: string }>;
    knowledge_points: string[];
    suggested_code: string;
  };
  mastery_updates: Array<{
    knowledge_point_id: number;
    before: number;
    after: number;
  }>;
}

const route = useRoute();
const labs = ref<Lab[]>([]);
const selected = ref<Lab | null>(null);
const mode = ref<"training" | "free">("training");
const freeLanguage = ref("python");
const stdin = ref("");
const sourceContent = ref("");
const editorLoading = ref(true);
const editorEl = ref<HTMLElement | null>(null);
const terminalEl = ref<HTMLElement | null>(null);
const running = ref(false);
const reviewing = ref(false);
const generatingTests = ref(false);
const testResults = ref<
  Array<{
    index: number;
    passed: boolean;
    expected: string;
    actual: string;
    status: string;
  }>
>([]);
const generatedTests = ref<
  Array<{ name: string; input: string; expected: string }>
>([]);
const review = ref<Review | null>(null);
const executionStatusLabel = (status: string) => ({
  completed: "运行完成",
  success: "运行成功",
  failed: "运行失败",
  timeout: "运行超时",
  error: "执行异常",
} as Record<string, string>)[status] || "执行结束";
const environment = ref<any>(null);
type MonacoApi = typeof import("monaco-editor/esm/vs/editor/editor.api");
let monacoApi: MonacoApi | null = null;
let editor: import("monaco-editor/esm/vs/editor/editor.api").editor.IStandaloneCodeEditor | null = null;
let terminal: Terminal | null = null;
let terminalResizeObserver: ResizeObserver | null = null;
let modeChosenByUser = false;
let freeStarterSource = "";
const activeLanguage = computed(() =>
  mode.value === "training"
    ? selected.value?.language || "python"
    : freeLanguage.value,
);
const title = computed(() =>
  mode.value === "training"
    ? selected.value?.title || "训练实验"
    : "自由代码工作区",
);
const activeRuntimeReady = computed(() => Boolean(environment.value?.[activeLanguage.value]?.available));
const hasSource = computed(() => Boolean(sourceContent.value.trim()));
const activeRuntimeLabel = computed(() => {
  const runtime = environment.value?.[activeLanguage.value];
  if (!runtime) return "正在检测运行环境";
  if (!runtime.available) return "当前语言环境不可用";
  if (activeLanguage.value === "python") return "应用 Python 已就绪";
  return runtime.source === "bundled" ? "应用便携工具链已就绪" : "本机编译器已就绪";
});
function source() {
  return editor?.getValue() || sourceContent.value;
}
function write(text: string, color = "37") {
  terminal?.writeln(
    `\x1b[${color}m${String(text).replace(/\n/g, "\r\n")}\x1b[0m`,
  );
}
function errorText(error: unknown) {
  const value = error as {
    response?: { data?: { detail?: string } };
    message?: string;
  };
  return value.response?.data?.detail || value.message || "操作失败";
}
function setEditorLanguage(language: string) {
  const model = editor?.getModel();
  if (model)
    monacoApi?.editor.setModelLanguage(
      model,
      language === "c" || language === "cpp" ? "cpp" : "python",
    );
}
function layoutInteractiveSurfaces() {
  window.requestAnimationFrame(() => {
    editor?.layout();
    const rect = terminalEl.value?.getBoundingClientRect();
    if (rect && rect.width > 0 && rect.height > 0) {
      terminal?.resize(
        Math.max(24, Math.floor(rect.width / 6.5)),
        Math.max(6, Math.floor(rect.height / 12)),
      );
    }
  });
}
async function loadLab(lab: Lab, options: { initializing?: boolean } = {}) {
  if (!options.initializing) modeChosenByUser = true;
  mode.value = "training";
  selected.value = lab;
  testResults.value = [];
  review.value = null;
  editor?.setValue(Object.values(lab.starter_files)[0] || "");
  setEditorLanguage(lab.language);
}
function openFreeMode(options: { consumeDraft?: boolean; initializing?: boolean } = {}) {
  if (!options.initializing) modeChosenByUser = true;
  if (mode.value === "free" && !options.consumeDraft) return;
  mode.value = "free";
  testResults.value = [];
  generatedTests.value = [];
  review.value = null;
  stdin.value = "";
  editor?.setValue("");
  freeStarterSource = "";
  const draft = options.consumeDraft
    ? localStorage.getItem("yantu.free-code-draft")
    : null;
  let draftApplied = false;
  if (draft && options.consumeDraft) {
    try {
      const value = JSON.parse(draft) as {
        language?: string;
        stdin?: string;
        source?: string;
      };
      freeLanguage.value = value.language || "python";
      stdin.value = value.stdin || "";
      if (value.source?.trim()) editor?.setValue(value.source);
      else {
        freeStarterSource = freeCodeStarter(freeLanguage.value);
        editor?.setValue(freeStarterSource);
      }
      draftApplied = true;
      localStorage.removeItem("yantu.free-code-draft");
    } catch {
      localStorage.removeItem("yantu.free-code-draft");
    }
  }
  if (!draftApplied) {
    freeStarterSource = freeCodeStarter(freeLanguage.value);
    editor?.setValue(freeStarterSource);
  }
  setEditorLanguage(freeLanguage.value);
  editor?.focus();
}
async function openTrainingMode() {
  const lab = selected.value || labs.value[0];
  if (!lab) {
    message.warning("训练任务暂未加载，请稍后重试");
    return;
  }
  await loadLab(lab);
}
function changeLanguage(language: string) {
  if (language === freeLanguage.value) return;
  const current = source();
  const canReplaceStarter = !current.trim() || current.trim() === freeStarterSource.trim();
  freeLanguage.value = language;
  if (canReplaceStarter) {
    freeStarterSource = freeCodeStarter(language);
    editor?.setValue(freeStarterSource);
  } else {
    freeStarterSource = "";
  }
  review.value = null;
  generatedTests.value = [];
  testResults.value = [];
  setEditorLanguage(language);
}
async function run() {
  if (mode.value === "training" && !selected.value) return;
  if (!hasSource.value) {
    message.warning("请先输入代码");
    return;
  }
  running.value = true;
  terminal?.clear();
  write(`$ run ${activeLanguage.value} (timeout 8s)`, "36");
  try {
    const input =
      mode.value === "training"
        ? selected.value?.test_cases[0]?.input || ""
        : stdin.value;
    const result = (
      await api.post("/code/run", {
        language: activeLanguage.value,
        source: source(),
        stdin: input,
        timeout_seconds: 8,
        lab_id: mode.value === "training" ? selected.value?.id : null,
        goal:
          mode.value === "free"
            ? ""
            : selected.value?.description || "",
      })
    ).data;
    write(
      result.stdout || result.stderr || "程序没有输出",
      result.status === "success" ? "32" : "31",
    );
    write(
      `[${result.status}] ${result.duration_ms}ms · exit ${result.exit_code}`,
      "90",
    );
    if (result.compile_output)
      write(
        result.compile_output,
        result.status === "compile_error" ? "31" : "90",
      );
    if (result.output_truncated) write("输出已按 1MB 上限截断", "33");
  } catch (error) {
    write(errorText(error), "31");
  } finally {
    running.value = false;
  }
}
async function submit() {
  if (!selected.value) return;
  running.value = true;
  terminal?.clear();
  write(`$ test ${selected.value.title}`, "36");
  try {
    const result = (
      await api.post("/code/submit", {
        lab_id: selected.value.id,
        language: selected.value.language,
        source: source(),
        timeout_seconds: 8,
      })
    ).data;
    testResults.value = result.test_results;
    write(
      `tests: ${result.passed}/${result.total}`,
      result.status === "success" ? "32" : "31",
    );
  } catch (error) {
    write(`测试失败：${errorText(error)}`, "31");
  } finally {
    running.value = false;
  }
}
async function deepseekPayload() {
  const apiKey = window.yantu
    ? await window.yantu.getSecret("deepseek.api_key")
    : "";
  if (!apiKey) throw new Error("Agent 服务凭据不可用，请重新启动客户端");
  return {
    language: activeLanguage.value,
    source: source(),
    goal:
      mode.value === "free" ? "" : selected.value?.description || "",
    stdin:
      mode.value === "free"
        ? stdin.value
        : selected.value?.test_cases[0]?.input || "",
    api_key: apiKey,
    model: "deepseek-v4-flash",
  };
}
async function analyze() {
  if (!hasSource.value) {
    message.warning("请先输入代码");
    return;
  }
  reviewing.value = true;
  try {
    review.value = (
      await api.post("/code/analyze", await deepseekPayload(), {
        timeout: 90000,
      })
    ).data;
    write(
      `Agent review: ${review.value?.analysis.goal_match_score}/100`,
      "36",
    );
  } catch (error) {
    message.error(errorText(error));
  } finally {
    reviewing.value = false;
  }
}
async function generateTests() {
  if (!hasSource.value) {
    message.warning("请先输入代码");
    return;
  }
  generatingTests.value = true;
  try {
    generatedTests.value = (
      await api.post("/code/generate-tests", await deepseekPayload(), {
        timeout: 60000,
      })
    ).data.tests;
  } catch (error) {
    message.error(errorText(error));
  } finally {
    generatingTests.value = false;
  }
}
async function createRemediation() {
  if (!review.value) return;
  const response = await api.post(
    `/code/submissions/${review.value.submission_id}/remediation-task`,
  );
  message.success(`补救任务 #${response.data.task_id} 已加入备考计划`);
}
async function refreshEnvironment() {
  environment.value = (await api.get("/code/environment")).data;
  if (activeRuntimeReady.value) message.success(`${activeLanguage.value.toUpperCase()} 运行环境已就绪`);
}
onMounted(async () => {
  await nextTick();
  const [loadedMonaco] = await Promise.all([
    import("monaco-editor/esm/vs/editor/editor.api"),
    import("monaco-editor/esm/vs/basic-languages/python/python.contribution"),
    import("monaco-editor/esm/vs/basic-languages/cpp/cpp.contribution"),
  ]);
  monacoApi = loadedMonaco;
  editor = monacoApi.editor.create(editorEl.value!, {
    value: "",
    language: "python",
    theme: "vs",
    automaticLayout: true,
    fontSize: typographyPx("body-lg"),
    minimap: { enabled: false },
    scrollBeyondLastLine: false,
  });
  editor.onDidChangeModelContent(() => {
    sourceContent.value = editor?.getValue() || "";
  });
  editorLoading.value = false;
  terminal = new Terminal({
    theme: {
      background: "#f8fafc",
      foreground: "#243146",
      cursor: "#3269dd",
      selectionBackground: "#cbdaf9",
    },
    fontSize: typographyPx("body"),
    rows: 9,
    convertEol: true,
  });
  terminal.open(terminalEl.value!);
  terminalResizeObserver = new ResizeObserver(([entry]) => {
    const width = entry?.contentRect.width || 0;
    const height = entry?.contentRect.height || 0;
    if (width > 0 && height > 0) {
      terminal?.resize(
        Math.max(24, Math.floor(width / 6.5)),
        Math.max(6, Math.floor(height / 12)),
      );
    }
  });
  terminalResizeObserver.observe(terminalEl.value!);
  const environmentRequest = api
    .get("/code/environment")
    .then((result) => {
      environment.value = result.data;
    })
    .catch(() => undefined);
  let labLoadFailed = false;
  try {
    labs.value = (await api.get<Lab[]>("/code-labs")).data;
  } catch {
    labLoadFailed = true;
  }
  if (modeChosenByUser) return;
  if (route.query.mode === "free") openFreeMode({ consumeDraft: true, initializing: true });
  else if (labs.value.length) await loadLab(labs.value[0], { initializing: true });
  else {
    openFreeMode({ initializing: true });
    if (labLoadFailed) message.warning("训练任务暂未加载，自由代码仍可使用");
  }
  void environmentRequest;
});
watch(activeLanguage, setEditorLanguage);
watch(mode, async () => {
  await nextTick();
  layoutInteractiveSurfaces();
}, { flush: "post" });
onBeforeUnmount(() => {
  terminalResizeObserver?.disconnect();
  editor?.dispose();
  terminal?.dispose();
  editor = null;
  monacoApi = null;
  terminal = null;
});
</script>

<template>
  <div class="code-lab-page" :class="{ 'free-mode': mode === 'free' }">
    <aside class="lab-list">
      <header><FileCode2 :size="16" /><strong>代码实验室</strong></header>
      <div class="code-mode-switch">
        <button
          :class="{ active: mode === 'training' }"
          @click="openTrainingMode"
        >
          训练实验</button
        ><button :class="{ active: mode === 'free' }" @click="openFreeMode()">
          自由代码
        </button>
      </div>
      <template v-if="mode === 'training'"
        ><button
          v-for="lab in labs"
          :key="lab.id"
          :class="{ active: selected?.id === lab.id }"
          @click="loadLab(lab)"
        >
          <span>{{ lab.title }}</span
          ><small
            >{{ lab.language }} · 难度 {{ lab.difficulty.toFixed(1) }}</small
          >
        </button></template
      >
      <div v-else class="free-config">
        <label>语言</label
        ><a-segmented
          :value="freeLanguage"
          :options="[
            { label: 'Python', value: 'python' },
            { label: 'C', value: 'c' },
            { label: 'C++', value: 'cpp' },
          ]"
          block
          @change="changeLanguage(String($event))"
        />
      </div>
    </aside>
    <main class="code-main">
      <header>
        <div>
          <strong>{{ title }}</strong
          ><span>{{
            mode === "training" ? selected?.expected_complexity : activeLanguage
          }}</span><small :class="{ unavailable: !activeRuntimeReady }">{{ activeRuntimeLabel }}</small>
        </div>
        <div>
          <a-button :loading="running" :disabled="!hasSource" @click="run"
            ><Play :size="14" />运行</a-button
          ><a-button
            v-if="mode === 'training'"
            type="primary"
            :loading="running"
            :disabled="!selected || !hasSource"
            @click="submit"
            ><TestTube2 :size="14" />运行测试</a-button
          ><a-button v-else type="primary" :loading="reviewing" :disabled="!hasSource" @click="analyze"
            ><Sparkles :size="14" />Agent 评审</a-button
          >
        </div>
      </header>
      <section class="lab-context">
        <div v-if="mode === 'training'" class="lab-description">
          <p>{{ selected?.description }}</p>
          <span>本地运行 · 最长 10 秒 · 输出上限 1MB</span>
        </div>
        <a-alert v-if="activeLanguage !== 'python' && !activeRuntimeReady" class="compiler-banner" type="warning" show-icon message="当前语言环境暂不可用">
          <template #action><a-button size="small" @click="refreshEnvironment">重新检测</a-button></template>
        </a-alert>
      </section>
      <div class="monaco-shell">
        <div ref="editorEl" class="monaco-host" />
        <div v-if="editorLoading" class="monaco-loading" role="status"><LoaderCircle :size="18" />正在准备代码编辑器…</div>
      </div>
      <section class="terminal-panel">
        <div class="terminal-tabs">
          <button class="active">终端与编译输出</button>
          <span>最长 10 秒 · 输出上限 1MB</span>
        </div>
        <div class="terminal-body" :class="{ 'with-input': mode === 'free' }">
          <label v-if="mode === 'free'" class="terminal-input">
            <span>标准输入</span>
            <textarea v-model="stdin" spellcheck="false" placeholder="程序运行时读取的 stdin" />
          </label>
          <div class="terminal-output"><div ref="terminalEl" class="terminal-host" /></div>
        </div>
      </section>
    </main>
    <aside class="code-mentor">
      <header><Bot :size="16" /><strong>代码分析 Agent</strong></header>
      <p>Agent 根据源代码与真实运行结果识别用途，并评价正确性、效率、边界条件和优化空间。</p>
      <a-button block :loading="reviewing" :disabled="!hasSource" @click="analyze"
        ><ClipboardCheck :size="14" />分析当前代码</a-button
      ><a-button block :loading="generatingTests" :disabled="!hasSource" @click="generateTests"
        ><ListChecks :size="14" />生成边界测试</a-button
      >
      <div v-if="review" class="mentor-result rich-review">
        <div class="review-score">
          <span :class="review.analysis.correctness">{{
            { correct: "正确", partial: "需核对", incorrect: "有问题" }[review.analysis.correctness]
          }}</span
          ><strong>{{ review.analysis.goal_match_score }}</strong
          ><small>/100</small>
        </div>
        <div v-if="review.analysis.inferred_goal" class="review-intent">
          <span>识别到的代码目的</span>
          <p>{{ review.analysis.inferred_goal }}</p>
        </div>
        <p>{{ review.analysis.summary }}</p>
        <dl>
          <div>
            <dt>执行</dt>
            <dd>
              {{ executionStatusLabel(review.execution.status) }} ·
              {{ review.execution.duration_ms }}ms
            </dd>
          </div>
          <div>
            <dt>时间复杂度</dt>
            <dd>{{ review.analysis.time_complexity }}</dd>
          </div>
          <div>
            <dt>空间复杂度</dt>
            <dd>{{ review.analysis.space_complexity }}</dd>
          </div>
          <div>
            <dt>效率评价</dt>
            <dd>{{ review.analysis.efficiency_assessment }}</dd>
          </div>
        </dl>
        <template v-if="review.analysis.errors.length"
          ><strong>错误与修正</strong>
          <article
            v-for="item in review.analysis.errors"
            :key="item.issue"
            class="review-issue"
          >
            <b>{{ item.issue }}</b
            ><small>{{ item.location }}</small>
            <p>{{ item.guidance }}</p>
          </article></template
        ><template v-if="review.analysis.optimizations.length"
          ><strong>优化建议</strong>
          <ul>
            <li v-for="item in review.analysis.optimizations" :key="item">
              {{ item }}
            </li>
          </ul></template
        >
        <div
          v-if="review.analysis.knowledge_points.length"
          class="knowledge-tags"
        >
          <span v-for="item in review.analysis.knowledge_points" :key="item">{{
            item
          }}</span>
        </div>
        <a-collapse v-if="review.analysis.suggested_code" ghost
          ><a-collapse-panel key="code" header="查看建议代码">
            <pre>{{ review.analysis.suggested_code }}</pre>
          </a-collapse-panel></a-collapse
        ><a-button
          v-if="review.analysis.errors.length"
          block
          @click="createRemediation"
          ><Wrench :size="14" />加入补救计划</a-button
        >
      </div>
      <h3>{{ mode === "training" ? "测试用例" : "Agent 边界测试" }}</h3>
      <article
        v-for="(test, index) in mode === 'training'
          ? selected?.test_cases
          : generatedTests"
        :key="index"
      >
        <TestTube2 :size="14" />
        <div>
          <strong>{{ test.name || `用例 ${index + 1}` }}</strong
          ><small>输入 {{ test.input.trim() || "空" }}</small>
        </div>
        <CheckCircle2
          v-if="testResults[index]?.passed"
          :size="15"
          class="pass"
        /><XCircle v-else-if="testResults[index]" :size="15" class="fail" />
      </article>
    </aside>
  </div>
</template>
