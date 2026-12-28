import { reactive, ref } from "vue";
import { defineStore } from "pinia";
import { type AiCitation, type AiProgress, type AiResponseMode, type LearningLoop } from "@/services/aiStream";
import { archiveAssistantConversation, listAssistantConversations, loadAssistantConversation, runAssistantStream, type AssistantConversationSummary } from "@/services/domains/assistantService";

export interface AssistantMessage {
  clientId?: string;
  id?: number;
  role: "user" | "assistant";
  content: string;
  imagePreview?: string;
  citations?: AiCitation[];
  provider?: string;
  model?: string;
  confidence?: number;
  generated_at?: string;
  streaming?: boolean;
  status?: "preparing" | "streaming" | "completed" | "failed";
  statusText?: string;
  error?: string;
  retryable?: boolean;
  responseMode?: AiResponseMode;
  verification?: { status: "passed" | "warning" | "failed"; warnings: string[] };
  confidence_detail?: {
    label: string;
    evidence_count: number;
    verification_status: string;
    explanation: string;
  };
  learning_loop?: LearningLoop | null;
}

interface ConversationResponse {
  session_id: number | null;
  title: string;
  messages: Array<AssistantMessage & { response_mode?: AiResponseMode; image_preview?: string }>;
}

const welcomeMessage = (): AssistantMessage => ({
  role: "assistant",
  content: "我是研途助手。我会结合学习记录、本地资料、题库和目标院校信息，帮助你分析问题并落实学习任务。",
  provider: "研途 Agent",
  model: "llm-default",
  confidence: 0.92,
  generated_at: new Date().toISOString(),
  status: "completed",
});

interface AssistantRequest {
  message: string;
  displayMessage?: string;
  imagePreview?: string;
  responseMode: AiResponseMode;
  contextId?: string;
  pageContext?: string;
  prepareMessage?: () => Promise<string>;
  preparingText?: string;
}

export const useAssistantStore = defineStore("assistant", () => {
  const sessionId = ref<number | null>(null);
  const title = ref("研途助手");
  const messages = ref<AssistantMessage[]>([]);
  const conversations = ref<AssistantConversationSummary[]>([]);
  const loading = ref(false);
  const loaded = ref(false);
  const sending = ref(false);
  const retryRequests = new Map<string, AssistantRequest>();
  const assistantChannel = typeof BroadcastChannel === "undefined" ? null : new BroadcastChannel("yantu-assistant");
  let clientSequence = 0;

  async function refreshConversations(): Promise<void> {
    try {
      conversations.value = await listAssistantConversations();
    } catch {
      conversations.value = [];
    }
  }

  async function loadConversation(force = false, requestedSessionId?: number | null): Promise<void> {
    if ((loaded.value && !force) || loading.value) return;
    loading.value = true;
    try {
      const data = await loadAssistantConversation<ConversationResponse>(requestedSessionId);
      sessionId.value = data.session_id;
      title.value = data.title || "研途助手";
      messages.value = data.messages.length
        ? data.messages.map(({ response_mode, image_preview, ...message }) => ({
            ...message,
            imagePreview: image_preview || message.imagePreview,
            status: "completed" as const,
            responseMode: response_mode || message.responseMode,
          }))
        : [welcomeMessage()];
      loaded.value = true;
      await refreshConversations();
    } catch {
      if (!messages.value.length) messages.value = [welcomeMessage()];
    } finally {
      loading.value = false;
    }
  }

  function startNewConversation(): void {
    retryRequests.clear();
    sessionId.value = null;
    title.value = "新对话";
    messages.value = [welcomeMessage()];
    loaded.value = true;
  }

  async function archiveConversation(conversationId: number): Promise<void> {
    if (sending.value) return;
    await archiveAssistantConversation(conversationId);
    if (sessionId.value === conversationId) {
      sessionId.value = null;
      title.value = "新对话";
      messages.value = [welcomeMessage()];
    }
    await refreshConversations();
    assistantChannel?.postMessage({ type: "conversation-archived", sessionId: conversationId });
  }

  async function selectConversation(conversationId: number): Promise<void> {
    if (sending.value || conversationId === sessionId.value) return;
    await loadConversation(true, conversationId);
  }

  function appendMessage(message: AssistantMessage): void {
    messages.value.push(message);
  }

  async function executeMessage(assistant: AssistantMessage, options: AssistantRequest): Promise<boolean> {
    assistant.content = "";
    assistant.citations = [];
    assistant.error = undefined;
    assistant.retryable = false;
    assistant.streaming = true;
    assistant.status = options.prepareMessage ? "preparing" : "streaming";
    assistant.statusText = options.prepareMessage ? (options.preparingText || "正在解析截图并准备上下文…") : "正在思考…";
    const pendingCitations: AiCitation[] = [];
    sending.value = true;
    try {
      const preparedMessage = options.prepareMessage ? await options.prepareMessage() : options.message;
      assistant.status = "streaming";
      assistant.statusText = "正在思考…";
      await runAssistantStream({
        message: preparedMessage,
        displayMessage: options.displayMessage?.trim() || options.message,
        attachmentPreview: options.imagePreview,
        responseMode: options.responseMode,
        sessionId: sessionId.value,
        contextType: "assistant",
        contextId: options.contextId,
        pageContext: options.pageContext,
        onToken: (token) => { assistant.content += token; },
        onProgress: (progress: AiProgress) => {
          const labels: Record<AiProgress["stage"], string> = {
            routing: "路由中…",
            retrieval: "检索中…",
            image_parsing: "图片解析中…",
            generation: "生成中…",
          };
          if (!assistant.content.trim()) assistant.statusText = labels[progress.stage];
        },
        onCitation: (citation) => { pendingCitations.push(citation); },
        onComplete: (data) => {
          if (!assistant.content.trim() && data.content?.trim()) assistant.content = data.content;
          sessionId.value = data.session_id;
          assistant.citations = pendingCitations;
          assistant.provider = "研途 Agent";
          assistant.model = data.model;
          assistant.confidence = data.confidence;
          assistant.confidence_detail = data.confidence_detail;
          assistant.generated_at = data.generated_at;
          assistant.verification = data.verification;
          assistant.learning_loop = data.learning_loop;
          assistant.responseMode = data.response_mode;
        },
      });
      assistant.status = "completed";
      assistant.statusText = undefined;
      retryRequests.delete(assistant.clientId || "");
      assistantChannel?.postMessage({ type: "conversation-updated" });
      return true;
    } catch (error) {
      assistant.status = "failed";
      assistant.statusText = undefined;
      assistant.error = error instanceof Error ? error.message : "Agent 调用失败，请检查网络后重试";
      assistant.retryable = true;
      return false;
    } finally {
      assistant.streaming = false;
      sending.value = false;
    }
  }

  async function sendMessage(options: AssistantRequest): Promise<boolean> {
    const text = options.message.trim();
    if (!text || sending.value) return false;
    const clientId = `assistant-${Date.now()}-${++clientSequence}`;
    const request = { ...options, message: text };
    messages.value.push({
      role: "user",
      content: options.displayMessage?.trim() || text,
      imagePreview: options.imagePreview,
      status: "completed",
    });
    const assistant = reactive<AssistantMessage>({
      clientId,
      role: "assistant",
      content: "",
      citations: [],
      streaming: true,
      status: options.prepareMessage ? "preparing" : "streaming",
      responseMode: options.responseMode,
    });
    messages.value.push(assistant);
    retryRequests.set(clientId, request);
    while (retryRequests.size > 10) {
      const oldest = retryRequests.keys().next().value as string | undefined;
      if (!oldest) break;
      retryRequests.delete(oldest);
    }
    return executeMessage(assistant, request);
  }

  async function retryMessage(clientId?: string): Promise<boolean> {
    if (!clientId || sending.value) return false;
    const request = retryRequests.get(clientId);
    const assistant = messages.value.find((message) => message.clientId === clientId);
    if (!request || !assistant) return false;
    return executeMessage(assistant, request);
  }

  assistantChannel?.addEventListener("message", (event: MessageEvent<{ type?: string; sessionId?: number }>) => {
    if (event.data?.type === "conversation-updated" && !sending.value) void loadConversation(true);
    if (event.data?.type === "conversation-archived" && !sending.value) void loadConversation(true);
    if (event.data?.type === "assistant-open-session" && !sending.value && typeof event.data.sessionId === "number") {
      void loadConversation(true, event.data.sessionId);
    }
  });

  return { sessionId, title, messages, conversations, loading, loaded, sending, loadConversation, refreshConversations, selectConversation, startNewConversation, archiveConversation, appendMessage, sendMessage, retryMessage };
});
