<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { Archive, BookOpenCheck, Bot, CalendarPlus, Copy, Database, LoaderCircle, RotateCcw, Scissors, Send, Sparkles, X } from "lucide-vue-next";
import { addAssistantLearningTask, createAssistantTask, startAssistantPractice } from "@/services/domains/assistantService";
import type { AiResponseMode, LearningLoop } from "@/services/aiStream";
import { useAssistantStore } from "@/stores/assistant";
import { useDashboardStore } from "@/stores/dashboard";
import { useScreenCapture } from "@/composables/useScreenCapture";
import AssistantMindMap from "@/components/AssistantMindMap.vue";
import { hasRenderableAssistantContent, renderAssistantMarkdown } from "@/utils/assistantMarkdown";
const navigator = window.navigator;
const router = useRouter();
const assistant = useAssistantStore();
const dashboard = useDashboardStore();
const prompt = ref("");
const responseMode = ref<AiResponseMode>("text");
const activeMessageImage = ref("");
const scroll = ref<HTMLElement | null>(null);
const createTitle = ref("复习快速排序递归边界");
const actionOpen = ref(false);
const loopBusy = ref<string | null>(null);
const loopFeedback = ref<Record<number, string>>({});
function showAssistantMessage(message: { role: string; content: string; streaming?: boolean; error?: string }): boolean {
  return message.role === "user" || hasRenderableAssistantContent(message.content, message.streaming, message.error);
}
const {
  screenshot,
  capturing,
  captureError,
  previewOpen,
  contextualizing,
  understanding,
  captureScreen,
  clearScreenshot,
  screenshotPrompt,
} = useScreenCapture();
let removeAssistantSessionListener: (() => void) | undefined;
async function send() {
  const text = prompt.value.trim();
  if (!text || assistant.sending || contextualizing.value) return;
  const withScreenshot = Boolean(screenshot.value);
  const imagePreview = screenshot.value?.preview;
  prompt.value = "";
  const pending = assistant.sendMessage({
    message: text,
    displayMessage: text,
    imagePreview,
    responseMode: responseMode.value,
    contextId: "assistant-page",
    pageContext: dashboard.data?.active_timer
      ? `当前学习任务：${dashboard.data.active_timer.task_title || "自由专注"}；已学习 ${dashboard.data.active_timer.elapsed_seconds} 秒。`
      : `当前没有运行中的学习计时；下一项任务：${dashboard.data?.tasks.find((task) => task.status !== "done")?.title || "暂无"}。`,
    prepareMessage: withScreenshot ? () => screenshotPrompt(text) : undefined,
    preparingText: withScreenshot ? "正在理解截图并整理问题上下文…" : undefined,
  });
  await nextTick();
  scroll.value?.scrollTo({ top: scroll.value.scrollHeight });
  const sent = await pending;
  if (sent && withScreenshot) clearScreenshot();
  await nextTick();
  scroll.value?.scrollTo({ top: scroll.value.scrollHeight, behavior: "smooth" });
}
async function createTask() {
  const result = await createAssistantTask({ title: createTitle.value, estimated_minutes: 30 });
  actionOpen.value = false;
  assistant.appendMessage({
    role: "assistant",
    content: `任务已创建（#${result.task_id}），可在备考计划中查看。`,
    provider: "system",
    model: "business-action",
    confidence: 1,
    generated_at: new Date().toISOString(),
  });
}
function loopKey(action: string, loop: LearningLoop): string {
  return `${action}:${loop.knowledge_point_id}`;
}
async function startPractice(loop: LearningLoop): Promise<void> {
  const key = loopKey("practice", loop);
  if (loopBusy.value) return;
  loopBusy.value = key;
  loopFeedback.value[loop.knowledge_point_id] = "";
  try {
    const result = await startAssistantPractice(loop.knowledge_point_id);
    await router.push(result.target_route);
  } catch (error) {
    loopFeedback.value[loop.knowledge_point_id] = error instanceof Error ? error.message : "同类练习创建失败，请重试";
  } finally {
    loopBusy.value = null;
  }
}
async function addLearningTask(loop: LearningLoop): Promise<void> {
  const key = loopKey("plan", loop);
  if (loopBusy.value) return;
  loopBusy.value = key;
  loopFeedback.value[loop.knowledge_point_id] = "";
  try {
    const result = await addAssistantLearningTask(loop.knowledge_point_id);
    loopFeedback.value[loop.knowledge_point_id] = result.status === "existing" ? "学习计划中已有该知识点的待办任务" : "已加入学习计划";
    await dashboard.load();
  } catch (error) {
    loopFeedback.value[loop.knowledge_point_id] = error instanceof Error ? error.message : "学习任务创建失败，请重试";
  } finally {
    loopBusy.value = null;
  }
}
function handleShortcut(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    void send();
  }
}
function handleAttachmentKeydown(event: KeyboardEvent): void {
  if (screenshot.value && (event.key === "Delete" || event.key === "Backspace")) {
    event.preventDefault();
    clearScreenshot();
  }
}
async function archiveConversation(id: number): Promise<void> {
  if (assistant.sending || !window.confirm("归档这条对话？归档后仍可保留数据，但不会继续显示在当前列表中。")) return;
  await assistant.archiveConversation(id);
}
function uniqueCitations(citations: Array<Record<string, any>> = []) {
  const seen = new Set<string>();
  return citations.filter((citation) => {
    const key = [citation.source_id, citation.page_number, citation.document_name, citation.url].join("|");
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  });
}
function citationLabel(citation: Record<string, any>): string {
  return String(citation.document_name || citation.title || "本地资料");
}
onMounted(async () => {
  window.addEventListener("keydown", handleShortcut);
  const channel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("yantu-assistant");
  const openSession = (event: MessageEvent<{ type?: string; sessionId?: number }>) => {
    if (event.data?.type !== "assistant-open-session" || !event.data.sessionId) return;
    void assistant.selectConversation(event.data.sessionId);
  };
  channel?.addEventListener("message", openSession);
  try {
    const pending = JSON.parse(window.localStorage.getItem("yantu:assistant-open-session") || "null") as { type?: string; sessionId?: number } | null;
    if (pending?.type === "assistant-open-session" && pending.sessionId) {
      window.localStorage.removeItem("yantu:assistant-open-session");
      void assistant.selectConversation(pending.sessionId);
    }
  } catch {
    window.localStorage.removeItem("yantu:assistant-open-session");
  }
  removeAssistantSessionListener = () => {
    channel?.removeEventListener("message", openSession);
    channel?.close();
  };
  // Entering from the main navigation always reflects the latest active
  // conversation; the compact assistant uses an explicit session handoff.
  await Promise.all([assistant.loadConversation(true), dashboard.data ? Promise.resolve() : dashboard.load()]);
  await nextTick();
  scroll.value?.scrollTo({ top: scroll.value.scrollHeight });
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", handleShortcut);
  removeAssistantSessionListener?.();
});
</script>
<template>
  <div class="assistant-page">
    <aside>
      <div class="assistant-brand">
        <Bot :size="20" />
        <div><strong>研途助手</strong><span>上下文感知 AI</span></div>
      </div>
      <a-button type="primary" block @click="assistant.startNewConversation()">新建对话</a-button>
      <p class="conversation-heading">对话列表</p>
      <div class="conversation-list" aria-label="助手对话列表">
        <div v-if="!assistant.conversations.length" class="conversation-empty">新建对话后会显示在这里</div>
        <div v-for="item in assistant.conversations" :key="item.id" :class="['conversation-item', { active: item.id === assistant.sessionId }]">
          <button type="button" :disabled="assistant.sending" :title="item.title" @click="assistant.selectConversation(item.id)">
            <strong>{{ item.title }}</strong><small>{{ new Date(item.updated_at).toLocaleDateString() }}</small>
          </button>
          <button type="button" class="conversation-archive" :disabled="assistant.sending" title="归档对话" aria-label="归档对话" @click="archiveConversation(item.id)"><Archive :size="14" /></button>
        </div>
      </div>
      <div class="assistant-session-label">
        <span>当前会话</span><strong>{{ assistant.title }}</strong>
      </div>
      <p>快捷操作</p>
      <button
        @click="
          prompt = '解释快速排序的递归边界';
          send();
        "
      >
        解释当前知识点</button
      ><button
        @click="
          prompt = '根据本地资料给出本周复习建议';
          send();
        "
      >
        生成复习建议</button
      ><button @click="actionOpen = true">创建计划任务</button>
      <p>AI 服务</p>
      <a-alert type="success" show-icon message="Agent 服务已连接" />
    </aside>
    <main>
      <header>
        <div><Database :size="15" /><span>本地知识库优先</span></div>
        <span>回答包含来源、可信度、模型和生成时间</span>
      </header>
      <div ref="scroll" class="chat-scroll">
        <template v-for="(message, index) in assistant.messages" :key="index">
        <article
          v-if="showAssistantMessage(message)"
          :class="['chat-message', message.role]"
        >
          <div class="avatar">
            <Bot v-if="message.role === 'assistant'" :size="16" /><span v-else
              >我</span
            >
          </div>
          <div class="message-body">
            <button v-if="message.role === 'user' && message.imagePreview" type="button" class="message-image" title="查看截图" @click="activeMessageImage = message.imagePreview">
              <img :src="message.imagePreview" alt="随问题发送的屏幕截图" />
            </button>
            <AssistantMindMap v-if="message.role === 'assistant' && message.responseMode === 'diagram' && !message.streaming" :content="message.content" />
            <div v-else-if="message.streaming && !message.content" class="assistant-thinking" role="status" aria-live="polite"><LoaderCircle :size="16" />{{ message.statusText || "正在思考…" }}</div>
            <div v-else-if="message.content.trim()" class="message-content" v-html="renderAssistantMarkdown(message.content)" />
            <i v-if="message.streaming" class="typing-caret" />
            <div v-if="message.error" class="assistant-message-error" role="alert">
              <span>{{ message.error }}</span>
              <button v-if="message.retryable" type="button" :disabled="assistant.sending" @click="assistant.retryMessage(message.clientId)">
                <RotateCcw :size="14" />重试
              </button>
            </div>
            <section v-if="message.role === 'assistant' && message.learning_loop && !message.streaming" class="assistant-learning-loop" aria-label="后续学习建议">
              <div class="assistant-learning-loop-summary">
                <span><strong>{{ message.learning_loop.knowledge_point }}</strong><small>{{ message.learning_loop.course }}</small></span>
                <span><strong>{{ message.learning_loop.mastery_percent }}%</strong><small>当前掌握度</small></span>
                <span><strong>{{ message.learning_loop.evidence_count }}</strong><small>本地证据</small></span>
              </div>
              <p>{{ message.learning_loop.next_step }}</p>
              <div class="assistant-learning-loop-actions">
                <button type="button" :disabled="Boolean(loopBusy) || !message.learning_loop.practice_available" :title="message.learning_loop.practice_available ? '创建同类练习并进入作答' : '该知识点暂无已核验题目'" @click="startPractice(message.learning_loop)">
                  <LoaderCircle v-if="loopBusy === loopKey('practice', message.learning_loop)" class="screen-context-spinner" :size="15" />
                  <BookOpenCheck v-else :size="15" />开始同类练习
                </button>
                <button type="button" :disabled="Boolean(loopBusy)" @click="addLearningTask(message.learning_loop)">
                  <LoaderCircle v-if="loopBusy === loopKey('plan', message.learning_loop)" class="screen-context-spinner" :size="15" />
                  <CalendarPlus v-else :size="15" />加入学习计划
                </button>
              </div>
              <small v-if="loopFeedback[message.learning_loop.knowledge_point_id]" class="assistant-learning-loop-feedback" role="status">{{ loopFeedback[message.learning_loop.knowledge_point_id] }}</small>
            </section>
            <details v-if="message.citations?.length && !message.streaming" class="citations">
              <summary>
                <Database :size="13" />
                <span>本地来源 · 共 {{ uniqueCitations(message.citations).length }} 条 · {{ citationLabel(uniqueCitations(message.citations)[0]) }}</span>
              </summary>
              <div class="citation-list">
                <button v-for="citation in uniqueCitations(message.citations)" :key="`${citation.source_id}-${citation.page_number}`">
                  <Database :size="13" /><span>{{ citationLabel(citation) }}<small>{{ citation.page_number ? `第 ${citation.page_number} 页` : "无页码" }} · #{{ citation.source_id }}</small></span>
                </button>
              </div>
            </details>
            <footer v-if="message.role === 'assistant' && !message.streaming">
              <span>{{ message.provider }}</span
              ><span
                :title="message.confidence_detail?.explanation"
                >{{ message.confidence_detail?.label || "可信度" }} {{ Math.round((message.confidence || 0) * 100) }}%</span
              ><span>{{
                message.generated_at
                  ? new Date(message.generated_at).toLocaleString()
                  : ""
              }}</span
              ><button
                title="复制"
                aria-label="复制回答"
                @click="navigator.clipboard.writeText(message.content)"
              >
                <Copy :size="13" />
              </button>
              <span v-if="message.verification" :class="['ai-verification', message.verification.status]">
                {{ message.verification.status === 'passed' ? '审核通过' : message.verification.status === 'warning' ? '需核对' : '审核未通过' }}
              </span>
            </footer>
            <div v-if="message.verification?.warnings?.length" class="ai-verification-warning">
              <strong>审核提示</strong><span v-for="warning in message.verification.warnings" :key="warning">{{ warning }}</span>
            </div>
          </div>
        </article>
        </template>
      </div>
      <div class="assistant-composer">
        <section v-if="screenshot" class="assistant-screen-context" tabindex="0" title="单击预览，按 Delete 删除" @keydown="handleAttachmentKeydown" @click="previewOpen = true">
          <span class="assistant-screen-thumbnail"><img :src="screenshot.preview" alt="待发送的屏幕截图" /><LoaderCircle v-if="understanding" class="screen-context-spinner" :size="19" /></span>
          <span><strong>截图已添加</strong><small>{{ screenshot.status === "ready" ? "图像内容已解析，将随问题一起发送" : screenshot.status === "failed" ? "解析失败，请重试发送或重新截图" : "正在解析图像内容" }}</small></span>
          <button title="删除截图" aria-label="删除截图" @click.stop="clearScreenshot"><X :size="14" /></button>
        </section>
        <small v-if="captureError" class="assistant-capture-error">{{ captureError }}</small>
        <textarea
          v-model="prompt"
          placeholder="询问知识点、择校、计划，或截图后提问…"
        />
        <div class="assistant-composer-actions">
          <span><Sparkles :size="13" />Enter 发送 · Shift + Enter 换行</span>
          <div>
            <a-segmented v-model:value="responseMode" size="small" :options="[{ label: '直接回答', value: 'text' }, { label: '分步辅导', value: 'scaffold' }]" />
            <button class="assistant-capture-button" title="选区截图" aria-label="截图" :disabled="capturing" @click="captureScreen"><Scissors :size="16" /></button>
            <button title="发送" aria-label="发送" :disabled="assistant.sending || !prompt.trim()" @click="send">
            <LoaderCircle v-if="assistant.sending || contextualizing" class="screen-context-spinner" :size="16" /><Send v-else :size="16" />
            </button>
          </div>
        </div>
      </div>
    </main>
    <a-modal
      v-model:open="actionOpen"
      title="创建真实计划任务"
      ok-text="创建任务"
      @ok="createTask"
      ><a-alert
        type="warning"
        show-icon
        message="这是写入数据库的业务动作"
        description="只创建单个任务；批量修改仍需差异预览。" /><a-input
        v-model:value="createTitle"
        style="margin-top: 12px"
    /></a-modal>
    <div v-if="previewOpen && screenshot" class="assistant-screen-preview" @click="previewOpen = false">
      <img :src="screenshot.preview" alt="屏幕截图预览" />
      <button title="关闭预览" aria-label="关闭预览"><X :size="18" /></button>
    </div>
    <div v-if="activeMessageImage" class="assistant-screen-preview" @click="activeMessageImage = ''">
      <img :src="activeMessageImage" alt="对话中的屏幕截图预览" />
      <button title="关闭预览" aria-label="关闭预览"><X :size="18" /></button>
    </div>
  </div>
</template>
