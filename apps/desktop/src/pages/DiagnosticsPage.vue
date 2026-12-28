<script setup lang="ts">
import { onMounted, ref } from "vue";
import {
  Archive,
  CheckCircle2,
  Database,
  Download,
  Gauge,
  HardDrive,
  RefreshCw,
  Stethoscope,
} from "lucide-vue-next";
import { api } from "@/services/api";
const diagnostics = ref<any>(null);
const environment = ref<any>(null);
const quality = ref<{ generated_at: string; items: Array<{ label: string; passed: number; total: number; percent: number | null; description: string }> } | null>(null);
const busy = ref("");
const result = ref("");
async function load() {
  [diagnostics.value, environment.value, quality.value] = await Promise.all([
    (await api.get("/system/diagnostics")).data,
    (await api.get("/code/environment")).data,
    (await api.get("/system/quality-metrics")).data,
  ]);
}
async function action(name: string, url: string) {
  busy.value = name;
  try {
    const data = (await api.post(url)).data;
    result.value = `${name}完成：${data.path || data.detail || data.message || data.status}`;
  } catch (e) {
    result.value = `${name}失败：${e instanceof Error ? e.message : "未知错误"}`;
  } finally {
    busy.value = "";
  }
}
onMounted(() => void load());
</script>
<template>
  <div class="page-stack" data-testid="page-diagnostics">
    <header class="page-heading">
      <div>
        <p class="eyebrow">系统维护与数据安全</p>
        <h1>系统诊断</h1>
        <p>诊断包、备份和导出均不包含 API Key。</p>
      </div>
      <a-button @click="load"><RefreshCw :size="14" />刷新</a-button>
    </header>
    <a-alert
      v-if="result"
      type="info"
      show-icon
      :message="result"
      closable
      @close="result = ''"
    />
    <section class="diagnostic-grid">
      <article>
        <Database :size="20" />
        <div>
          <span>本地数据库</span
          ><strong>{{ diagnostics?.database || "检查中" }}</strong
          ><small>{{ diagnostics?.data_dir }}</small>
        </div>
        <CheckCircle2 :size="17" class="healthy" />
      </article>
      <article>
        <Stethoscope :size="20" />
        <div>
          <span>本地服务</span><strong>运行中</strong
          ><small>v{{ diagnostics?.backend_version }}</small>
        </div>
        <CheckCircle2 :size="17" class="healthy" />
      </article>
      <article>
        <HardDrive :size="20" />
        <div>
          <span>Python Runner</span
          ><strong>{{
            environment?.python.available ? "可用" : "不可用"
          }}</strong
          ><small>{{ environment?.python.version }}</small>
        </div>
        <CheckCircle2 :size="17" class="healthy" />
      </article>
      <article>
        <Archive :size="20" />
        <div>
          <span>语义索引</span><strong>已就绪</strong
          ><small>本地关键词 + 语义索引</small>
        </div>
        <CheckCircle2 :size="17" class="healthy" />
      </article>
    </section>
    <section class="quality-metrics-section" aria-labelledby="quality-metrics-title">
      <header>
        <div><Gauge :size="18" /><strong id="quality-metrics-title">学习闭环质量</strong></div>
        <span>基于当前本地数据实时计算</span>
      </header>
      <div class="quality-metrics-grid">
        <article v-for="item in quality?.items || []" :key="item.label">
          <div><strong>{{ item.percent === null ? "--" : `${item.percent}%` }}</strong><span>{{ item.label }}</span></div>
          <p>{{ item.description }}</p>
          <small>{{ item.total ? `${item.passed} / ${item.total}` : "暂无样本" }}</small>
        </article>
      </div>
    </section>
    <section class="maintenance-list">
      <article>
        <div>
          <Archive :size="18" /><span
            ><strong>备份本地数据</strong
            ><small>使用 SQLite 一致性快照，排除密钥。</small></span
          >
        </div>
        <a-button
          :loading="busy === '备份'"
          @click="action('备份', '/settings/backup')"
          >立即备份</a-button
        >
      </article>
      <article>
        <div>
          <Download :size="18" /><span
            ><strong>导出业务数据</strong
            ><small>生成可审计 JSON，不包含安全存储。</small></span
          >
        </div>
        <a-button
          :loading="busy === '导出'"
          @click="action('导出', '/settings/export')"
          >导出</a-button
        >
      </article>
      <article>
        <div>
          <Stethoscope :size="18" /><span
            ><strong>导出诊断包</strong
            ><small>日志会脱敏，仅保留最近片段。</small></span
          >
        </div>
        <a-button
          :loading="busy === '诊断包'"
          @click="action('诊断包', '/system/export-diagnostics')"
          >生成诊断包</a-button
        >
      </article>
      <article>
        <div>
          <Database :size="18" /><span
            ><strong>数据库完整性检查</strong
            ><small>运行 SQLite integrity_check。</small></span
          >
        </div>
        <a-button
          :loading="busy === '数据库检查'"
          @click="action('数据库检查', '/system/repair-database')"
          >开始检查</a-button
        >
      </article>
      <article>
        <div>
          <RefreshCw :size="18" /><span
            ><strong>重建本地索引</strong
            ><small>不删除原始文档和结构化数据。</small></span
          >
        </div>
        <a-button
          :loading="busy === '重建索引'"
          @click="action('重建索引', '/settings/rebuild-index')"
          >重建</a-button
        >
      </article>
    </section>
    <a-alert
      type="warning"
      show-icon
      message="本地代码运行不等于高安全级沙箱"
      :description="environment?.security_notice"
    />
  </div>
</template>
