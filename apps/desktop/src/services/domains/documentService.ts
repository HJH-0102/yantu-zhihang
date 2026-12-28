import { api } from "@/services/api";

export interface ImportTask {
  id: number;
  document_id: number | null;
  filename: string;
  status: string;
  stage: string;
  parse_progress: number;
  index_progress: number;
  extraction_progress: number;
  extraction_status: string;
  error: string | null;
  retry_count: number;
  agent_run_id: number | null;
  stages: Array<{ stage: string; status: string }>;
}

export interface LocalDocument {
  id: number;
  title: string;
  document_type: string;
  mime_type: string;
  size: number;
  parse_status: string;
  index_status: string;
  course_id: number | null;
  created_at: string;
}

export async function loadImportTasks(): Promise<ImportTask[]> {
  return (await api.get<ImportTask[]>("/import-tasks")).data;
}

export async function loadDocuments(search = "", pageSize = 200): Promise<LocalDocument[]> {
  return (await api.get<{ items: LocalDocument[] }>("/documents", {
    params: { search, page_size: pageSize },
  })).data.items;
}

export async function uploadDocument(
  file: File,
  documentType: string,
  onProgress: (percent: number) => void,
): Promise<void> {
  const form = new FormData();
  form.append("file", file);
  form.append("document_type", documentType);
  await api.post("/documents/import", form, {
    timeout: 0,
    onUploadProgress: (event) => {
      if (event.total) onProgress(Math.min(99, Math.round((event.loaded / event.total) * 100)));
    },
  });
}

export async function cancelImportTask(id: number): Promise<void> {
  await api.post(`/import-tasks/${id}/cancel`);
}

export function hasActiveImports(tasks: ImportTask[]): boolean {
  return tasks.some((task) => task.status === "pending" || task.status === "running");
}
