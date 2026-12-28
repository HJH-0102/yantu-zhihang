<script setup lang="ts">
import { nextTick, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { Bot, MessageSquareText, Quote, RefreshCw, Send, ShieldCheck, Sparkles } from "lucide-vue-next";
import { api } from "@/services/api";
import "@/assets/profile-dialogue.css";

interface Dimension {
  key: string;
  value: { label: string; score: number; trend: number };
  confidence: number;
  updated_at: string;
  evidence_count: number;
}
interface Evidence {
  id: number;
  source_type: string;
  source_id: string | null;
  description: string;
  weight: number;
  created_at: string;
}
interface ProfileUpdate {
  key: string;
  label: string;
  old_score: number;
  new_score: number;
  confidence: number;
  evidence_quote: string;
}
interface DialogueMessage {
  role: "user" | "assistant";
  content: string;
  metadata?: {
    updates?: ProfileUpdate[];
    next_question?: string;
    provider?: string;
    model?: string;
    diagnosis?: {
      status: string;
      focus_label: string;
      hypothesis: string;
      evidence_gap: string;
      next_action: string;
      action_route: string;
      action_label: string;
    };
  };
  pending?: boolean;
}
interface EvidenceEvent {
  id: number;
  source_type: string;
  summary: string;
  confidence: number;
  occurred_at: string;
}

const dimensions = ref<Dimension[]>([]);
const router = useRouter();
const loading = ref(true);
const error = ref("");
const evidenceOpen = ref(false);
const selected = ref<Dimension | null>(null);
const evidences = ref<Evidence[]>([]);
const messages = ref<DialogueMessage[]>([]);
const sessionId = ref<number | null>(null);
const prompt = ref("");
const sending = ref(false);
const chatScroll = ref<HTMLElement | null>(null);
const evidenceEvents = ref<EvidenceEvent[]>([]);
const reflection = ref<{ suggested_actions: string[]; reason: string } | null>(null);
const reflectionBusy = ref(false);
// Backend timestamps are UTC values stored by SQLite without an offset. Resolve
// the host timezone once when the page starts, then format them consistently.
const systemTimeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Shanghai";

function formatSystemTime(value: string): string {
  const raw = String(value || "");
  if (!raw) return "--";
  const hasOffset = /(?:Z|[+-]\d{2}:?\d{2})$/.test(raw);
  const date = new Date(hasOffset ? raw : `${raw}Z`);
  if (Number.isNaN(date.getTime())) return "--";
  return new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "short",
    timeStyle: "medium",
    timeZone: systemTimeZone,
  }).format(date);
}

const starters = [
  "我每天能稳定学习 4 小时，但连续看长讲义容易走神。",
  "我更喜欢先看图解和例子，再自己动手写代码。",
  "最近做操作系统题时，经常混淆进程同步的边界条件。",
];

function confidenceLabel(item: Dimension): string {
  if (item.evidence_count >= 5 && item.confidence >= .75) return "证据充分";
  if (item.evidence_count >= 2 && item.confidence >= .5) return "有一定依据";
  return "待补充证据";
}

async function loadDimensions(): Promise<void> {
  dimensions.value = (await api.get<Dimension[]>("/profile/dimensions")).data;
}

async function loadEvidenceEvents(): Promise<void> {
  const response = await api.get<{ evidence_events: EvidenceEvent[] }>("/profile/memory");
  evidenceEvents.value = response.data.evidence_events || [];
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    const [dimensionResponse, conversationResponse, memoryResponse] = await Promise.all([
      api.get<Dimension[]>("/profile/dimensions"),
      api.get<{ session_id: number | null; messages: DialogueMessage[] }>("/profile/conversation"),
      api.get<{ evidence_events: EvidenceEvent[] }>("/profile/memory"),
    ]);
    dimensions.value = dimensionResponse.data;
    sessionId.value = conversationResponse.data.session_id;
    messages.value = conversationResponse.data.messages.map((item) => ({
      role: item.role,
      content: item.content,
      metadata: item.metadata,
    }));
    evidenceEvents.value = memoryResponse.data.evidence_events || [];
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "画像加载失败";
  } finally {
    loading.value = false;
  }
}

async function runReflection(): Promise<void> {
  if (reflectionBusy.value) return;
  reflectionBusy.value = true;
  try {
    const response = (await api.post<{ status: string; suggested_actions?: string[]; reason?: string }>("/profile/reflections/run")).data;
    reflection.value = response.status === "proposed"
      ? { suggested_actions: response.suggested_actions || [], reason: response.reason || "" }
      : null;
  } finally {
    reflectionBusy.value = false;
  }
}

async function showEvidence(item: Dimension): Promise<void> {
  selected.value = item;
  evidenceOpen.value = true;
  evidences.value = (await api.get<Evidence[]>(`/profile/dimensions/${item.key}/evidence`)).data;
}

async function recalculate(): Promise<void> {
  await Promise.all([loadDimensions(), loadEvidenceEvents()]);
}

async function send(value = prompt.value): Promise<void> {
  const text = value.trim();
  if (!text || sending.value) return;
  messages.value.push({ role: "user", content: text });
  messages.value.push({ role: "assistant", content: "正在核对原话并更新画像证据…", pending: true });
  prompt.value = "";
  sending.value = true;
  await nextTick();
  chatScroll.value?.scrollTo({ top: chatScroll.value.scrollHeight, behavior: "smooth" });
  try {
    const response = (await api.post("/profile/conversation", {
      message: text,
      session_id: sessionId.value,
    }, { timeout: 40_000 })).data;
    sessionId.value = response.session_id;
    messages.value.pop();
    messages.value.push({
      role: "assistant",
      content: response.reply,
      metadata: {
        updates: response.updates,
        next_question: response.next_question,
        diagnosis: response.diagnosis,
        provider: response.provider,
        model: response.model,
      },
    });
    await Promise.all([loadDimensions(), loadEvidenceEvents()]);
  } catch (caught) {
    messages.value.pop();
    const detail = (caught as { response?: { data?: { detail?: string } } }).response?.data?.detail;
    messages.value.push({ role: "assistant", content: detail || "画像访谈暂未完成，请保留本轮回答后重试。" });
  } finally {
    sending.value = false;
    await nextTick();
    chatScroll.value?.scrollTo({ top: chatScroll.value.scrollHeight, behavior: "smooth" });
  }
}

function openDiagnosis(route: string) {
  void router.push(route);
}

function startNewConversation() {
  sessionId.value = null;
  messages.value = [];
  prompt.value = "";
}

onMounted(() => void load());
</script>

<template>
  <div class="page-stack profile-page" data-testid="page-profile">
    <header class="page-heading">
      <div>
        <h1>数字分身</h1>
        <p>按需记录学习状态即可；练习、任务和复盘会持续帮助系统校准画像。</p>
      </div>
      <a-button @click="recalculate"><RefreshCw :size="14" />刷新画像</a-button>
    </header>

    <a-alert v-if="error" type="error" show-icon :message="error">
      <template #action><a-button size="small" @click="load">重试</a-button></template>
    </a-alert>
    <a-skeleton v-if="loading" active :paragraph="{ rows: 10 }" />
    <div v-else class="profile-workspace">
      <section class="profile-dimensions-panel">
        <header>
          <div><strong>{{ dimensions.length }} 维画像</strong><span>每个结论均可查看证据</span></div>
          <span class="profile-live"><i />随学更新</span>
        </header>
        <div v-if="dimensions.length" class="dimension-grid">
          <article v-for="item in dimensions" :key="item.key">
            <div class="dimension-title">
              <span>{{ item.value.label }}</span>
              <small :class="{ down: item.value.trend < 0 }">
                {{ item.value.trend > 0 ? "+" : "" }}{{ item.value.trend || 0 }}
              </small>
            </div>
            <strong>{{ item.value.score }}</strong>
            <a-progress :percent="item.value.score" :show-info="false" />
            <p>{{ confidenceLabel(item) }} · {{ item.evidence_count }} 条证据</p>
            <button @click="showEvidence(item)">查看证据链</button>
          </article>
        </div>
        <a-empty v-else description="还没有画像证据" />
        <div class="profile-memory-strip">
          <header><div><strong>近期学习证据</strong><span>最近 {{ evidenceEvents.length }} 条 · 按时间倒序</span></div><a-button size="small" :loading="reflectionBusy" @click="runReflection"><Sparkles :size="13" />生成反思建议</a-button></header>
          <div v-if="evidenceEvents.length" class="profile-memory-events">
            <article v-for="event in [...evidenceEvents].reverse()" :key="event.id"><strong>{{ event.summary }}</strong><small>{{ event.source_type }} · {{ formatSystemTime(event.occurred_at) }}</small></article>
          </div>
          <a-empty v-else description="完成一次练习、任务或画像对话后生成记录" />
          <div v-if="reflection" class="profile-reflection"><strong>反思建议</strong><p>{{ reflection.reason }}</p><ul><li v-for="action in reflection.suggested_actions" :key="action">{{ action }}</li></ul></div>
        </div>
      </section>

      <aside class="profile-dialogue-panel">
        <header>
          <div><Bot :size="17" /><span><strong>画像访谈 Agent</strong><small>基于对话增量更新</small></span></div>
          <button type="button" title="开始新一轮访谈" aria-label="开始新一轮访谈" @click="startNewConversation"><RefreshCw :size="14" /></button>
        </header>
        <div class="profile-guard"><ShieldCheck :size="14" /><span><strong>按需记录 · 直接证据规则</strong><small>不要求每次学习都经过这里；只有能对应原话或学习行为的结论才会写入画像</small></span></div>
        <div ref="chatScroll" class="profile-chat">
          <article v-if="!messages.length" class="profile-welcome">
            <MessageSquareText :size="22" />
            <strong>从学习体验开始</strong>
            <p>说说你最近学什么、哪里容易卡住，以及更习惯怎样理解新知识。</p>
          </article>
          <article v-for="(message, index) in messages" :key="index" :class="['profile-message', message.role, { pending: message.pending }]">
            <div>{{ message.role === "assistant" ? "AI" : "我" }}</div>
            <section>
              <p>{{ message.content }}</p>
              <div v-if="message.metadata?.updates?.length" class="profile-updates">
                <article v-for="update in message.metadata.updates" :key="`${index}-${update.key}`">
                  <header><strong>{{ update.label }}</strong><span>{{ update.old_score }} → {{ update.new_score }}</span></header>
                  <p><Quote :size="11" />{{ update.evidence_quote }}</p>
                </article>
              </div>
              <div v-if="message.metadata?.diagnosis" class="profile-diagnosis" :class="message.metadata.diagnosis.status">
                <header><strong>本轮诊断 · {{ message.metadata.diagnosis.focus_label }}</strong><span>{{ message.metadata.diagnosis.status === "actionable" ? "可执行" : message.metadata.diagnosis.status === "stable" ? "保持观察" : "需要证据" }}</span></header>
                <p>{{ message.metadata.diagnosis.hypothesis }}</p>
                <small>证据缺口：{{ message.metadata.diagnosis.evidence_gap }}</small>
                <footer><span>下一步：{{ message.metadata.diagnosis.next_action }}</span><a-button size="small" type="primary" @click="openDiagnosis(message.metadata.diagnosis.action_route)">{{ message.metadata.diagnosis.action_label }}</a-button></footer>
              </div>
              <button v-if="message.metadata?.next_question" class="next-question" @click="prompt = message.metadata.next_question || ''">
                <Sparkles :size="12" />{{ message.metadata.next_question }}
              </button>
            </section>
          </article>
        </div>
        <div v-if="!messages.length" class="profile-starters">
          <button v-for="item in starters" :key="item" @click="send(item)">{{ item }}</button>
        </div>
        <footer>
          <textarea v-model="prompt" placeholder="描述学习目标、习惯、困难或最近表现…" @keydown.ctrl.enter.prevent="send()" />
          <button type="button" title="发送" aria-label="发送访谈消息" :disabled="sending || !prompt.trim()" @click="send()"><Send :size="15" /></button>
        </footer>
      </aside>
    </div>

    <a-drawer v-model:open="evidenceOpen" :title="`${selected?.value.label ?? ''} · 证据链`" width="440">
      <a-descriptions v-if="selected" bordered :column="1" size="small">
        <a-descriptions-item label="当前值">{{ selected.value.score }}</a-descriptions-item>
        <a-descriptions-item label="可信度结果">{{ confidenceLabel(selected) }}</a-descriptions-item>
        <a-descriptions-item label="判断依据">{{ selected.evidence_count }} 条直接或行为证据</a-descriptions-item>
        <a-descriptions-item label="更新时间">{{ formatSystemTime(selected.updated_at) }}</a-descriptions-item>
      </a-descriptions>
      <a-timeline style="margin-top:24px">
        <a-timeline-item v-for="item in evidences" :key="item.id">
          <strong>{{ item.source_type === "conversation" ? "对话原话" : item.source_type }}</strong>
          <p>{{ item.description }}</p>
          <small>证据权重 {{ Math.round(item.weight * 100) }}% · {{ formatSystemTime(item.created_at) }}</small>
        </a-timeline-item>
      </a-timeline>
    </a-drawer>
  </div>
</template>

<style scoped>
.profile-page {
  width: 100%;
  max-width: none;
  height: calc(100dvh - var(--topbar-height) - var(--statusbar-height) - var(--page-context-height) - var(--page-context-gap) - var(--content-bottom-gap));
  min-height: 0;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.profile-page > .page-heading { flex: none; min-height: 0; }
.profile-page > .page-heading p { margin-bottom: 0; }
.profile-page > .profile-workspace {
  flex: 1;
  height: auto;
  min-height: 0;
  align-items: stretch;
  grid-template-columns: minmax(0, 1fr) clamp(350px, 25%, 460px);
  gap: 16px;
}
.profile-page .profile-dimensions-panel {
  height: 100%;
  min-height: 0;
  display: grid;
  grid-template-rows: 48px minmax(0, 1.6fr) minmax(180px, 1fr);
}
.profile-page .profile-dimensions-panel .dimension-grid {
  grid-template-columns: repeat(3, minmax(0, 1fr));
  align-content: stretch;
  grid-auto-rows: minmax(max-content, 1fr);
  overflow: auto;
  scrollbar-gutter: auto;
}
.profile-page .profile-dimensions-panel .dimension-grid article:nth-child(n) { border-right: 1px solid var(--line-soft); }
.profile-page .profile-dimensions-panel .dimension-grid article:nth-child(3n) { border-right: 0; }
.profile-page .profile-dimensions-panel .dimension-grid article { padding: 16px; min-width: 0; }
.profile-page .profile-dimensions-panel > header strong { font-size: var(--type-body); }
.profile-page .profile-dimensions-panel > header span { font-size: var(--type-caption); }
.profile-page .dimension-title > span { font-size: var(--type-body-sm); }
.profile-page .dimension-title small { font-size: var(--type-caption); }
.profile-page .profile-dimensions-panel .dimension-grid article > strong { font-size: var(--type-display); }
.profile-page .dimension-grid article > p { font-size: var(--type-body-sm); }
.profile-page .dimension-grid article > button { font-size: var(--type-body-sm); }
.profile-page .profile-memory-strip { min-height: 0; display: flex; flex-direction: column; overflow: auto; padding: 16px; }
.profile-memory-strip > header { flex: none; flex-wrap: wrap; }
.profile-page .profile-memory-events { min-height: 0; overflow: auto; align-content: start; }
.profile-page .profile-memory-events article { align-items: start; flex-direction: column; gap: 6px; padding: 12px; }
.profile-memory-events strong { font-size: var(--type-body-sm); line-height: 1.5; overflow-wrap: anywhere; }
.profile-memory-events small { white-space: normal; line-height: 1.4; }
.profile-reflection { flex: none; }
.profile-page .profile-dialogue-panel { height: 100%; min-height: 0; position: static; }
.profile-chat { scrollbar-gutter: stable; }
.profile-page .profile-welcome { height: auto; min-height: 0; padding: 32px 12px; align-items: flex-start; text-align: left; }
.profile-welcome p { max-width: 32ch; }
.profile-guard small { line-height: 1.6; }
@media (max-width: 1250px) {
  .profile-page > .profile-workspace { grid-template-columns: minmax(0, 1fr) 340px; }
  .profile-page .profile-dimensions-panel .dimension-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .profile-page .profile-dimensions-panel .dimension-grid article:nth-child(n) { border-right: 1px solid var(--line-soft); }
  .profile-page .profile-dimensions-panel .dimension-grid article:nth-child(2n) { border-right: 0; }
}
@media (max-width: 980px), (max-height: 760px) {
  .profile-page { height: auto; overflow: visible; }
  .profile-page > .profile-workspace { height: auto; min-height: 0; grid-template-columns: minmax(0, 1fr); }
  .profile-page .profile-dimensions-panel { height: auto; max-height: none; grid-template-rows: 48px auto auto; }
  .profile-page .profile-dimensions-panel .dimension-grid { max-height: 660px; }
  .profile-page .profile-memory-strip { max-height: 420px; }
  .profile-page .profile-dialogue-panel { height: 560px; }
}
</style>
