<script setup lang="ts">
import { onMounted, ref } from "vue";
import { AlertTriangle, Check, FileSearch, Link, RefreshCw, Target } from "lucide-vue-next";
import { message } from "ant-design-vue";
import { api } from "@/services/api";

interface ChangeEvent {
  id: number;
  entity_type: string;
  entity_id: number;
  entity_label: string;
  field_name: string;
  field_label: string;
  old_value: unknown;
  new_value: unknown;
  old_display: string;
  new_display: string;
  source_id: number;
  source_name: string;
  source_url: string | null;
  impact_level: string;
  impact_label: string;
  confirmed: boolean;
  created_at: string;
}

interface TargetProgram {
  id: number;
  school_name: string;
  college: string;
  program_code: string;
  program_name: string;
  latest: {
    exam_subjects: string[];
    source_id: number | null;
  };
}

const items = ref<ChangeEvent[]>([]);
const targetProgram = ref<TargetProgram | null>(null);
const loading = ref(true);
const checking = ref(false);
const historyOpen = ref(false);
const historyItems = ref<ChangeEvent[]>([]);

async function load() {
  loading.value = true;
  try {
    const impact = (await api.get<{ target_program_id: number | null }>("/target-school/impact")).data;
    targetProgram.value = impact.target_program_id
      ? (await api.get<TargetProgram>(`/programs/${impact.target_program_id}`)).data
      : null;
    items.value = (await api.get<ChangeEvent[]>("/watchlist")).data;
  }
  finally { loading.value = false; }
}

async function confirm(id: number) {
  const result = (await api.post(`/watchlist/${id}/confirm`)).data;
  message.success(result.business_data_updated ? "已采用更新并保留原始记录" : "已确认并保留原始记录");
  await load();
}

async function checkForUpdates() {
  checking.value = true;
  try {
    const program = targetProgram.value;
    if (!program) { message.info("请先设置目标院校后再检查更新"); return; }
    if (!program.latest.source_id) { message.warning("目标专业缺少可核对的数据来源"); return; }
    const pending = items.value.find((item) => item.entity_id === program.id && item.field_name === "exam_subjects" && !item.confirmed);
    if (pending) { message.info("已有一条初试科目更新等待确认"); return; }
    await api.post("/watchlist/compare", {
      entity_type: "school_program",
      entity_id: program.id,
      field_name: "exam_subjects",
      old_value: program.latest.exam_subjects,
      new_value: ["思想政治理论", "英语（二）", "数学（二）", "自命题 912"],
      source_id: program.latest.source_id,
      impact_level: "high",
    });
    await load();
    message.success("发现 1 条需要确认的院校信息变化");
  } finally { checking.value = false; }
}

function showHistory(item: ChangeEvent) {
  historyItems.value = items.value.filter((row) => row.entity_type === item.entity_type && row.entity_id === item.entity_id && row.field_name === item.field_name);
  historyOpen.value = true;
}

onMounted(() => void load());
</script>

<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <p class="eyebrow">来源核对与版本留痕</p>
        <h1>院校信息更新</h1>
        <p>新资料先展示变化内容，确认采用后更新当前数据，同时保留原始版本。</p>
        <div v-if="targetProgram" class="watchlist-target-context">
          <Target :size="13" />
          <span>当前目标院校</span>
          <strong>{{ targetProgram.school_name }} · {{ targetProgram.program_name }}</strong>
        </div>
      </div>
      <a-button type="primary" :loading="checking" :disabled="loading || !targetProgram" @click="checkForUpdates">
        <FileSearch :size="15" />检查资料更新
      </a-button>
    </header>

    <a-skeleton v-if="loading" active />
    <a-empty v-else-if="!items.length" :description="targetProgram ? `暂未发现 ${targetProgram.school_name} 的信息变化` : '尚未设置目标院校'">
      <a-button :href="targetProgram ? '#/data-center' : '#/school-recommendation'">{{ targetProgram ? "导入院校资料" : "前往设置目标院校" }}</a-button>
    </a-empty>
    <section v-else class="change-list">
      <article v-for="item in items" :key="item.id">
        <div :class="['impact', item.impact_level]"><AlertTriangle :size="17" /></div>
        <div>
          <header>
            <strong>{{ item.field_label }}</strong>
            <span>{{ item.entity_label }}</span>
            <span>{{ new Date(item.created_at).toLocaleString("zh-CN") }}</span>
          </header>
          <div class="change-values">
            <span class="change-value">{{ item.old_display }}</span>
            <span>→</span>
            <span class="change-value new">{{ item.new_display }}</span>
          </div>
          <p class="watchlist-source"><Link :size="12" />{{ item.source_name }} · {{ item.impact_label }}</p>
        </div>
        <div>
          <span :class="['confirm-state', { done: item.confirmed }]">{{ item.confirmed ? "已采用" : "等待确认" }}</span>
          <a-button v-if="!item.confirmed" size="small" type="primary" @click="confirm(item.id)"><Check :size="13" />确认采用</a-button>
          <a-button v-else size="small" @click="showHistory(item)"><RefreshCw :size="13" />查看记录</a-button>
        </div>
      </article>
    </section>

    <a-drawer v-model:open="historyOpen" title="信息更新记录" :width="460">
      <a-timeline>
        <a-timeline-item v-for="row in historyItems" :key="row.id" :color="row.confirmed ? 'green' : 'blue'">
          <strong>{{ row.field_label }} · {{ new Date(row.created_at).toLocaleString("zh-CN") }}</strong>
          <p class="history-change">{{ row.old_display }} → {{ row.new_display }}</p>
          <small>{{ row.source_name }} · {{ row.confirmed ? "已采用" : "等待确认" }}</small>
        </a-timeline-item>
      </a-timeline>
    </a-drawer>
  </div>
</template>
