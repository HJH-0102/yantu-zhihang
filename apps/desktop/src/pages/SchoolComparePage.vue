<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/services/api";
import { message } from "ant-design-vue";
import type { SchoolProgram } from "@/stores/schools";
const route = useRoute();
const items = ref<SchoolProgram[]>([]);
const loading = ref(true);
const error = ref("");
async function load() {
  const ids = String(route.query.ids || "1,2")
    .split(",")
    .map(Number)
    .filter(Boolean)
    .slice(0, 4);
  try {
    items.value = (
      await api.post("/school-compare", { program_ids: ids })
    ).data.items;
  } catch (e) {
    error.value = e instanceof Error ? e.message : "对比加载失败";
  } finally {
    loading.value = false;
  }
}
onMounted(() => void load());
function exportCompare() {
  if (!items.value.length) return;
  const escape = (value: unknown) => `"${String(value ?? "").replaceAll('"', '""')}"`;
  const header = ["比较项", ...items.value.map((item) => `${item.school_name}·${item.program_name}`)];
  const body = rows.map((row) => [row[0], ...items.value.map((item) => row[1](item))]);
  const csv = [header, ...body].map((row) => row.map(escape).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff", csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = `院校专业对比-${new Date().toISOString().slice(0, 10)}.csv`;
  link.click();
  URL.revokeObjectURL(url);
  message.success("对比表已导出");
}
const rows = [
  ["地区", (p: SchoolProgram) => `${p.province} ${p.city}`],
  ["专业", (p: SchoolProgram) => p.program_name],
  [
    "近三年分数线",
    (p: SchoolProgram) =>
      p.yearly_records.map((r) => `${r.year}: ${r.score_line}`).join(" / "),
  ],
  [
    "招生人数",
    (p: SchoolProgram) =>
      p.yearly_records.map((r) => r.planned_enrollment).join(" / "),
  ],
  ["学费", (p: SchoolProgram) => `¥${p.latest.tuition}/年`],
  ["学制", (p: SchoolProgram) => `${p.latest.duration_years} 年`],
  ["复试权重", (p: SchoolProgram) => `${p.latest.interview_weight * 100}%`],
  [
    "机试",
    (p: SchoolProgram) => (p.latest.machine_test_required ? "需要" : "未标明"),
  ],
  [
    "完整度",
    (p: SchoolProgram) => `${Math.round(p.latest.completeness_score * 100)}%`,
  ],
] as const;
</script>
<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <p class="eyebrow">最多 4 项</p>
        <h1>院校专业对比</h1>
        <p>所有字段展示年份和来源，报考前请核对官方最新通知。</p>
      </div>
      <a-button :disabled="!items.length" @click="exportCompare">导出对比</a-button>
    </header>
    <a-alert v-if="error" type="error" :message="error" /><a-skeleton
      v-if="loading"
      active
    /><a-empty v-else-if="!items.length" description="请先从择校结果加入对比" />
    <div v-else class="compare-table">
      <div class="compare-row compare-head">
        <strong>比较项</strong>
        <div v-for="item in items" :key="item.id">
          <strong>{{ item.school_name }}</strong
          ><small
            >{{ item.latest.year }} · 来源 #{{ item.latest.source_id }}</small
          >
        </div>
      </div>
      <div v-for="row in rows" :key="row[0]" class="compare-row">
        <strong>{{ row[0] }}</strong>
        <div v-for="item in items" :key="item.id">{{ row[1](item) }}</div>
      </div>
    </div>
  </div>
</template>
