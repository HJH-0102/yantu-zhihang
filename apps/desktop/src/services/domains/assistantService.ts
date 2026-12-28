import { api } from "@/services/api";
import { streamAiChat, type AiResponseMode } from "@/services/aiStream";

export interface AssistantTaskPayload {
  title: string;
  estimated_minutes: number;
  knowledge_point_id?: number;
}

export interface AssistantConversationSummary {
  id: number;
  title: string;
  updated_at: string;
  created_at: string;
  message_count: number;
}

export async function loadAssistantConversation<T>(sessionId?: number | null): Promise<T> {
  return (await api.get<T>("/ai/conversation", { params: sessionId ? { session_id: sessionId } : undefined })).data;
}

export async function listAssistantConversations(): Promise<AssistantConversationSummary[]> {
  return (await api.get<AssistantConversationSummary[]>("/ai/conversations")).data;
}

export async function archiveAssistantConversation(sessionId: number): Promise<void> {
  await api.delete(`/ai/conversations/${sessionId}`);
}

export async function createAssistantTask(payload: AssistantTaskPayload): Promise<{ task_id: number }> {
  return (await api.post("/ai/actions", { action: "create_task", payload })).data;
}

export async function startAssistantPractice(knowledgePointId: number): Promise<{ session_id: number; target_route: string }> {
  return (await api.post("/ai/actions", {
    action: "start_practice",
    payload: { knowledge_point_id: knowledgePointId },
  })).data;
}

export async function addAssistantLearningTask(knowledgePointId: number): Promise<{ task_id: number; target_route: string; status: string }> {
  return (await api.post("/ai/actions", {
    action: "add_learning_task",
    payload: { knowledge_point_id: knowledgePointId, estimated_minutes: 30 },
  })).data;
}

export function runAssistantStream(options: Parameters<typeof streamAiChat>[0]): Promise<void> {
  return streamAiChat(options);
}

export type { AiResponseMode };
