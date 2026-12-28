<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Bot, ChevronDown, LoaderCircle, Maximize2, Play, RotateCcw, Scissors, Send, Square, X } from "lucide-vue-next";
import { hasRenderableAssistantContent, renderAssistantMarkdown } from "@/utils/assistantMarkdown";
import { useAssistantStore } from "@/stores/assistant";
import { useDashboardStore } from "@/stores/dashboard";
import { useSystemStore } from "@/stores/system";
import { useScreenCapture } from "@/composables/useScreenCapture";

const props = defineProps<{ mode: "floating" | "assistant" }>();
const system = useSystemStore();
const dashboard = useDashboardStore();
const assistant = useAssistantStore();
const prompt = ref("");
const conversationListOpen = ref(false);
const orbTimerActive = ref(false);
const { screenshot, capturing, captureError, previewOpen, contextualizing, understanding, captureScreen, clearScreenshot, screenshotPrompt } = useScreenCapture();
const messagesContainer = ref<HTMLElement | null>(null);
const now = ref(Date.now());
let clockTimer = 0;
type OrbDrag = {
  pointerId: number;
  startScreenX: number;
  startScreenY: number;
  latestScreenX: number;
  latestScreenY: number;
  origin: { x: number; y: number } | null;
  moved: boolean;
};
let orbDrag: OrbDrag | null = null;
let orbMoveFrame = 0;
let windowDragStart: { x: number; y: number } | null = null;
let removeTimerListener: (() => void) | undefined;
let removeAssistantOpenedListener: (() => void) | undefined;
const promptInput = ref<HTMLTextAreaElement | null>(null);

const timer = computed(() => dashboard.data?.active_timer || null);
const isOrbRunning = computed(() => Boolean(timer.value) || orbTimerActive.value);
const clock = computed(() => {
  const seconds = (timer.value?.elapsed_seconds || 0) + (timer.value ? Math.max(0, Math.floor((now.value - dashboard.loadedAt) / 1000)) : 0);
  return `${String(Math.floor(seconds / 3600)).padStart(2, "0")}:${String(Math.floor(seconds % 3600 / 60)).padStart(2, "0")}:${String(seconds % 60).padStart(2, "0")}`;
});
const taskLabel = computed(() => timer.value?.task_title || "尚未开始计时");
function showCompanionMessage(message: { role: string; content: string; streaming?: boolean; error?: string }): boolean {
  return message.role === "user" || hasRenderableAssistantContent(message.content, message.streaming, message.error);
}

async function refresh(): Promise<void> {
  await dashboard.load();
}
async function toggleTimer(): Promise<void> {
  if (timer.value) await dashboard.stopTimer();
  else await dashboard.startTimer();
}
async function send(): Promise<void> {
  const text = prompt.value.trim();
  if (!text || assistant.sending || contextualizing.value) return;
  const withScreenshot = Boolean(screenshot.value);
  const imagePreview = screenshot.value?.preview;
  prompt.value = "";
  const sent = await assistant.sendMessage({
    message: text,
    displayMessage: text,
    imagePreview,
    responseMode: "text",
    contextId: "desktop-companion",
    pageContext: `桌面专注状态：${taskLabel.value}，计时 ${clock.value}`,
    prepareMessage: withScreenshot ? () => screenshotPrompt(text) : undefined,
    preparingText: withScreenshot ? "正在理解截图并整理问题上下文…" : undefined,
  });
  if (sent && withScreenshot) clearScreenshot();
}
function handleKeydown(event: KeyboardEvent): void {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  void send();
}
function handleAttachmentKeydown(event: KeyboardEvent): void {
  const target = event.target as HTMLElement | null;
  if (target?.tagName === "TEXTAREA") return;
  if (screenshot.value && (event.key === "Delete" || event.key === "Backspace")) {
    event.preventDefault();
    clearScreenshot();
  }
}
function openAssistant(): void { void window.yantu?.openFloatingAssistant(); }
async function startOrbDrag(event: PointerEvent): Promise<void> {
  if (event.button !== 0 || !window.yantu) return;
  const target = event.currentTarget as HTMLElement;
  target.setPointerCapture(event.pointerId);
  const state: OrbDrag = {
    pointerId: event.pointerId,
    startScreenX: event.screenX,
    startScreenY: event.screenY,
    latestScreenX: event.screenX,
    latestScreenY: event.screenY,
    origin: null,
    moved: false,
  };
  orbDrag = state;
  const origin = await window.yantu.getFloatingPosition();
  if (orbDrag === state) {
    state.origin = origin;
    scheduleOrbMove();
  }
}
function scheduleOrbMove(): void {
  if (orbMoveFrame || !orbDrag?.origin || !orbDrag.moved || !window.yantu) return;
  orbMoveFrame = window.requestAnimationFrame(() => {
    orbMoveFrame = 0;
    const state = orbDrag;
    if (!state?.origin || !state.moved) return;
    void window.yantu?.moveFloating({
      x: state.origin.x + state.latestScreenX - state.startScreenX,
      y: state.origin.y + state.latestScreenY - state.startScreenY,
    });
  });
}
function moveOrbDrag(event: PointerEvent): void {
  const state = orbDrag;
  if (!state || state.pointerId !== event.pointerId) return;
  state.latestScreenX = event.screenX;
  state.latestScreenY = event.screenY;
  if (Math.abs(state.latestScreenX - state.startScreenX) + Math.abs(state.latestScreenY - state.startScreenY) > 3) state.moved = true;
  scheduleOrbMove();
}
function endOrbDrag(event: PointerEvent): void {
  const state = orbDrag;
  if (!state || state.pointerId !== event.pointerId) return;
  const target = event.currentTarget as HTMLElement;
  if (target.hasPointerCapture(event.pointerId)) target.releasePointerCapture(event.pointerId);
  moveOrbDrag(event);
  if (orbMoveFrame) {
    window.cancelAnimationFrame(orbMoveFrame);
    orbMoveFrame = 0;
  }
  if (state.moved && state.origin) {
    void window.yantu?.moveFloating({
      x: state.origin.x + state.latestScreenX - state.startScreenX,
      y: state.origin.y + state.latestScreenY - state.startScreenY,
    });
  }
  orbDrag = null;
  if (!state.moved) openAssistant();
}
function startWindowDrag(event: MouseEvent): void {
  if (event.button !== 0) return;
  windowDragStart = { x: event.screenX, y: event.screenY };
  event.preventDefault();
}
function moveWindowDrag(event: MouseEvent): void {
  if (!windowDragStart || !window.yantu) return;
  const offset = { x: event.screenX - windowDragStart.x, y: event.screenY - windowDragStart.y };
  if (!offset.x && !offset.y) return;
  windowDragStart = { x: event.screenX, y: event.screenY };
  void window.yantu.moveFloatingBy(offset);
}
function endWindowDrag(): void { windowDragStart = null; }
function openFullAssistant(): void {
  if (assistant.sessionId !== null) {
    const payload = { type: "assistant-open-session", sessionId: assistant.sessionId };
    window.localStorage.setItem("yantu:assistant-open-session", JSON.stringify(payload));
    const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("yantu-assistant");
    channel?.postMessage(payload);
    channel?.close();
  }
  void window.yantu?.showAssistantPage();
}
function closeAssistant(): void { void window.yantu?.hideFloatingAssistant(); }
async function scrollToLatestMessage(): Promise<void> {
  await nextTick();
  const container = messagesContainer.value;
  if (container) container.scrollTop = container.scrollHeight;
}

watch(
  () => assistant.messages.map((message) => `${message.content.length}:${message.streaming ? 1 : 0}`).join("|"),
  () => void scrollToLatestMessage(),
);
// Only the compact orb owns its native window size. The expanded assistant is
// a separate renderer and must never resize the hidden orb in the background.
watch(timer, (value) => {
  if (props.mode === "floating") {
    orbTimerActive.value = Boolean(value);
    void window.yantu?.setFloatingTimer(orbTimerActive.value);
  }
}, { immediate: true });

onMounted(async () => {
  if (props.mode === "floating") {
    removeTimerListener = window.yantu?.onFloatingTimerState((value) => { orbTimerActive.value = value.active; });
    const initialState = await window.yantu?.getFloatingTimerState();
    orbTimerActive.value = Boolean(initialState?.active);
  }
  if (props.mode === "assistant") {
    removeAssistantOpenedListener = window.yantu?.onAssistantOpened(() => {
      assistant.startNewConversation();
      conversationListOpen.value = false;
      prompt.value = "";
      void assistant.refreshConversations();
      void nextTick(() => promptInput.value?.focus());
    });
  }
  window.addEventListener("keydown", handleAttachmentKeydown);
  window.addEventListener("mousemove", moveWindowDrag);
  window.addEventListener("mouseup", endWindowDrag);
  await system.initialize();
  if (props.mode === "assistant") {
    assistant.startNewConversation();
    await assistant.refreshConversations();
    await nextTick();
    promptInput.value?.focus();
  }
  await refresh();
  await scrollToLatestMessage();
  clockTimer = window.setInterval(() => { now.value = Date.now(); }, 1000);
});
onBeforeUnmount(() => {
  removeTimerListener?.();
  removeAssistantOpenedListener?.();
  window.removeEventListener("keydown", handleAttachmentKeydown);
  window.removeEventListener("mousemove", moveWindowDrag);
  window.removeEventListener("mouseup", endWindowDrag);
  window.clearInterval(clockTimer);
});
</script>

<template>
  <button v-if="props.mode === 'floating'" type="button" class="focus-orb" :class="{ running: isOrbRunning }" :title="timer ? `正在计时：${taskLabel}` : '展开研途助手'" :aria-label="timer ? `正在计时：${taskLabel}，点击展开研途助手` : '展开研途助手'" @pointerdown="startOrbDrag" @pointermove="moveOrbDrag" @pointerup="endOrbDrag" @pointercancel="endOrbDrag">
    <i /><Bot :size="24" /><span v-if="isOrbRunning"><strong>{{ clock }}</strong><small>{{ taskLabel }}</small></span>
  </button>

  <main v-else class="desktop-assistant">
    <header class="desktop-assistant-dragbar" title="按住此处拖动悬浮助手" @mousedown="startWindowDrag">
      <div><Bot :size="18" /><strong>研途助手</strong></div>
      <div><button type="button" title="切换历史对话" aria-label="切换历史对话" @click.stop="conversationListOpen = !conversationListOpen"><ChevronDown :size="15" :class="{ rotated: conversationListOpen }" /></button><button type="button" title="打开完整助手" aria-label="打开完整助手" @click="openFullAssistant"><Maximize2 :size="16" /></button><button type="button" title="收起助手" aria-label="收起助手" @click="closeAssistant"><X :size="16" /></button></div>
    </header>
    <div v-if="conversationListOpen" class="companion-conversations" aria-label="历史对话">
      <button v-for="item in assistant.conversations" :key="item.id" type="button" :class="{ active: item.id === assistant.sessionId }" :disabled="assistant.sending" @click="assistant.selectConversation(item.id); conversationListOpen = false">
        <strong>{{ item.title }}</strong><small>{{ new Date(item.updated_at).toLocaleDateString() }}</small>
      </button>
      <span v-if="!assistant.conversations.length">暂无历史对话</span>
    </div>
    <section class="companion-focus" :class="{ running: !!timer }">
      <div><span>{{ timer ? "正在专注" : "专注计时" }}</span><strong>{{ clock }}</strong><small>{{ taskLabel }}</small></div>
      <button type="button" :title="timer ? '结束计时' : '开始计时'" :aria-label="timer ? '结束计时' : '开始计时'" :disabled="dashboard.timerBusy" @click="toggleTimer">
        <Square v-if="timer" :size="16" /><Play v-else :size="16" />
      </button>
    </section>
    <section ref="messagesContainer" class="companion-messages">
      <template v-for="(message, index) in assistant.messages.slice(-4)" :key="message.id || index">
      <article v-if="showCompanionMessage(message)" :class="message.role">
        <img v-if="message.role === 'user' && message.imagePreview" class="companion-message-image" :src="message.imagePreview" alt="随问题发送的屏幕截图" />
        <div v-if="message.streaming && !message.content" class="companion-thinking" role="status" aria-live="polite"><LoaderCircle :size="14" />{{ message.statusText || "正在思考…" }}</div>
        <div v-else-if="message.content.trim()" v-html="renderAssistantMarkdown(message.content)" />
        <div v-if="message.error" class="companion-error" role="alert"><span>{{ message.error }}</span><button v-if="message.retryable" type="button" :disabled="assistant.sending" @click="assistant.retryMessage(message.clientId)"><RotateCcw :size="13" />重试</button></div>
        <div v-if="message.role === 'assistant' && message.learning_loop && !message.streaming" class="companion-learning-loop">
          <span><strong>{{ message.learning_loop.knowledge_point }}</strong><small>掌握度 {{ message.learning_loop.mastery_percent }}% · {{ message.learning_loop.evidence_count }} 条本地证据</small></span>
          <button type="button" title="在完整助手中继续学习" aria-label="在完整助手中继续学习" @click="openFullAssistant"><Maximize2 :size="13" /></button>
        </div>
      </article>
      </template>
    </section>
    <footer>
      <section v-if="screenshot" class="screen-context" tabindex="0" title="单击预览，按 Delete 删除" @click="previewOpen=true"><span class="screen-context-thumbnail"><img :src="screenshot.preview" alt="待发送的屏幕截图" /><LoaderCircle v-if="understanding" class="screen-context-spinner" :size="17" /></span><span>{{ screenshot.status === "ready" ? "图像已解析，将随问题发送。" : screenshot.status === "failed" ? "解析失败，可重试发送或重新截图。" : "正在解析图像内容…" }}</span><button title="删除截图" aria-label="删除截图" @click.stop="clearScreenshot"><X :size="13" /></button></section>
      <small v-if="captureError" class="screen-capture-error">{{ captureError }}</small>
      <textarea ref="promptInput" v-model="prompt" class="companion-input" tabindex="0" placeholder="结合专注任务提问…" autocomplete="off" @pointerdown.stop @mousedown.stop @click.stop @focus.stop @keydown.stop="handleKeydown" />
      <button title="截图" aria-label="截图" :disabled="capturing" @click="captureScreen"><Scissors :size="15" /></button>
      <button title="发送" aria-label="发送" :disabled="!prompt.trim() || assistant.sending" @click="send"><LoaderCircle v-if="assistant.sending || contextualizing" class="screen-context-spinner" :size="16" /><Send v-else :size="16" /></button>
    </footer>
    <div v-if="previewOpen && screenshot" class="screen-preview" @click="previewOpen=false"><img :src="screenshot.preview" alt="屏幕截图预览" /><button type="button" title="关闭预览" aria-label="关闭预览"><X :size="18" /></button></div>
  </main>
</template>

<style scoped>
:global(html),:global(body),:global(#app),:global(.ant-config-provider){background:transparent!important;overflow:hidden!important;border-radius:inherit}
.focus-orb { position: fixed; inset: 0; box-sizing: border-box; width: 100%; height: 100%; appearance: none; border: 0; outline: 0; border-radius: 50%; overflow: hidden; clip-path: circle(50% at 50% 50%); background: #f8fbff; color: #2457bd; display: grid; place-items: center; cursor: pointer; box-shadow: none; }.focus-orb.running{grid-template-columns:54px minmax(0,1fr);gap:5px;padding:0 12px;border-radius:999px;clip-path:inset(0 round 999px);background:#f8fcfb;color:#176f5f}.focus-orb.running>span{min-width:0;text-align:left}.focus-orb.running strong,.focus-orb.running small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.focus-orb.running strong{font:700 var(--type-heading-sm)/1 Consolas,monospace}.focus-orb.running small{margin-top:4px;color:#456d63;font-size: var(--type-caption)}
.focus-orb i { position: absolute; inset: 7px; border: 3px solid #d9e5fb; border-top-color: #5b8cff; border-radius: 50%; pointer-events:none; }
.focus-orb.running i { inset:auto; left:8px; top:8px; width:52px; height:52px; border-color:#d7ebe5; border-top-color:#43a995; animation:orbit 2.4s linear infinite; transform-origin:50% 50%; will-change:transform; }
.focus-orb svg { position: relative; }
.desktop-assistant { position:relative; box-sizing: border-box; height: 100vh; display: grid; grid-template-rows: 48px auto minmax(0, 1fr) auto; overflow: hidden; border: 1px solid #cfdced; border-radius: 18px; background: #f8fafc; color: #25324a; box-shadow: inset 0 0 0 1px rgba(255,255,255,.88); }
.desktop-assistant header { display: flex; align-items: center; justify-content: space-between; padding: 0 12px; border-bottom: 1px solid #dce5f0; background: #fff; }.desktop-assistant-dragbar { cursor: grab; user-select: none; }.desktop-assistant-dragbar:active { cursor: grabbing; }.desktop-assistant header div { display: flex; align-items: center; gap: 7px; }.desktop-assistant header > div:last-child { gap: 2px; }.desktop-assistant header svg { color: #3269dd; }.desktop-assistant header strong { font-size: var(--type-body-lg); }.desktop-assistant header button { border: 0; background: transparent; color: #6c7a90; padding: 5px; cursor: pointer; }
.desktop-assistant header button .rotated{transform:rotate(180deg)}.companion-conversations{position:absolute;z-index:4;top:47px;left:8px;right:8px;max-height:190px;overflow:auto;padding:5px;border:1px solid #dce5f0;border-radius:6px;background:#fff;box-shadow:0 8px 22px rgba(28,43,63,.16)}.companion-conversations button{display:block;width:100%;padding:7px 8px;border:0;border-radius:4px;background:transparent;color:#25324a;text-align:left;cursor:pointer}.companion-conversations button:hover,.companion-conversations button.active{background:#eaf1ff}.companion-conversations strong,.companion-conversations small{display:block;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.companion-conversations strong{font-size:var(--type-label)}.companion-conversations small{margin-top:2px;color:#6c7a90;font-size:var(--type-caption)}.companion-conversations>span{display:block;padding:7px;color:#6c7a90;font-size:var(--type-caption)}
.companion-focus { display: flex; align-items: center; justify-content: space-between; margin: 10px 12px 0; padding: 10px 11px; border: 1px solid #dce5f0; background: #fff; }.companion-focus.running { border-color: #9bd8c3; background: #f8fcfb; }.companion-focus span,.companion-focus small,.companion-focus strong { display: block; }.companion-focus span,.companion-focus small { color: #6c7a90; font-size: var(--type-caption); }.companion-focus strong { margin: 3px 0; font: 700 var(--type-heading-lg)/1 Consolas, monospace; }.companion-focus button { width: 34px; height: 34px; border: 0; border-radius: 4px; background: #eaf1ff; color: #2457bd; display: grid; place-items: center; cursor: pointer; }.companion-focus.running button { background: #eaf8f1; color: #126b59; }
.companion-messages { min-height: 0; overflow: auto; padding: 12px; display: flex; flex-direction: column; gap: 8px; }.companion-messages article { max-width: 92%; padding: 8px 9px; background: #fff; border: 1px solid #e0e8f2; border-radius: 5px; font-size: var(--type-body-sm); line-height: 1.6; }.companion-messages article.user { align-self: flex-end; background: #eaf1ff; border-color: #d4e2fb; }.companion-message-image { display:block; width:min(240px,100%); max-height:150px; margin:0 0 7px; border:1px solid #cbd8e9; border-radius:4px; object-fit:contain; background:#fff; }.companion-messages :deep(p) { margin: 0 0 6px; }.companion-messages :deep(p:last-child) { margin-bottom: 0; }.companion-messages :deep(ul),.companion-messages :deep(ol) { margin: 4px 0; padding-left: 18px; }.companion-messages :deep(pre) { overflow: auto; padding: 7px; background: #f3f6fa; border: 1px solid #dce5f0; border-radius: 3px; font: var(--type-label)/1.5 Consolas, monospace; }.companion-messages :deep(code) { font-family: Consolas, monospace; }
.companion-thinking { display: flex; align-items: center; gap: 6px; color: #61718a; }
.companion-error{display:flex;align-items:center;justify-content:space-between;gap:8px;margin-top:7px;padding-top:7px;border-top:1px solid #f0d4d8;color:#a83f4b}.companion-error button{display:inline-flex;align-items:center;gap:4px;border:0;background:transparent;color:#2457bd;cursor:pointer}
.companion-learning-loop{display:flex;align-items:center;justify-content:space-between;gap:7px;margin-top:7px;padding-top:7px;border-top:1px solid #dce5f0}.companion-learning-loop span,.companion-learning-loop strong,.companion-learning-loop small{display:block;min-width:0}.companion-learning-loop span{flex:1}.companion-learning-loop strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:var(--type-label)}.companion-learning-loop small{margin-top:2px;color:#61718a;font-size:var(--type-caption)}.companion-learning-loop button{width:28px;height:28px;flex:none;border:0;border-radius:4px;background:#eaf1ff;color:#2457bd;display:grid;place-items:center;cursor:pointer}
.screen-context { grid-column: 1/-1; display: flex; align-items: center; gap: 7px; min-height: 40px; padding: 5px 6px; border: 1px solid #ccd8e8; background: #f2f6fc; color: #5f6f85; font-size: var(--type-caption); cursor: zoom-in; }.screen-context-thumbnail{position:relative;display:block;width:62px;height:38px;flex:none}.screen-context .screen-context-thumbnail img{width:100%;height:100%;object-fit:cover;border:1px solid #cbd8e9}.screen-context-thumbnail>.screen-context-spinner{position:absolute;left:23px;top:11px;color:#fff;filter:drop-shadow(0 1px 3px rgba(0,0,0,.8))}.screen-context button { margin-left: auto; width: 24px!important; height: 24px!important; background: transparent!important; color: #6d7b90!important; }.screen-capture-error{grid-column:1/-1;color:#c0505a;font-size: var(--type-label);line-height:1.4}.desktop-assistant footer { display: grid; grid-template-columns: 1fr 30px 34px; gap: 7px; padding: 10px 12px; border-top: 1px solid #dce5f0; background: #fff; }.desktop-assistant textarea { min-height: 48px; resize: none; outline: none; border: 1px solid #ccd8e8; border-radius: 4px; padding: 8px; font: var(--type-body-sm)/1.5 "Segoe UI Variable", "Segoe UI", "Microsoft YaHei UI", "Microsoft YaHei", sans-serif; }.desktop-assistant textarea:focus { border-color: #5b8cff; box-shadow: 0 0 0 2px #e8efff; }.desktop-assistant footer button { border: 0; border-radius: 4px; background: #5b8cff; color: #fff; display: grid; place-items:center; cursor: pointer; }.desktop-assistant footer button:first-of-type { background: #eaf1ff; color: #2457bd; }.desktop-assistant footer button:disabled { opacity: .4; cursor: not-allowed; }.screen-preview { position: fixed; inset: 0; z-index: 20; display: grid; place-items: center; padding: 18px; background: rgba(11, 20, 35, .78); cursor: zoom-out; }.screen-preview img { max-width: 100%; max-height: 100%; object-fit: contain; box-shadow: 0 12px 36px rgba(0,0,0,.35); }.screen-preview button { position: fixed; top: 12px; right: 12px; width: 32px; height: 32px; border: 0; border-radius: 4px; background: rgba(255,255,255,.9); color:#25324a;display:grid;place-items:center}
@keyframes orbit { to { transform: rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .focus-orb.running i { animation: none; } }
.desktop-assistant footer,
.desktop-assistant footer *,
.desktop-assistant .companion-input { -webkit-app-region: no-drag !important; pointer-events: auto; user-select: text; }
.desktop-assistant .companion-input { cursor: text; }
.companion-messages :deep(details) { margin-top: 7px; padding: 6px 8px; border: 1px solid #dce5f0; border-radius: 4px; background: #f8fafc; }
.companion-messages :deep(summary) { cursor: pointer; color: #2457bd; font-weight: 600; }
</style>
