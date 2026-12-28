<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRouter } from "vue-router";
import { message } from "ant-design-vue";
import { api } from "@/services/api";
import { majorSelectOptions, targetRegionOptions } from "@/constants/schoolPreferences";
const router = useRouter();
const step = ref(0);
const profile = ref({
  nickname: "小研",
  year: 2027,
  major: "计算机专业",
  target: "计算机技术",
  regions: ["华南"],
  hours: 5,
});
const steps = ["欢迎", "基本情况", "目标偏好", "能力自评", "AI 服务", "完成"];
let saveTimer = 0;
onMounted(async () => {
  try {
    const settings = (await api.get<Record<string, unknown>>("/settings")).data;
    const draft = settings["onboarding.draft"] as
      { step?: number; profile?: typeof profile.value } | undefined;
    if (draft?.profile) {
      const legacyRegion = (draft.profile as typeof profile.value & { region?: string }).region;
      profile.value = { ...profile.value, ...draft.profile, regions: draft.profile.regions || (legacyRegion ? [legacyRegion] : ["华南"]) };
    }
    if (typeof draft?.step === "number")
      step.value = Math.min(Math.max(draft.step, 0), steps.length - 1);
  } catch {
    message.warning("向导草稿加载失败，仍可继续配置");
  }
});
watch(
  [step, profile],
  () => {
    window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(
      () =>
        void api.put("/settings", {
          values: {
            "onboarding.draft": { step: step.value, profile: profile.value },
          },
        }),
      350,
    );
  },
  { deep: true },
);
onBeforeUnmount(() => window.clearTimeout(saveTimer));
async function finish(): Promise<void> {
  const preferences = (await api.get("/settings/preferences")).data;
  await api.put("/settings/preferences", {
    ...preferences,
    target_major: profile.value.target,
    target_regions: profile.value.regions,
    daily_study_hours: profile.value.hours,
  });
  await api.put("/settings", {
    values: {
      "onboarding.draft": { step: step.value, profile: profile.value },
      "onboarding.completed": true,
    },
  });
  await router.push("/dashboard");
}
</script>
<template>
  <div class="onboarding page-stack">
    <header class="page-heading">
      <div>
        <p class="eyebrow">首次配置</p>
        <h1>建立你的备考目标</h1>
        <p>信息会保存在本机，并随学习记录持续更新。</p>
      </div>
      <span>{{ step + 1 }}/{{ steps.length }}</span>
    </header>
    <a-steps :current="step" :items="steps.map((title) => ({ title }))" />
    <section class="form-surface" data-testid="onboarding-wizard">
      <template v-if="step === 0"
        ><h2>配置本地备考工作台</h2>
        <p>学习记录保存在本机，智能分析与题目校验由专项 Agent 协同完成。</p>
        <a-button type="primary" size="large" @click="step = 1"
          >开始配置</a-button
        ></template
      >
      <template v-else-if="step === 1"
        ><h2>基本情况</h2>
        <a-form layout="vertical"
          ><a-form-item label="昵称"
            ><a-input v-model:value="profile.nickname" /></a-form-item
          ><a-form-item label="考研年份"
            ><a-input-number v-model:value="profile.year" /></a-form-item
          ><a-form-item label="本科专业"
            ><a-input v-model:value="profile.major" /></a-form-item></a-form
      ></template>
      <template v-else-if="step === 2"
        ><h2>目标偏好</h2>
        <a-form layout="vertical"
          ><a-form-item label="目标专业"
            ><a-select v-model:value="profile.target" :options="majorSelectOptions" show-search option-filter-prop="label" /></a-form-item
          ><a-form-item label="目标地区"
            ><a-checkbox-group v-model:value="profile.regions" class="region-option-grid" :options="targetRegionOptions.map((value) => ({ label: value, value }))" /></a-form-item
          ><a-form-item label="每日可学习时长"
            ><a-slider
              v-model:value="profile.hours"
              :min="1"
              :max="12" /></a-form-item></a-form
      ></template>
      <template v-else-if="step === 3"
        ><h2>能力自评</h2>
        <p>初始画像已建立，可在数字分身页查看每项证据并修正。</p>
        <a-progress :percent="64" /><a-progress :percent="58" status="active"
      /></template>
      <template v-else-if="step === 4"
        ><h2>AI 服务</h2>
        <a-alert
          type="success"
          show-icon
          message="Agent 服务已连接"
          description="模型服务用于学习分析、联网补题、代码辅导与复试训练。"
      /></template>
      <template v-else
        ><h2>工作台已经就绪</h2>
        <p>学习画像、课程数据与 Agent 服务已完成初始化。</p>
        <a-result
          status="success"
          title="欢迎，小研"
          sub-title="接下来可以从总览查看今天的学习任务。"
      /></template>
      <footer>
        <a-button :disabled="step === 0" @click="step--">上一步</a-button
        ><a-button v-if="step < 5" type="primary" @click="step++"
          >下一步</a-button
        ><a-button v-else type="primary" @click="finish">进入总览</a-button>
      </footer>
    </section>
  </div>
</template>
