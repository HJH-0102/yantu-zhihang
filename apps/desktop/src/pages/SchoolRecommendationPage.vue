<script setup lang="ts">
import { computed, onMounted, reactive, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  BarChart3,
  Check,
  GitCompareArrows,
  ShieldAlert,
  Star,
  Sparkles,
  Target,
} from "lucide-vue-next";
import { useSchoolsStore } from "@/stores/schools";
import { electronicInformationMajors, targetRegionOptions } from "@/constants/schoolPreferences";

const router = useRouter();
const schools = useSchoolsStore();
const savedFilters = (() => {
  try { return JSON.parse(localStorage.getItem("yantu.schoolRecommendation.filters") || "{}"); }
  catch { return {}; }
})();
const active = ref(localStorage.getItem("yantu.schoolRecommendation.category") || "全部");
const impactOpen = ref(false);
const impact = ref(0);
const majorOptions = electronicInformationMajors.map((major) => ({
  label: `${major.code}  ${major.shortLabel}`,
  value: major.code,
}));
const filters = reactive({
  target_regions: ["华南"],
  school_keyword: "",
  major_code: "085404",
  major_keyword: "计算机技术",
  degree_type: "专硕",
  study_mode: "全日制",
  requires_408: true,
  tuition_limit: 20000,
  expected_score: 330,
  risk_preference: "均衡",
  exclude_school_ids: [],
  data_year: 2026,
  ...savedFilters,
});
const canGenerate = computed(() => Array.isArray(filters.target_regions) && filters.target_regions.length > 0);
const visible = computed(() =>
  active.value === "全部"
    ? schools.recommendations
    : schools.recommendations.filter((item) => item.category === active.value),
);
const counts = computed(() =>
  Object.fromEntries(
    ["冲刺", "稳妥", "保底", "不建议"].map((category) => [
      category,
      schools.recommendations.filter((item) => item.category === category)
        .length,
    ]),
  ),
);
function selectMajor(code: string): void {
  const major = electronicInformationMajors.find((item) => item.code === code);
  if (major) filters.major_keyword = major.value;
}
async function generate(): Promise<void> {
  if (!canGenerate.value) return;
  await schools.recommend(filters);
}
async function setTarget(id: number): Promise<void> {
  const result = await schools.setTarget(id);
  impact.value = result.changed_tasks;
  impactOpen.value = true;
}
function compare(): void {
  void router.push({
    path: "/school-compare",
    query: { ids: schools.selected.join(",") },
  });
}
watch(filters, (value) => localStorage.setItem("yantu.schoolRecommendation.filters", JSON.stringify(value)), { deep: true });
watch(active, (value) => localStorage.setItem("yantu.schoolRecommendation.category", value));
onMounted(() => void Promise.all([canGenerate.value ? generate() : Promise.resolve(), schools.loadFavorites()]));
</script>
<template>
  <div class="page-stack school-page" data-testid="page-school-recommendation">
    <header class="page-heading">
      <div>
        <p class="eyebrow">确定性评分 · 2026 数据</p>
        <h1>智能择校</h1>
        <p>模型只解释确定性评分，院校与年度数据均保存在本地并带来源。</p>
      </div>
      <a-button type="primary" :loading="schools.loading" :disabled="!canGenerate" @click="generate"
        ><Sparkles :size="16" />重新生成</a-button
      >
    </header>
    <section class="recommend-layout">
      <aside class="filter-panel">
        <h2>筛选条件</h2>
        <a-form layout="vertical"
          ><a-form-item label="院校名称"
            ><a-input
              v-model:value="filters.school_keyword"
              placeholder="输入院校名称，可留空查看全部"
              allow-clear /></a-form-item
          ><a-form-item label="专业领域"
            ><a-select
              v-model:value="filters.major_code"
              class="major-field-select"
              popup-class-name="major-field-dropdown"
              :options="majorOptions"
              :show-search="false"
              @change="selectMajor"
            /></a-form-item
          ><a-form-item label="目标地区"
            ><a-checkbox-group v-model:value="filters.target_regions" class="region-option-grid compact" :options="targetRegionOptions.map((value) => ({ label: value, value }))" /></a-form-item
          ><a-form-item label="预计总分"
            ><a-input-number
              v-model:value="filters.expected_score"
              :min="0"
              :max="500"
              style="width: 100%" /></a-form-item
          ><a-form-item label="学费上限"
            ><a-input-number
              v-model:value="filters.tuition_limit"
              :min="0"
              style="width: 100%" /></a-form-item
          ><a-form-item label="数据年份"
            ><a-select
              v-model:value="filters.data_year"
              :options="
                [2026, 2025, 2024].map((v) => ({ label: String(v), value: v }))
              " /></a-form-item
          ><a-form-item
            ><a-checkbox v-model:checked="filters.requires_408"
              >考试科目包含 408</a-checkbox
            ></a-form-item
          ></a-form
        ><p class="recommend-boundary-note">
          <ShieldAlert :size="12" />专业开设关系来自研招网目录；录取数据为本地参考值。
        </p>
      </aside>
      <main class="recommend-results">
        <a-alert
          v-if="schools.error"
          type="error"
          show-icon
          :message="schools.error"
          ><template #action
            ><a-button size="small" @click="generate">重试</a-button></template
          ></a-alert
        >
        <div class="category-tabs">
          <button
            v-for="tab in ['全部', '冲刺', '稳妥', '保底', '不建议']"
            :key="tab"
            :class="{ active: active === tab }"
            @click="active = tab"
          >
            {{ tab }} <span v-if="tab !== '全部'">{{ counts[tab] || 0 }}</span>
          </button>
        </div>
        <a-skeleton
          v-if="schools.loading"
          active
          :paragraph="{ rows: 8 }"
        /><a-empty
          v-else-if="!visible.length"
          description="当前条件没有匹配项目"
          ><a-button
            @click="
              filters.expected_score += 10;
              generate();
            "
            >放宽分数条件</a-button
          ></a-empty
        >
        <div v-else class="school-results">
          <article v-for="item in visible" :key="item.id">
            <div class="school-card-head">
              <div>
                <h2>{{ item.school_name }}</h2>
                <p>
                  {{ item.city }} · {{ item.level }} · {{ item.program_name }}
                  {{ item.program_code }}
                </p>
              </div>
              <span :class="['category', item.category]">{{
                item.category
              }}</span>
            </div>
            <div class="score-strip">
              <div>
                <span>综合适配度</span
                ><strong>{{ Math.round((item.fit_score || 0) * 100) }}</strong>
              </div>
              <div>
                <span>风险指数</span
                ><strong>{{ Math.round((item.risk_score || 0) * 100) }}</strong>
              </div>
              <div>
                <span>建议目标分</span
                ><strong>{{ item.suggested_score }}</strong>
              </div>
              <div>
                <span>数据完整度</span
                ><strong
                  >{{
                    Math.round(item.latest.completeness_score * 100)
                  }}%</strong
                >
              </div>
            </div>
            <div class="school-facts">
              <span>分数线 {{ item.latest.score_line }}</span
              ><span>计划招生 {{ item.latest.planned_enrollment }}</span
              ><span>学费 ¥{{ item.latest.tuition }}/年</span
              ><span
                >{{ item.latest.year }} · 来源 #{{
                  item.latest.source_id
                }}</span
              >
            </div>
            <footer>
              <a-button size="small" :class="{ 'favorite-active': schools.favorites.includes(item.id) }" @click="schools.toggleFavorite(item.id)">
                <Star :size="14" :fill="schools.favorites.includes(item.id) ? 'currentColor' : 'none'" />{{ schools.favorites.includes(item.id) ? "已收藏" : "收藏" }}
              </a-button>
              <a-button size="small" @click="schools.toggleCompare(item.id)"
                ><Check
                  v-if="schools.selected.includes(item.id)"
                  :size="14"
                /><GitCompareArrows v-else :size="14" />{{
                  schools.selected.includes(item.id) ? "已加入对比" : "加入对比"
                }}</a-button
              ><a-button
                size="small"
                @click="
                  router.push(`/schools/${item.school_id}/programs/${item.id}`)
                "
                ><BarChart3 :size="14" />评分组成</a-button
              ><a-button size="small" type="primary" @click="setTarget(item.id)"
                ><Target :size="14" />设置目标</a-button
              >
            </footer>
          </article>
        </div>
      </main>
    </section>
    <button
      v-if="schools.selected.length"
      class="compare-dock"
      @click="compare"
    >
      <GitCompareArrows :size="17" />对比
      {{ schools.selected.length }} 个项目</button
    ><a-modal
      v-model:open="impactOpen"
      title="目标院校已更新"
      ok-text="查看计划差异"
      cancel-text="稍后处理"
      @ok="router.push('/plan')"
      ><p>
        目标已写入本地数据库。该变化将影响
        {{ impact }} 个计划任务，应用前会先显示新增、删除和调整项。
      </p></a-modal
    >
  </div>
</template>
