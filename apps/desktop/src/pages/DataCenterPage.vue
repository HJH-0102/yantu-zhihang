<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { FileCheck2, FileUp, FolderOpen, ListTree, RefreshCw, Search, X } from "lucide-vue-next";
import {
  cancelImportTask,
  hasActiveImports,
  loadDocuments,
  loadImportTasks,
  uploadDocument,
  type ImportTask,
  type LocalDocument,
} from "@/services/domains/documentService";

interface ProgressSample { progress: number; at: number; rate?: number }

const route = useRoute();
const input = ref<HTMLInputElement | null>(null);
const uploading = ref(false);
const uploadProgress = ref(0);
const uploadName = ref("");
const error = ref("");
const tasks = ref<ImportTask[]>([]);
const documents = ref<LocalDocument[]>([]);
const search = ref(String(route.query.search || ""));
const etaSeconds = ref<Record<number, number | null>>({});
const progressSamples = new Map<number, ProgressSample>();
let timer: number | undefined;

function updateEta(next: ImportTask[]) {
  const now = performance.now();
  const values = { ...etaSeconds.value };
  for (const task of next) {
    if (task.extraction_status !== "running") {
      progressSamples.delete(task.id);
      delete values[task.id];
      continue;
    }
    const progress = Math.max(0, Math.min(100, task.extraction_progress || 0));
    const previous = progressSamples.get(task.id);
    if (!previous) {
      progressSamples.set(task.id, { progress, at: now });
      values[task.id] = null;
      continue;
    }
    if (progress > previous.progress) {
      const seconds = Math.max(.1, (now - previous.at) / 1000);
      const observed = (progress - previous.progress) / seconds;
      const rate = previous.rate ? previous.rate * .65 + observed * .35 : observed;
      progressSamples.set(task.id, { progress, at: now, rate });
      values[task.id] = rate > 0 ? (100 - progress) / rate : null;
    }
  }
  etaSeconds.value = values;
}

function clearPoll() {
  if (timer !== undefined) window.clearTimeout(timer);
  timer = undefined;
}
function schedulePoll() {
  clearPoll();
  if (hasActiveImports(tasks.value)) timer = window.setTimeout(() => void pollActiveTasks(), 1500);
}
async function pollActiveTasks() {
  const next = await loadImportTasks();
  const wasActive = hasActiveImports(tasks.value);
  updateEta(next);
  tasks.value = next;
  if (hasActiveImports(next)) schedulePoll();
  else if (wasActive) documents.value = await loadDocuments(search.value);
}
async function refresh() {
  clearPoll();
  const [nextTasks, nextDocuments] = await Promise.all([loadImportTasks(), loadDocuments(search.value)]);
  updateEta(nextTasks);
  tasks.value = nextTasks;
  documents.value = nextDocuments;
  schedulePoll();
}
async function upload(file: File, documentType = "教材") {
  uploading.value = true;
  uploadProgress.value = 0;
  uploadName.value = file.name;
  error.value = "";
  try {
    await uploadDocument(file, documentType, (percent) => { uploadProgress.value = percent; });
    uploadProgress.value = 100;
    await refresh();
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "资料导入失败";
  } finally {
    uploading.value = false;
  }
}

const extractionPercent = (task: ImportTask) => Math.max(0, Math.min(100, task.extraction_progress || 0));
const extractionLabel = (task: ImportTask) => ({
  pending: "待处理",
  running: `${extractionPercent(task)}%`,
  completed: "已归并",
  partial: "部分归并",
  needs_review: "待核对",
  skipped: "待重新归并",
  failed: "失败",
} as Record<string, string>)[task.extraction_status] || "待处理";
const taskStatusLabel = (status: string) => ({
  pending: "等待中", running: "处理中", completed: "已完成", failed: "失败", cancelled: "已取消",
} as Record<string, string>)[status] || "等待中";
const documentStatusLabel = (status: string) => ({
  pending: "待处理", running: "处理中", completed: "已完成", failed: "失败", partial: "部分完成", skipped: "已跳过",
} as Record<string, string>)[status] || "待处理";
const etaLabel = (task: ImportTask) => {
  if (task.extraction_status !== "running") return "";
  const seconds = etaSeconds.value[task.id];
  if (seconds == null) return "正在估算剩余时间";
  if (seconds < 90) return `预计剩余约 ${Math.max(5, Math.ceil(seconds / 5) * 5)} 秒`;
  return `预计剩余约 ${Math.ceil(seconds / 60)} 分钟`;
};
const extractionProgressStatus = (task: ImportTask) => task.extraction_status === "failed"
  ? "exception"
  : task.extraction_status === "completed" ? "success" : task.extraction_status === "running" ? "active" : "normal";

async function choose(event: Event) {
  const files = (event.target as HTMLInputElement).files;
  if (files) for (const file of Array.from(files)) await upload(file);
  (event.target as HTMLInputElement).value = "";
}
async function dropFiles(event: DragEvent) {
  const files = Array.from(event.dataTransfer?.files || []);
  for (const file of files) await upload(file);
}
async function importDemo() {
  const response = await fetch("/demo/数据结构讲义.md");
  const blob = await response.blob();
  await upload(new File([blob], "数据结构讲义.md", { type: "text/markdown" }));
}
async function cancel(id: number) { await cancelImportTask(id); await refresh(); }

watch(() => route.query.search, (value) => {
  const next = String(value || "");
  if (next !== search.value) { search.value = next; void refresh(); }
});
onMounted(() => void refresh());
onBeforeUnmount(clearPoll);
</script>

<template>
  <div class="page-stack" data-testid="page-data-center">
    <header class="page-heading">
      <div><p class="eyebrow">本地解析与引用</p><h1>资料中心</h1><p>支持 PDF、DOCX、TXT、Markdown、HTML、CSV 和 XLSX，扫描版 PDF 会自动进行本地中文 OCR。</p></div>
      <div class="heading-actions"><a-button @click="importDemo"><FileCheck2 :size="15" />导入示例讲义</a-button><a-button type="primary" :loading="uploading" @click="input?.click()"><FileUp :size="15" />选择文件</a-button><input ref="input" type="file" name="learning-materials" multiple hidden accept=".pdf,.docx,.txt,.md,.html,.csv,.xlsx" aria-label="选择学习资料" @change="choose" /></div>
    </header>
    <a-alert v-if="error" type="error" show-icon :message="error"><template #action><a-button size="small" @click="input?.click()">重试</a-button></template></a-alert>
    <button type="button" class="import-drop" @click="input?.click()" @dragover.prevent @drop.prevent="dropFiles"><FolderOpen :size="28" /><strong>拖入资料，或点击选择文件</strong><span>不设固定大小上限 · 受本机磁盘空间约束 · 扫描教材自动 OCR</span></button>
    <section v-if="uploading" class="work-panel upload-progress-panel" aria-live="polite"><header><div><h2>正在上传</h2><span>{{ uploadName }}</span></div><strong>{{ uploadProgress }}%</strong></header><a-progress :percent="uploadProgress" status="active" /></section>

    <section class="work-panel">
      <header><div><h2>导入任务</h2><span>文件上传、OCR/文本解析、索引与 Agent 语义归并</span></div><a-button size="small" @click="refresh"><RefreshCw :size="14" />刷新</a-button></header>
      <a-empty v-if="!tasks.length" description="还没有导入任务" />
      <div v-else class="import-tasks">
        <article v-for="task in tasks" :key="task.id">
          <div class="file-kind">{{ task.filename.split(".").pop()?.toUpperCase() }}</div>
          <div><strong>{{ task.filename }}</strong><p>{{ task.stage }} · {{ taskStatusLabel(task.status) }}<template v-if="etaLabel(task)"> · {{ etaLabel(task) }}</template></p>
            <div class="pipeline-progress">
              <label><span>OCR / 文本解析</span><b>{{ task.parse_progress }}%</b><a-progress :percent="task.parse_progress" :show-info="false" :status="task.status === 'failed' ? 'exception' : task.parse_progress === 100 ? 'success' : 'active'" size="small" /></label>
              <label><span>本地索引</span><b>{{ task.index_progress }}%</b><a-progress :percent="task.index_progress" :show-info="false" :status="task.status === 'failed' ? 'exception' : task.index_progress === 100 ? 'success' : 'active'" size="small" /></label>
              <label><span>Agent 语义归并</span><b>{{ extractionLabel(task) }}</b><a-progress :percent="extractionPercent(task)" :show-info="false" :status="extractionProgressStatus(task)" size="small" /></label>
            </div>
          </div>
          <span :class="['import-status', task.status]">{{ taskStatusLabel(task.status) }}</span>
          <div class="import-task-actions"><a-button v-if="task.agent_run_id" size="small" :href="`#/agent-trace?run=${task.agent_run_id}`" title="查看 Agent 轨迹"><ListTree :size="14" />查看轨迹</a-button><button v-else-if="task.status === 'running' || task.status === 'pending'" class="icon-button" title="取消" aria-label="取消导入任务" @click="cancel(task.id)"><X :size="15" /></button></div>
        </article>
      </div>
    </section>

    <section class="work-panel">
      <header><div><h2>本地文档</h2><span>{{ documents.length }} 份资料</span></div><a-input v-model:value="search" name="document-search" aria-label="搜索本地文档" placeholder="搜索文档…" style="width: 220px" @press-enter="refresh"><template #prefix><Search :size="14" /></template></a-input></header>
      <a-empty v-if="!documents.length" description="导入完成的资料会显示在这里" />
      <div v-else class="document-list">
        <article v-for="doc in documents" :key="doc.id"><FileCheck2 :size="18" /><div><strong>{{ doc.title }}</strong><p>{{ doc.document_type }} · {{ Math.max(1, Math.round(doc.size / 1024)) }} KB · {{ new Intl.DateTimeFormat("zh-CN", { dateStyle: "short", timeStyle: "short" }).format(new Date(doc.created_at)) }}</p></div><span>{{ documentStatusLabel(doc.parse_status) }} / {{ documentStatusLabel(doc.index_status) }}</span><a-button v-if="doc.course_id" size="small" :href="`#/courses/${doc.course_id}/workspace`">打开</a-button><span v-else class="document-scope">跨课程原文</span></article>
      </div>
    </section>
  </div>
</template>
