import { getBackendConnection, setBackendConnection } from "@/services/api";
import type { BackendConnection } from "@/types/electron";

export type AiResponseMode = "text" | "diagram" | "code" | "practice" | "scaffold";

export interface AiCitation {
  document_name: string;
  page_number: number | null;
  heading_path: string[];
  excerpt: string;
  source_id: number;
  source_type: string;
}

export interface AiCompletion {
  content?: string;
  provider: string;
  model: string;
  confidence: number;
  generated_at: string;
  run_id: number;
  response_mode: AiResponseMode;
  session_id: number | null;
  verification?: { status: "passed" | "warning" | "failed"; warnings: string[] };
  confidence_detail?: {
    label: string;
    evidence_count: number;
    verification_status: string;
    explanation: string;
  };
  learning_loop?: LearningLoop | null;
}

export interface AiProgress {
  run_id?: number;
  stage: "routing" | "retrieval" | "image_parsing" | "generation";
  progress?: number;
}

export interface LearningLoop {
  source: "screen_capture" | "assistant_question";
  knowledge_point_id: number;
  knowledge_point: string;
  course_id: number;
  course: string;
  mastery_percent: number;
  evidence_count: number;
  practice_available: boolean;
  actions: Array<"start_practice" | "add_learning_task">;
  next_step: string;
}

interface StreamOptions {
  message: string;
  displayMessage?: string;
  attachmentPreview?: string;
  responseMode: AiResponseMode;
  contextType?: string;
  contextId?: string;
  pageContext?: string;
  sessionId?: number | null;
  onToken: (token: string) => void;
  onProgress?: (progress: AiProgress) => void;
  onCitation?: (citation: AiCitation) => void;
  onComplete?: (result: AiCompletion) => void;
}

async function refreshBackendConnection(): Promise<BackendConnection> {
  if (!window.yantu) return getBackendConnection();
  let connection = await window.yantu.getBackendInfo();
  if (connection.status !== "ready") connection = await window.yantu.restartBackend();
  setBackendConnection(connection);
  return connection;
}

function requestStream(connection: BackendConnection, options: StreamOptions): Promise<Response> {
  return fetch(`${connection.baseUrl}/ai/chat/stream`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      "x-session-token": connection.token,
    },
    body: JSON.stringify({
      message: options.message,
      display_message: options.displayMessage,
      attachment_preview: options.attachmentPreview,
      session_id: options.sessionId,
      response_mode: options.responseMode,
      context_type: options.contextType || "global",
      context_id: options.contextId,
      page_context: options.pageContext,
      use_local_search: true,
    }),
  });
}

export async function streamAiChat(options: StreamOptions): Promise<void> {
  let response: Response;
  try {
    response = await requestStream(getBackendConnection(), options);
  } catch {
    try {
      response = await requestStream(await refreshBackendConnection(), options);
    } catch {
      throw new Error("本地智能服务连接中断，已尝试重新连接。请稍后重试。");
    }
  }

  try {
    if (!response.ok || !response.body) {
      let detail = `Agent 请求失败（${response.status}）`;
      try {
        const body = await response.json();
        if (body.detail) detail = String(body.detail);
      } catch { /* Response may not be JSON. */ }
      throw new Error(detail);
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    let completed = false;
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const events = buffer.split("\n\n");
      buffer = events.pop() || "";
      for (const block of events) {
        const event = block.match(/^event: (.+)$/m)?.[1];
        const raw = block.match(/^data: (.+)$/m)?.[1];
        if (!event || !raw) continue;
        const data = JSON.parse(raw);
        if (event === "progress") options.onProgress?.(data as AiProgress);
        if (event === "token") options.onToken(String(data.token || ""));
        if (event === "citation") options.onCitation?.(data as AiCitation);
        if (event === "complete") {
          completed = true;
          options.onComplete?.(data as AiCompletion);
        }
        if (event === "error") throw new Error(String(data.message || "Agent 调用失败"));
      }
    }
    if (!completed) throw new Error("Agent 响应连接提前结束，请重试。");
  } catch (error) {
    if (error instanceof TypeError) {
      throw new Error("本地智能服务连接中断，已保留当前对话内容，请重试。");
    }
    throw error;
  }
}
