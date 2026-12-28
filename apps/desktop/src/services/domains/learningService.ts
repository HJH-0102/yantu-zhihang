import { api } from "@/services/api";

export async function loadDashboardData<T>(): Promise<T> {
  return (await api.get<T>("/dashboard")).data;
}

export async function completeLearningTask(taskId: number): Promise<void> {
  await api.post(`/tasks/${taskId}/complete`);
}

export async function startStudyTimer(taskId: number | null): Promise<void> {
  await api.post("/study-timer/start", { task_id: taskId });
}

export async function stopStudyTimer(): Promise<void> {
  await api.post("/study-timer/stop");
}

export async function updateExamTarget(payload: { exam_year: number; stage: string; date: string }): Promise<void> {
  await api.put("/dashboard/exam-target", payload);
}

export async function loadPlans<T>(): Promise<T[]> {
  return (await api.get<T[]>("/plans")).data;
}

export async function loadPlanTargetImpact<T>(): Promise<T> {
  return (await api.get<T>("/plans/target-impact")).data;
}

export async function createPlanTask(payload: Record<string, unknown>): Promise<void> {
  await api.post("/tasks", payload);
}

export async function updatePlanTask(taskId: number, payload: Record<string, unknown>): Promise<void> {
  await api.put(`/tasks/${taskId}`, payload);
}

export async function generatePlan<T>(availableMinutes: number, preview: boolean): Promise<T> {
  return (await api.post("/plans/generate", { available_minutes: availableMinutes, preview })).data;
}

export async function startTaskTimer(taskId: number): Promise<void> {
  await api.post(`/tasks/${taskId}/start-timer`);
}

export async function stopTaskTimer(taskId: number): Promise<void> {
  await api.post(`/tasks/${taskId}/stop-timer`);
}
