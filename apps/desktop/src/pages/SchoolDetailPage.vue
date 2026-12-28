<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRoute } from "vue-router";
import { api } from "@/services/api";
import { message } from "ant-design-vue";
import type { SchoolProgram } from "@/stores/schools";
const route = useRoute();
const item = ref<SchoolProgram | null>(null);
const loading = ref(true);
const setting = ref(false);
const isTarget = ref(false);
const impactOpen = ref(false);
const impact = ref<{ changed_tasks: number; added_scopes: string[]; removed_scopes: string[] } | null>(null);
async function load() {
  try {
    const [program, target] = await Promise.all([
      api.get(`/programs/${route.params.programId}`),
      api.get("/target-school/impact"),
    ]);
    item.value = program.data;
    isTarget.value = target.data.target_program_id === Number(route.params.programId);
  } finally {
    loading.value = false;
  }
}
async function setTarget() {
  if (!item.value || isTarget.value) return;
  setting.value = true;
  try {
    const result = (await api.post("/target-school", { program_id: item.value.id })).data;
    isTarget.value = true;
    impact.value = result.plan_impact;
    impactOpen.value = true;
    message.success("目标院校已更新");
  } finally {
    setting.value = false;
  }
}
onMounted(() => void load());
</script>
<template>
  <div class="page-stack">
    <a-skeleton v-if="loading" active /><template v-else-if="item"
      ><header class="page-heading">
        <div>
          <p class="eyebrow">院校数据 · {{ item.latest.year }}</p>
          <h1>{{ item.school_name }} · {{ item.program_name }}</h1>
          <p>
            {{ item.college }} · {{ item.program_code }} ·
            {{ item.degree_type }}
          </p>
        </div>
        <a-button type="primary" :loading="setting" :disabled="isTarget" @click="setTarget">{{ isTarget ? "当前目标" : "设置目标" }}</a-button>
      </header>
      <section class="detail-metrics">
        <div>
          <span>最新分数线</span><strong>{{ item.latest.score_line }}</strong>
        </div>
        <div>
          <span>计划招生</span
          ><strong>{{ item.latest.planned_enrollment }}</strong>
        </div>
        <div>
          <span>复试权重</span
          ><strong>{{ item.latest.interview_weight * 100 }}%</strong>
        </div>
        <div>
          <span>数据完整度</span
          ><strong
            >{{ Math.round(item.latest.completeness_score * 100) }}%</strong
          >
        </div>
      </section>
      <section class="work-panel">
        <h2>历年数据与来源</h2>
        <a-table
          :data-source="item.yearly_records"
          :pagination="false"
          :columns="[
            { title: '年份', dataIndex: 'year' },
            { title: '分数线', dataIndex: 'score_line' },
            { title: '计划招生', dataIndex: 'planned_enrollment' },
            { title: '实际招生', dataIndex: 'actual_enrollment' },
            { title: '推免', dataIndex: 'recommendation_exemption_count' },
            {
              title: '来源',
              dataIndex: 'source_id',
              customRender: ({ text }: any) => `#${text}`,
            },
          ]"
        />
      </section>
      <a-alert
        type="warning"
        show-icon
        message="数据核对提醒"
        description="分数线与招生信息可能调整，报考时请核对目标院校官方最新通知。"
    />
      <a-modal v-model:open="impactOpen" title="目标已更新" :footer="null">
        <a-alert type="success" show-icon message="招生项目已写入本地目标" description="计划不会被直接改写，涉及范围变化会先由用户确认。" />
        <a-descriptions v-if="impact" :column="1" bordered size="small" style="margin-top:14px">
          <a-descriptions-item label="可能影响任务">{{ impact.changed_tasks }} 项</a-descriptions-item>
          <a-descriptions-item label="新增范围">{{ impact.added_scopes.join("、") || "无" }}</a-descriptions-item>
          <a-descriptions-item label="移除范围">{{ impact.removed_scopes.join("、") || "无" }}</a-descriptions-item>
        </a-descriptions>
        <a-button type="primary" block href="#/plan" style="margin-top:14px">查看备考计划</a-button>
      </a-modal>
    </template>
  </div>
</template>
