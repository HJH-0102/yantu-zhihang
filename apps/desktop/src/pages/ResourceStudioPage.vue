<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  AudioLines, BookOpenCheck, Braces, CalendarPlus, CheckCircle2, ChevronDown,
  ChevronRight, CircleAlert, Clapperboard, Clock3, FileText, Headphones, ListChecks, LoaderCircle,
  Network, Pause, Play, Presentation, RefreshCw, RotateCcw, ShieldCheck, Sparkles,
  ThumbsDown, ThumbsUp, Volume2, Workflow, XCircle,
} from "lucide-vue-next";
import { message } from "ant-design-vue";
import { api } from "@/services/api";
import ResourceReviewDeck from "@/components/ResourceReviewDeck.vue";
import { Transformer } from "markmap-lib";
import { Markmap } from "markmap-view";
import {
  normalizeAudioReview, normalizeReviewDeck, pcm16Base64ToFloat32, resolveResourceManifest,
} from "@/services/resourceArtifacts";
import "@/assets/resource-studio.css";
import "@/assets/resource-mind-map.css";
import "@/assets/resource-layout-fix.css";
import "@/assets/resource-markmap.css";
import "@/assets/resource-feedback.css";
import "@/assets/resource-audio.css";
import "@/assets/resource-deck.css";

interface Course { id: number; name: string; mastery: number; knowledge_point_count: number }
interface Point { id: number; name: string; mastery: number; importance: number; definition: string; chapter_id: number }
interface Lesson { id: number; title: string; mastery: number; question_count: number }
interface Unit { id: number; title: string; lessons: Lesson[]; question_count: number }
interface PipelineStep { agent_name: string; status: string; summary: string; error: string | null }
interface LearningResource {
  id: number;
  resource_type: string;
  title: string;
  format: string;
  status: string;
  agent_name: string;
  content: Record<string, any>;
  citations: Array<Record<string, any>>;
  verification: Record<string, any>;
  confidence: number;
  feedback: Record<string, any>;
  usage_status: string;
  error: string | null;
}
interface Bundle {
  id: number;
  title: string;
  course_id: number;
  course_name: string;
  knowledge_point_id: number;
  knowledge_point_name: string;
  goal: string;
  status: string;
  progress: number;
  current_stage: string;
  run_id: number | null;
  profile_snapshot: Record<string, any>;
  learning_path: Array<Record<string, any>>;
  verification: Record<string, any>;
  error: string | null;
  pipeline: PipelineStep[];
  resources: LearningResource[];
  created_at: string;
}

const router = useRouter();
const courses = ref<Course[]>([]);
const points = ref<Point[]>([]);
const bundles = ref<Bundle[]>([]);
const selectedBundle = ref<Bundle | null>(null);
const selectedResourceType = ref("review_deck");
const courseId = ref<number | null>(null);
const pointId = ref<number | null>(null);
const curriculum = ref<Unit[]>([]);
const questionRoutingMode = ref("auto");
const questionTargetLessonId = ref<number | null>(null);
const questionImportMode = ref("review");
const routingExpanded = ref(false);
const pipelineExpanded = ref(false);
const importingQuestions = ref(false);
const goal = ref("针对当前薄弱点建立可理解、可练习、可迁移的完整学习闭环");
const selectedTypes = ref([
  "review_deck", "mind_map", "audio_review", "pitfall_analysis", "practice", "code_lab",
]);
const creating = ref(false);
const cancelBusy = ref(false);
const loading = ref(true);
const polling = ref<number | null>(null);
const completionOpen = ref(false);
const completionBusy = ref(false);
const completionPercent = ref(100);
const selfRating = ref(3);
const quizScore = ref<number | null>(null);
const studySession = ref<{ resourceId: number; startedAt: number; elapsedSeconds: number } | null>(null);
const studyNow = ref(Date.now());
const markmapSvg = ref<SVGSVGElement | null>(null);
const audioStatus = ref<"idle" | "loading" | "playing" | "paused" | "completed" | "error">("idle");
const audioSegmentIndex = ref(0);
const audioError = ref("");
let studyClock = 0;
let markmapInstance: Markmap | null = null;
let markmapResizeObserver: ResizeObserver | null = null;
let audioContext: AudioContext | null = null;
let audioSource: AudioBufferSourceNode | null = null;
let audioRun = 0;
const audioCache = new Map<string, { audio: string; sampleRate: number; encoding?: "pcm_s16le" | "mp3" }>();
const markmapTransformer = new Transformer();

const resourceDefinitions = [
  { key: "review_deck", label: "交互课件", icon: Presentation },
  { key: "mind_map", label: "知识导图", icon: Network },
  { key: "audio_review", label: "学习音频", icon: Headphones },
  { key: "pitfall_analysis", label: "考点纠偏", icon: CircleAlert },
  { key: "practice", label: "分层练习", icon: ListChecks },
  { key: "code_lab", label: "代码实操", icon: Braces },
  { key: "explanation", label: "课程讲解", icon: FileText, legacy: true },
  { key: "reading", label: "拓展阅读", icon: BookOpenCheck, legacy: true },
  { key: "animation", label: "交互动画（旧资源）", icon: Clapperboard, legacy: true },
];

const coreResourceTypes = new Set([
  "review_deck", "mind_map", "audio_review", "pitfall_analysis", "practice", "code_lab",
]);
const displayedResources = computed(() => {
  const resources = selectedBundle.value?.resources || [];
  const coreResources = resources.filter((item) => coreResourceTypes.has(item.resource_type));
  return coreResources.length ? coreResources : resources;
});
const currentResource = computed(() => displayedResources.value.find(
  (item) => item.resource_type === selectedResourceType.value,
) || displayedResources.value[0] || null);
const selectedPoint = computed(() => points.value.find((item) => item.id === pointId.value) || null);
const lessonOptions = computed(() => curriculum.value.flatMap((unit) => unit.lessons.map((lesson) => ({
  label: `${unit.title} / ${lesson.title} · ${lesson.question_count} 题`,
  value: lesson.id,
}))));
const routingSummary = computed(() => [
  questionRoutingMode.value === "auto" ? "Agent 自动分类" : "手动指定课时",
  questionImportMode.value === "review" ? "生成后确认入库" : "自动入库待审核",
].join(" · "));
const studySeconds = computed(() => studySession.value
  ? studySession.value.elapsedSeconds + Math.max(0, Math.floor((studyNow.value - studySession.value.startedAt) / 1000))
  : 0);
const studyDuration = computed(() => {
  const value = studySeconds.value;
  return `${String(Math.floor(value / 60)).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`;
});
const currentManifest = computed(() => currentResource.value
  ? resolveResourceManifest(currentResource.value.content, currentResource.value.resource_type, currentResource.value.format)
  : null);
const audioArtifact = computed(() => normalizeAudioReview(currentResource.value?.content || {}));
const deckSlides = computed(() => normalizeReviewDeck(currentResource.value?.content || {}));
const pipelineFinished = computed(() => selectedBundle.value
  ? !["queued", "running"].includes(selectedBundle.value.status)
  : false);
const pipelineCompletedCount = computed(() => selectedBundle.value?.pipeline.filter((step) => step.status === "completed").length || 0);

const agentLabels: Record<string, string> = {
  ProfileAnalystAgent: "画像分析",
  EvidenceRetrievalAgent: "证据检索",
  ConceptTutorAgent: "课程讲解",
  KnowledgeArchitectAgent: "知识架构",
  AssessmentDesignerAgent: "测评设计",
  ResearchGuideAgent: "拓展阅读",
  PracticeEngineerAgent: "实践工程",
  AudioLearningAgent: "音频学习",
  ReviewDeckAgent: "复习课件",
  VisualLearningAgent: "视觉教学",
  MisconceptionCoachAgent: "考点纠偏",
  SafetyVerificationAgent: "安全审核",
  LearningPathPlannerAgent: "路径规划",
  CurriculumRoutingAgent: "题目归属",
};

function typeLabel(type: string) {
  return resourceDefinitions.find((item) => item.key === type)?.label || type;
}

function pipelineStatusLabel(status: string) {
  return ({ pending: "等待上游", running: "处理中", completed: "已完成", failed: "处理失败", cancelled: "已取消" } as Record<string, string>)[status] || "处理中";
}

async function selectResource(resource: LearningResource) {
  if (currentResource.value?.id !== resource.id) await stopAudioPlayback();
  if (studySession.value && studySession.value.resourceId !== resource.id) await stopStudy(false);
  selectedResourceType.value = resource.resource_type;
  if (resource.status === "completed" && resource.usage_status === "unread") {
    resource.usage_status = "viewing";
    try { await api.post(`/learning-resources/${resource.id}/opened`); }
    catch { resource.usage_status = "unread"; }
  }
}

async function stopAudioPlayback(reset = true) {
  audioRun += 1;
  if (audioSource) {
    try { audioSource.stop(); } catch { /* The source may already have ended. */ }
    audioSource = null;
  }
  if (audioContext) {
    await audioContext.close().catch(() => undefined);
    audioContext = null;
  }
  if (reset) {
    audioStatus.value = "idle";
    audioSegmentIndex.value = 0;
    audioError.value = "";
  }
}

async function playPcmSegment(audio: string, sampleRate: number, run: number, encoding: "pcm_s16le" | "mp3" = "pcm_s16le"): Promise<void> {
  const bytes = Uint8Array.from(atob(audio), (char) => char.charCodeAt(0));
  if (!bytes.length || run !== audioRun) return;
  if (!audioContext || audioContext.sampleRate !== sampleRate) {
    if (audioContext) await audioContext.close().catch(() => undefined);
    audioContext = new AudioContext({ sampleRate });
  }
  if (audioContext.state === "suspended") await audioContext.resume();
  const buffer = encoding === "mp3"
    ? await audioContext.decodeAudioData(bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength))
    : audioContext.createBuffer(1, Math.floor(bytes.length / 2), sampleRate);
  if (encoding === "pcm_s16le") buffer.copyToChannel(pcm16Base64ToFloat32(audio), 0);
  await new Promise<void>((resolve) => {
    const source = audioContext!.createBufferSource();
    audioSource = source;
    source.buffer = buffer;
    source.connect(audioContext!.destination);
    source.onended = () => {
      if (audioSource === source) audioSource = null;
      resolve();
    };
    source.start();
  });
}

async function startAudioReview(fromIndex = 0) {
  const resource = currentResource.value;
  const artifact = audioArtifact.value;
  if (!resource || resource.resource_type !== "audio_review" || !artifact.segments.length) return;
  await stopAudioPlayback(false);
  const run = ++audioRun;
  audioError.value = "";
  try {
    for (let index = Math.max(0, fromIndex); index < artifact.segments.length; index += 1) {
      if (run !== audioRun) return;
      audioSegmentIndex.value = index;
      audioStatus.value = "loading";
      const cacheKey = `${resource.id}:${index}:${artifact.voice}`;
      let result = audioCache.get(cacheKey);
      if (!result) {
        if (!window.yantu?.synthesizeTts) throw new Error("当前运行环境不支持在线语音合成");
        result = await window.yantu.synthesizeTts({
          text: artifact.segments[index].text,
          culture: "zh-CN",
          voice: artifact.voice,
          rate: 48,
          pitch: 46,
          volume: 60,
        });
        audioCache.set(cacheKey, result);
      }
      if (run !== audioRun) return;
      audioStatus.value = "playing";
      await playPcmSegment(result.audio, result.sampleRate, run, result.encoding);
    }
    if (run === audioRun) audioStatus.value = "completed";
  } catch (caught) {
    if (run !== audioRun) return;
    audioError.value = caught instanceof Error ? caught.message : "学习音频暂时无法播放";
    audioStatus.value = "error";
  }
}

async function toggleAudioPlayback() {
  if (audioStatus.value === "playing" && audioContext) {
    await audioContext.suspend();
    audioStatus.value = "paused";
    return;
  }
  if (audioStatus.value === "paused" && audioContext) {
    await audioContext.resume();
    audioStatus.value = "playing";
    return;
  }
  if (audioStatus.value === "loading") return;
  await startAudioReview(audioStatus.value === "error" ? audioSegmentIndex.value : 0);
}

async function startStudy() {
  if (!currentResource.value || studySession.value) return;
  try {
    const result = (await api.post(`/learning-resources/${currentResource.value.id}/study/start`)).data;
    studySession.value = {
      resourceId: currentResource.value.id,
      startedAt: Date.now(),
      elapsedSeconds: result.elapsed_seconds || 0,
    };
    currentResource.value.usage_status = "viewing";
    message.success("已开始记录本次学习时间");
  } catch (caught) {
    const detail = (caught as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    message.error(detail || "学习计时未能开始");
  }
}

async function stopStudy(showMessage = true) {
  if (!studySession.value) return 0;
  const resourceId = studySession.value.resourceId;
  try {
    const result = (await api.post(`/learning-resources/${resourceId}/study/stop`)).data;
    if (showMessage) message.success(`本次有效学习 ${Math.max(1, Math.round(result.duration_seconds / 60))} 分钟`);
    return result.total_seconds || result.duration_seconds || 0;
  } finally {
    studySession.value = null;
  }
}

async function loadPoints() {
  if (!courseId.value) return;
  const [pointResponse, curriculumResponse] = await Promise.all([
    api.get<Point[]>(`/courses/${courseId.value}/knowledge-points`),
    api.get<{ units: Unit[] }>(`/courses/${courseId.value}/curriculum`),
  ]);
  points.value = pointResponse.data;
  curriculum.value = curriculumResponse.data.units;
  const savedPoint = Number(localStorage.getItem("yantu.resources.point"));
  pointId.value = points.value.some((item) => item.id === savedPoint)
    ? savedPoint
    : [...points.value].sort((left, right) => left.mastery - right.mastery || right.importance - left.importance)[0]?.id || null;
  questionTargetLessonId.value = points.value.find((item) => item.id === pointId.value)?.chapter_id || null;
}

async function loadBundles(selectId?: number) {
  bundles.value = (await api.get<Bundle[]>("/resource-bundles")).data;
  const target = selectId ? bundles.value.find((item) => item.id === selectId) : selectedBundle.value
    ? bundles.value.find((item) => item.id === selectedBundle.value?.id) : bundles.value[0];
  if (target) selectBundle(target);
}

function selectBundle(bundle: Bundle) {
  selectedBundle.value = bundle;
  pipelineExpanded.value = !["completed", "partial", "failed"].includes(bundle.status);
  localStorage.setItem("yantu.resources.bundle", String(bundle.id));
  const coreResources = bundle.resources.filter((item) => coreResourceTypes.has(item.resource_type));
  const visibleResources = coreResources.length ? coreResources : bundle.resources;
  const firstCompleted = visibleResources.find((item) => item.status === "completed");
  if (!visibleResources.some((item) => item.resource_type === selectedResourceType.value)) {
    selectedResourceType.value = firstCompleted?.resource_type || visibleResources[0]?.resource_type || "review_deck";
  }
  if (["queued", "running"].includes(bundle.status)) startPolling(bundle.id);
}

function startPolling(bundleId: number) {
  stopPolling();
  const poll = async () => {
    try {
      const response = (await api.get<Bundle>(`/resource-bundles/${bundleId}`)).data;
      selectedBundle.value = response;
      const coreResources = response.resources.filter((item) => coreResourceTypes.has(item.resource_type));
      const visibleResources = coreResources.length ? coreResources : response.resources;
      if (visibleResources.length && !visibleResources.some((item) => item.resource_type === selectedResourceType.value)) {
        selectedResourceType.value = visibleResources[0].resource_type;
      }
      if (!["queued", "running"].includes(response.status)) {
        stopPolling();
        pipelineExpanded.value = false;
        await loadBundles(bundleId);
        return;
      }
    } catch {
      stopPolling();
      return;
    }
    polling.value = window.setTimeout(poll, 950);
  };
  polling.value = window.setTimeout(poll, 0);
}

function stopPolling() {
  if (polling.value) window.clearTimeout(polling.value);
  polling.value = null;
}

function fallbackMindMapMarkdown(resource: LearningResource): string {
  const center = String(resource.content.center || resource.title || "知识点").trim();
  const lines = [`# ${center}`];
  for (const branch of Array.isArray(resource.content.branches) ? resource.content.branches : []) {
    if (!branch || typeof branch !== "object") continue;
    const label = String((branch as Record<string, unknown>).label || "分支").trim();
    if (!label) continue;
    lines.push(`## ${label}`);
    const children = (branch as Record<string, unknown>).children;
    for (const child of Array.isArray(children) ? children : []) {
      if (child && typeof child === "object") {
        const value = child as Record<string, unknown>;
        const name = String(value.label || value.name || "节点").trim();
        const description = String(value.description || "").trim();
        if (name) lines.push(`### ${name}${description ? `：${description}` : ""}`);
      } else if (String(child || "").trim()) lines.push(`### ${String(child).trim()}`);
    }
  }
  return lines.join("\n");
}

async function renderMindMap(resource: LearningResource | null) {
  markmapResizeObserver?.disconnect();
  markmapResizeObserver = null;
  if (markmapInstance) {
    markmapInstance.destroy();
    markmapInstance = null;
  }
  if (!markmapSvg.value || !resource || resource.resource_type !== "mind_map") return;
  markmapSvg.value.innerHTML = "";
  const markdown = String(resource.content.markdown || fallbackMindMapMarkdown(resource)).trim();
  if (!markdown) return;
  const transformed = markmapTransformer.transform(markdown);
  const palette = ["#3269dd", "#43a995", "#e6a84a", "#8c6bd8", "#e36b78"];
  const options = {
    autoFit: true,
    duration: 260,
    embedGlobalCSS: true,
    fitRatio: 0.88,
    initialExpandLevel: 3,
    maxInitialScale: 1.2,
    pan: true,
    scrollForPan: true,
    toggleRecursively: true,
    zoom: true,
    maxWidth: 240,
    nodeMinHeight: 18,
    paddingX: 10,
    spacingHorizontal: 70,
    spacingVertical: 9,
    color: (node: { state: { depth: number } }) => palette[Math.max(0, node.state.depth - 1) % palette.length],
  };
  markmapInstance = Markmap.create(markmapSvg.value, options, transformed.root);
  await markmapInstance.fit();
  markmapResizeObserver = new ResizeObserver(() => {
    window.requestAnimationFrame(() => void markmapInstance?.fit());
  });
  markmapResizeObserver.observe(markmapSvg.value);
}

async function fitMindMap() {
  await markmapInstance?.fit();
}

async function generate() {
  if (!courseId.value || !selectedTypes.value.length) return;
  creating.value = true;
  try {
    const response = (await api.post<Bundle>("/resource-bundles", {
      course_id: courseId.value,
      knowledge_point_id: pointId.value,
      goal: goal.value,
      resource_types: selectedTypes.value,
      question_routing_mode: questionRoutingMode.value,
      question_target_lesson_id: questionRoutingMode.value === "manual" ? questionTargetLessonId.value : null,
      question_import_mode: questionImportMode.value,
    }, { timeout: 15_000 })).data;
    selectedBundle.value = response;
    await nextTick();
    startPolling(response.id);
  } catch (caught) {
    const detail = (caught as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    message.error(detail || "资源包创建失败");
  } finally {
    creating.value = false;
  }
}

async function importGeneratedPractice() {
  if (!selectedBundle.value) return;
  importingQuestions.value = true;
  try {
    const response = (await api.post(`/resource-bundles/${selectedBundle.value.id}/practice/import`, {
      lesson_id: questionTargetLessonId.value,
    })).data;
    selectedBundle.value = response.bundle;
    message.success(`已归档 ${response.count} 道题，等待题库审核`);
  } catch (caught) {
    const detail = (caught as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    message.error(detail || "练习归档失败");
  } finally {
    importingQuestions.value = false;
  }
}

async function retry() {
  if (!selectedBundle.value) return;
  selectedBundle.value = (await api.post<Bundle>(`/resource-bundles/${selectedBundle.value.id}/retry`)).data;
  startPolling(selectedBundle.value.id);
}

async function cancelBundle() {
  if (!selectedBundle.value) return;
  cancelBusy.value = true;
  try {
    selectedBundle.value = (await api.post<Bundle>(`/resource-bundles/${selectedBundle.value.id}/cancel`)).data;
    stopPolling();
    message.info("已取消资源生成");
  } finally {
    cancelBusy.value = false;
  }
}

async function schedule() {
  if (!selectedBundle.value) return;
  const result = (await api.post(`/resource-bundles/${selectedBundle.value.id}/schedule`)).data;
  message.success(result.created ? `已将 ${result.created} 个资源任务加入备考计划` : "该资源包已经加入计划");
  await loadBundles(selectedBundle.value.id);
}

async function feedbackResource(helpful: boolean) {
  if (!currentResource.value) return;
  const result = (await api.post(`/learning-resources/${currentResource.value.id}/feedback`, {
    helpful,
    difficulty_match: helpful ? 4 : 2,
    note: helpful ? "内容与当前学习阶段匹配" : "需要调整内容粒度或难度",
  })).data;
  currentResource.value.feedback = result.feedback;
  currentResource.value.usage_status = result.usage_status;
  message.success(helpful ? "已记录有效反馈，后续资源会参考本次偏好" : "已记录调整反馈，后续资源将降低跨度");
}

async function completeResource() {
  if (!currentResource.value) return;
  completionBusy.value = true;
  try {
    if (studySession.value?.resourceId === currentResource.value.id) await stopStudy(false);
    const result = (await api.post(`/learning-resources/${currentResource.value.id}/complete`, {
      completion_percent: completionPercent.value,
      self_rating: selfRating.value,
      quiz_score: quizScore.value,
    })).data;
    currentResource.value.usage_status = "completed";
    currentResource.value.feedback = {
      ...currentResource.value.feedback,
      completion: {
        completion_percent: result.completion_percent,
        self_rating: result.self_rating,
        quiz_score: result.quiz_score,
        mastery_before: result.mastery_before,
        mastery_after: result.mastery_after,
        mastery_delta: result.mastery_delta,
        tracked_seconds: result.tracked_seconds,
        evidence_quality: result.evidence_quality,
        recorded_at: result.recorded_at,
      },
    };
    completionOpen.value = false;
    message.success(`学习记录已保存，掌握度 ${result.mastery_before}% → ${result.mastery_after}%`);
  } finally {
    completionBusy.value = false;
  }
}

function toggleType(type: string) {
  if (selectedTypes.value.includes(type)) {
    selectedTypes.value = selectedTypes.value.filter((item) => item !== type);
  } else selectedTypes.value.push(type);
}

function openCodeLab(resource: LearningResource) {
  localStorage.setItem("yantu.free-code-draft", JSON.stringify({
    language: resource.content.language || "python",
    goal: resource.content.objective || resource.title,
    stdin: resource.content.stdin || "",
    source: resource.content.starter_code || "",
  }));
  void router.push("/code-lab?mode=free");
}

watch(courseId, () => void loadPoints());
watch(courseId, (value) => { if (value) localStorage.setItem("yantu.resources.course", String(value)); });
watch(pointId, (value) => { if (value) localStorage.setItem("yantu.resources.point", String(value)); });
watch(selectedResourceType, (value) => localStorage.setItem("yantu.resources.type", value));
watch(pointId, (value) => {
  if (questionRoutingMode.value === "auto") {
    questionTargetLessonId.value = points.value.find((item) => item.id === value)?.chapter_id || null;
  }
});
watch(currentResource, (resource, previous) => {
  if (resource?.id !== previous?.id) {
    if (previous?.resource_type === "audio_review") void stopAudioPlayback();
  }
  void nextTick(() => renderMindMap(resource));
}, { immediate: true });
watch(markmapSvg, (svg) => {
  if (svg) void renderMindMap(currentResource.value);
});

onMounted(async () => {
  try {
    courses.value = (await api.get<Course[]>("/courses")).data;
    const savedCourse = Number(localStorage.getItem("yantu.resources.course"));
    courseId.value = courses.value.some((item) => item.id === savedCourse) ? savedCourse : courses.value[0]?.id || null;
    selectedResourceType.value = localStorage.getItem("yantu.resources.type") || selectedResourceType.value;
    await loadPoints();
    await loadBundles(Number(localStorage.getItem("yantu.resources.bundle")) || undefined);
  } finally {
    loading.value = false;
  }
  studyClock = window.setInterval(() => (studyNow.value = Date.now()), 1000);
});
onBeforeUnmount(() => {
  stopPolling();
  window.clearInterval(studyClock);
  void stopStudy(false);
  markmapResizeObserver?.disconnect();
  markmapInstance?.destroy();
  void stopAudioPlayback();
});
</script>

<template>
  <div class="page-stack studio-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">多智能体协同</p>
        <h1>个性化资源工坊</h1>
        <p>画像、掌握度与本地证据共同约束生成，多类型资源最终汇入一条学习路径。</p>
      </div>
      <a-button v-if="selectedBundle?.run_id" @click="router.push(`/agent-trace?run=${selectedBundle.run_id}`)">
        <Workflow :size="14" />查看执行轨迹
      </a-button>
    </header>

    <a-skeleton v-if="loading" active :paragraph="{ rows: 12 }" />
    <div v-else :class="['studio-layout', { 'is-empty': !selectedBundle }]">
      <aside class="studio-config">
        <header><Sparkles :size="16" /><div><strong>生成任务</strong><span>组合真正不同的学习方式</span></div></header>
        <label>课程</label>
        <a-select v-model:value="courseId" :options="courses.map((item) => ({ label: `${item.name} · 掌握 ${item.mastery}%`, value: item.id }))" />
        <label>优先知识点</label>
        <a-select v-model:value="pointId" show-search option-filter-prop="label" :options="points.map((item) => ({ label: `${item.name} · ${item.mastery}%`, value: item.id }))" />
        <div v-if="selectedPoint" class="target-evidence">
          <span>当前选择依据</span><strong>{{ selectedPoint.name }}</strong>
          <small>掌握 {{ selectedPoint.mastery }}% · 重要度 {{ Math.round(selectedPoint.importance * 100) }}%</small>
        </div>
        <section class="routing-settings">
          <button type="button" class="routing-settings-toggle" :aria-expanded="routingExpanded" @click="routingExpanded = !routingExpanded">
            <span><strong>题目归属</strong><small>{{ routingSummary }}</small></span>
            <ChevronDown :size="14" :class="{ expanded: routingExpanded }" />
          </button>
          <div v-if="routingExpanded" class="routing-settings-body">
            <a-radio-group v-model:value="questionRoutingMode" size="small">
              <a-radio-button value="auto">Agent 自动分类</a-radio-button>
              <a-radio-button value="manual">手动指定课时</a-radio-button>
            </a-radio-group>
            <a-select
              v-if="questionRoutingMode === 'manual'"
              v-model:value="questionTargetLessonId"
              show-search
              option-filter-prop="label"
              :options="lessonOptions"
              placeholder="选择题目要归属的课时"
            />
            <a-radio-group v-model:value="questionImportMode" size="small" class="question-import-mode">
              <a-radio-button value="review">生成后确认入库</a-radio-button>
              <a-radio-button value="auto">自动入库待审核</a-radio-button>
            </a-radio-group>
          </div>
        </section>
        <label>资源类型</label>
        <div class="resource-type-picker">
          <button v-for="item in resourceDefinitions.filter((entry) => !entry.legacy)" :key="item.key" :class="{ active: selectedTypes.includes(item.key) }" @click="toggleType(item.key)">
            <component :is="item.icon" :size="14" /><span>{{ item.label }}</span><i />
          </button>
        </div>
        <a-button type="primary" block :loading="creating" :disabled="!courseId || !selectedTypes.length" @click="generate">
          <Sparkles :size="14" />生成个性化资源包
        </a-button>
        <section class="recent-bundles">
          <p>最近生成</p>
          <button v-for="item in bundles.slice(0, 6)" :key="item.id" :class="{ active: selectedBundle?.id === item.id }" @click="selectBundle(item)">
            <span><strong>{{ item.knowledge_point_name }}</strong><small>{{ item.status === "completed" ? "已完成" : item.current_stage }}</small></span>
            <ChevronRight :size="13" />
          </button>
        </section>
      </aside>

      <main class="studio-workbench">
        <section v-if="!selectedBundle" class="studio-empty">
          <Workflow :size="30" />
          <strong>选择薄弱知识点并启动协作</strong>
          <p>六类核心资源覆盖理解、组织、听学、纠偏、练习与实操，审核 Agent 只做核验，不改写原始结果。</p>
          <div><span v-for="item in resourceDefinitions.filter((entry) => !entry.legacy)" :key="item.key"><component :is="item.icon" :size="13" />{{ item.label }}</span></div>
        </section>
        <template v-else>
          <header class="bundle-header">
            <div><span>#{{ selectedBundle.id }} · {{ selectedBundle.course_name }}</span><h2>{{ selectedBundle.title }}</h2><p>{{ selectedBundle.goal }}</p></div>
            <div class="bundle-actions">
              <a-button v-if="['queued', 'running'].includes(selectedBundle.status)" :loading="cancelBusy" @click="cancelBundle"><XCircle :size="14" />取消生成</a-button>
              <a-button v-if="['failed', 'partial'].includes(selectedBundle.status)" @click="retry"><RefreshCw :size="14" />重试生成</a-button>
              <a-button v-if="['completed', 'partial'].includes(selectedBundle.status)" type="primary" @click="schedule"><CalendarPlus :size="14" />加入学习路径</a-button>
            </div>
          </header>
          <section class="bundle-progress">
            <div><span>{{ selectedBundle.current_stage }}</span><strong>{{ selectedBundle.progress }}%</strong></div>
            <a-progress :percent="selectedBundle.progress" :show-info="false" :status="selectedBundle.status === 'failed' ? 'exception' : 'active'" />
          </section>
          <button
            v-if="pipelineFinished && !pipelineExpanded"
            type="button"
            class="pipeline-summary"
            @click="pipelineExpanded = true"
          >
            <span><CheckCircle2 :size="15" /><strong>Agent 协作已完成</strong><small>{{ pipelineCompletedCount }} 个步骤 · 点击查看详情</small></span>
            <ChevronDown :size="15" />
          </button>
          <section v-else class="agent-pipeline">
            <article v-for="(step, index) in selectedBundle.pipeline" :key="step.agent_name" :class="step.status">
              <div><CheckCircle2 v-if="step.status === 'completed'" :size="14" /><XCircle v-else-if="step.status === 'failed'" :size="14" /><span v-else>{{ index + 1 }}</span></div>
              <span><strong>{{ agentLabels[step.agent_name] || "资源处理" }}</strong><small>{{ pipelineStatusLabel(step.status) }}</small></span>
            </article>
            <button v-if="pipelineFinished" type="button" class="pipeline-collapse" title="收起协作详情" @click="pipelineExpanded = false"><ChevronDown :size="14" /></button>
          </section>

          <a-alert v-if="selectedBundle.error" type="error" show-icon :message="selectedBundle.error" />
          <template v-if="selectedBundle.resources.length">
            <nav class="resource-tabs">
              <button v-for="resource in displayedResources" :key="resource.id" :class="{ active: currentResource?.id === resource.id, failed: resource.status === 'failed' }" @click="selectResource(resource)">
                <component :is="resourceDefinitions.find((item) => item.key === resource.resource_type)?.icon || FileText" :size="14" />
                <span>{{ typeLabel(resource.resource_type) }}</span><small>{{ resource.status === "completed" ? "可学习" : "失败" }}</small>
              </button>
            </nav>
            <section v-if="currentResource" class="resource-view">
              <header>
                <div><span>{{ agentLabels[currentResource.agent_name] || "资源处理" }}</span><h3>{{ currentResource.title }}</h3></div>
                <div class="resource-head-actions">
                  <button v-if="currentResource.usage_status !== 'completed'" :class="['resource-study-timer', { active: studySession?.resourceId === currentResource.id }]" @click="studySession?.resourceId === currentResource.id ? stopStudy() : startStudy()">
                    <Pause v-if="studySession?.resourceId === currentResource.id" :size="13" /><Play v-else :size="13" />
                    <span><strong>{{ studySession?.resourceId === currentResource.id ? studyDuration : "开始学习" }}</strong><small>记录真实投入</small></span>
                  </button>
                  <div class="resource-verification"><ShieldCheck :size="14" /><span><strong>{{ currentResource.verification.assurance?.label || (currentResource.verification.status === "passed" ? "内容校验通过" : "已完成规则检查") }}</strong><small>{{ currentResource.verification.assurance?.factors?.slice(0, 2).join(" · ") || (currentResource.citations.length ? `${currentResource.citations.length} 条来源依据` : "结构与安全规则完整") }}</small></span></div>
                </div>
              </header>
              <a-result v-if="currentResource.status === 'failed'" status="error" title="该资源未生成" :sub-title="currentResource.error || '可单独重试资源包'" />
              <div v-else-if="currentResource.resource_type === 'explanation'" class="document-resource">
                <p class="resource-summary">{{ currentResource.content.summary }}</p>
                <article v-for="section in currentResource.content.sections || []" :key="section.heading"><h4>{{ section.heading }}</h4><p>{{ section.content }}</p></article>
                <div class="takeaways"><strong>关键结论</strong><span v-for="item in currentResource.content.key_takeaways || []" :key="item">{{ item }}</span></div>
              </div>
              <div v-else-if="currentResource.resource_type === 'mind_map'" class="map-resource">
                <div class="map-markmap-panel">
                  <header class="map-markmap-heading">
                    <div><strong>交互式思维导图</strong><small>结构清晰 · 层级可展开</small></div>
                    <a-button size="small" title="重新适配画布" @click="fitMindMap"><RefreshCw :size="13" />适配画布</a-button>
                  </header>
                  <div class="map-markmap-stage">
                    <svg ref="markmapSvg" class="markmap-canvas" role="img" :aria-label="`${currentResource.content.center || currentResource.title} 交互式思维导图`" />
                  </div>
                  <footer class="map-markmap-hint">点击节点折叠或展开 · 拖动画布 · 滚轮缩放</footer>
                </div>
                <div class="map-structured-panel">
                  <header class="map-structured-heading"><strong>节点详情</strong><span>{{ (currentResource.content.branches || []).length }} 个分支</span></header>
                  <div class="map-center">{{ currentResource.content.center }}</div>
                  <section><article v-for="branch in currentResource.content.branches || []" :key="branch.label"><strong>{{ branch.label }}</strong><div v-for="node in branch.children || []" :key="typeof node === 'object' ? node.label || node.name : node" class="map-node-detail"><span>{{ typeof node === 'object' ? node.label || node.name : node }}</span><small v-if="typeof node === 'object' && node.description">{{ node.description }}</small><em v-if="typeof node === 'object' && (node.review_action || node.practice_prompt)">{{ node.review_action || node.practice_prompt }}</em></div></article></section>
                </div>
              </div>
              <div v-else-if="currentResource.resource_type === 'audio_review'" class="audio-review-resource">
                <section class="audio-player-panel">
                  <div class="audio-player-identity">
                    <div class="audio-player-icon"><AudioLines :size="24" /></div>
                    <div>
                      <span>学习音频 · {{ currentManifest?.estimated_minutes || 1 }} 分钟</span>
                      <strong>{{ currentResource.content.summary || "把本节要点带到通勤与碎片时间中" }}</strong>
                    </div>
                  </div>
                  <button
                    class="audio-primary-control"
                    :class="audioStatus"
                    :disabled="!audioArtifact.segments.length"
                    :aria-label="audioStatus === 'playing' ? '暂停学习音频' : '播放学习音频'"
                    @click="toggleAudioPlayback"
                  >
                    <LoaderCircle v-if="audioStatus === 'loading'" :size="20" />
                    <Pause v-else-if="audioStatus === 'playing'" :size="20" />
                    <Play v-else :size="20" />
                  </button>
                  <div class="audio-player-status" aria-live="polite">
                    <span v-if="audioStatus === 'loading'">正在生成第 {{ audioSegmentIndex + 1 }} 段语音</span>
                    <span v-else-if="audioStatus === 'playing'">正在播放第 {{ audioSegmentIndex + 1 }} / {{ audioArtifact.segments.length }} 段</span>
                    <span v-else-if="audioStatus === 'paused'">已暂停，可从当前位置继续</span>
                    <span v-else-if="audioStatus === 'completed'">本次音频复习已播放完成</span>
                    <span v-else>按顺序播放全部讲解段落</span>
                    <i><b :style="{ transform: `scaleX(${audioArtifact.segments.length ? (audioSegmentIndex + (audioStatus === 'completed' ? 1 : 0)) / audioArtifact.segments.length : 0})` }" /></i>
                  </div>
                </section>
                <a-alert v-if="audioError" type="error" show-icon :message="audioError">
                  <template #action><a-button size="small" @click="startAudioReview(audioSegmentIndex)"><RotateCcw :size="13" />重试本段</a-button></template>
                </a-alert>
                <section class="audio-segment-list">
                  <button
                    v-for="(segment, index) in audioArtifact.segments"
                    :key="`${index}-${segment.title}`"
                    :class="{ active: index === audioSegmentIndex && ['loading', 'playing', 'paused'].includes(audioStatus), completed: audioStatus === 'completed' || index < audioSegmentIndex }"
                    @click="startAudioReview(index)"
                  >
                    <span>{{ String(index + 1).padStart(2, "0") }}</span>
                    <div><strong>{{ segment.title }}</strong><p>{{ segment.text }}</p><small v-if="segment.key_point">重点：{{ segment.key_point }}</small></div>
                    <Volume2 :size="15" />
                  </button>
                </section>
                <div v-if="audioArtifact.keyTakeaways.length" class="audio-takeaways">
                  <strong>听完应当记住</strong><span v-for="item in audioArtifact.keyTakeaways" :key="item">{{ item }}</span>
                </div>
              </div>
              <ResourceReviewDeck
                v-else-if="currentResource.resource_type === 'review_deck'"
                :slides="deckSlides"
                :subtitle="String(currentResource.content.subtitle || '')"
                :teaching-objective="String(currentResource.content.teaching_objective || '')"
              />
              <div v-else-if="currentResource.resource_type === 'practice'" class="practice-resource">
                <header class="practice-resource-header">
                  <span><strong>题目归属</strong> · {{ selectedBundle?.verification?.question_routing?.target_lesson_title || "等待 Agent 分类" }}</span>
                  <a-button
                    size="small"
                    type="primary"
                    :loading="importingQuestions"
                    :disabled="!!selectedBundle?.verification?.question_routing?.imported_count"
                    @click="importGeneratedPractice"
                  >
                    <CheckCircle2 :size="13" />{{ selectedBundle?.verification?.question_routing?.imported_count ? "已归档" : "确认归档到题库" }}
                  </a-button>
                </header>
                <article v-for="(question, index) in currentResource.content.questions || []" :key="index"><header><span>{{ question.level }}</span><strong>{{ index + 1 }}. {{ question.stem }}</strong></header><small v-if="question.skill_target" class="practice-skill-target">能力目标：{{ question.skill_target }}</small><p v-for="(option, optionIndex) in question.options || []" :key="optionIndex">{{ String.fromCharCode(65 + optionIndex) }}. {{ option }}</p><details><summary>查看提示、答案与解析</summary><p v-if="question.hint" class="practice-hint">提示：{{ question.hint }}</p><b>{{ question.answer }}</b><p>{{ question.analysis }}</p></details></article>
              </div>
              <div v-else-if="currentResource.resource_type === 'reading'" class="reading-resource">
                <article v-for="(item, index) in currentResource.content.items || []" :key="index"><span>{{ String(index + 1).padStart(2, '0') }}</span><div><strong>{{ item.title }}</strong><p>{{ item.reason }}</p><small>阅读重点：{{ item.focus }}</small><code>{{ item.search_hint }}</code></div></article>
              </div>
              <div v-else-if="currentResource.resource_type === 'pitfall_analysis'" class="pitfall-resource">
                <div class="pitfall-summary"><strong>本节先避开这些误区</strong><p>{{ currentResource.content.summary }}</p></div>
                <article v-for="(item, index) in currentResource.content.items || []" :key="index" class="pitfall-card">
                  <header><span>{{ String(index + 1).padStart(2, '0') }}</span><strong>{{ item.misconception }}</strong></header>
                  <div class="pitfall-grid"><section><small>为什么错</small><p>{{ item.why_wrong }}</p></section><section><small>反例 / 边界</small><p>{{ item.counterexample }}</p></section><section><small>正确规则</small><p>{{ item.correct_rule }}</p></section><section><small>自测</small><p>{{ item.self_check }}</p></section></div>
                </article>
                <div v-if="currentResource.content.transfer_question" class="pitfall-transfer"><CircleAlert :size="14" /><span><small>迁移检查</small><strong>{{ currentResource.content.transfer_question }}</strong></span></div>
              </div>
              <div v-else-if="currentResource.resource_type === 'code_lab'" class="code-resource">
                <header><div><strong>{{ currentResource.content.objective }}</strong><span>{{ currentResource.content.language }}</span></div><a-button type="primary" @click="openCodeLab(currentResource)"><Braces :size="14" />送入代码实验室</a-button></header>
                <pre>{{ currentResource.content.starter_code }}</pre>
                <section><strong>边界测试</strong><span v-for="(test, index) in currentResource.content.tests || []" :key="index">输入 {{ test.input }} → 预期 {{ test.expected }}</span></section>
              </div>
              <footer class="resource-evidence">
                <ShieldCheck :size="14" /><span><strong>证据边界</strong><small>{{ currentResource.citations.length }} 条本地证据 · 生成内容仅写入资源包，不自动改写题库或知识库</small></span>
                <div v-if="!currentResource.feedback?.submitted_at" class="resource-feedback">
                  <button title="这份资源有帮助" @click="feedbackResource(true)"><ThumbsUp :size="12" />有帮助</button>
                  <button title="需要调整资源" @click="feedbackResource(false)"><ThumbsDown :size="12" />需调整</button>
                </div>
                <div v-else class="feedback-recorded"><CheckCircle2 :size="12" />反馈已进入画像证据</div>
                <button v-if="currentResource.usage_status !== 'completed'" class="resource-complete-button" @click="completionOpen = true"><BookOpenCheck :size="12" />完成学习</button>
                <div v-else class="resource-mastery-change"><CheckCircle2 :size="12" /><span>已完成<small v-if="currentResource.feedback?.completion">掌握度 {{ currentResource.feedback.completion.mastery_before }}% → {{ currentResource.feedback.completion.mastery_after }}%</small></span></div>
              </footer>
            </section>
          </template>
          <section v-else class="generating-state"><Sparkles :size="24" /><strong>专业 Agent 正在并行生成</strong><span>资源完成后会立即出现在这里，不需要停留在当前页面。</span></section>
        </template>
      </main>
    </div>
    <a-modal v-model:open="completionOpen" title="完成学习评估" ok-text="保存学习记录" :confirm-loading="completionBusy" @ok="completeResource">
      <a-form layout="vertical">
        <a-form-item label="完成比例">
          <a-slider v-model:value="completionPercent" :min="10" :max="100" :step="10" />
        </a-form-item>
        <a-form-item label="理解程度自评">
          <a-rate v-model:value="selfRating" />
        </a-form-item>
        <a-form-item label="随堂测评成绩（可选）">
          <a-input-number v-model:value="quizScore" :min="0" :max="100" placeholder="0–100" style="width:100%" />
        </a-form-item>
        <a-alert v-if="studySession?.resourceId === currentResource?.id" type="success" show-icon :message="`本次已记录 ${studyDuration} 有效学习时间`" />
        <a-alert type="info" show-icon message="掌握度由确定性规则计算" description="完成学习只产生小幅更新；填写客观测评成绩后，系统才会提高评估置信度。" />
      </a-form>
    </a-modal>
  </div>
</template>

<style scoped>
/* Keep long audio introductions inside their column, including in narrow workbenches. */
.audio-review-resource .audio-player-panel {
  grid-template-columns: minmax(0, 1fr) 44px;
  align-items: center;
}
.audio-player-identity > div:last-child { min-width: 0; }
.audio-player-identity strong {
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.6;
}
.audio-player-panel > .audio-primary-control { flex: none; justify-self: end; }
.audio-player-panel > .audio-player-status { grid-column: 1 / -1; }
.audio-player-status > span { white-space: normal; overflow-wrap: anywhere; line-height: 1.5; }

/* The resource body fills the viewport; its individual questions must not stretch. */
.practice-resource {
  display: grid;
  align-content: start;
  grid-auto-rows: max-content;
  gap: 0;
}
.practice-resource > .practice-resource-header {
  min-height: 0;
  height: auto;
  padding: 12px;
  margin-bottom: 4px;
  flex-wrap: wrap;
}
.practice-resource > .practice-resource-header > span { min-width: 0; overflow-wrap: anywhere; }
.practice-resource > article {
  min-height: 0;
  height: auto;
  padding-block: 16px;
}
.practice-resource > article:last-child { border-bottom: 0; }
.practice-resource article header > strong { min-width: 0; overflow-wrap: anywhere; }
.practice-resource article header > span { flex: none; }
.practice-resource article > p,
.practice-resource article details { overflow-wrap: anywhere; }
</style>
