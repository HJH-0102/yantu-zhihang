<script setup lang="ts">
import { onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { Bug, CalendarPlus, RefreshCw, Stethoscope } from "lucide-vue-next";
import { api } from "@/services/api";
interface Wrong {
  id: number;
  question: {
    stem: string;
    answer: string;
    explanation: string;
    source_year: number;
  };
  error_type: string;
  root_cause: string;
  review_status: string;
  next_review_at: string;
  wrong_count: number;
}
const items = ref<Wrong[]>([]);
const router = useRouter();
const loading = ref(true);
const selected = ref<Wrong | null>(null);
const diagnosis = ref<any>(null);
const diagnosing = ref(false);
const diagnosisError = ref("");
function selectWrong(item: Wrong) {
  selected.value = item;
  diagnosis.value = null;
  diagnosisError.value = "";
}
async function load() {
  loading.value = true;
  try {
    items.value = (await api.get("/wrong-records")).data;
  } finally {
    loading.value = false;
  }
}
async function diagnose(item: Wrong) {
  if (diagnosing.value) return;
  selectWrong(item);
  diagnosing.value = true;
  try {
    const result = (await api.post(`/wrong-records/${item.id}/diagnose`, undefined, { timeout: 75_000 })).data;
    if (selected.value?.id !== item.id) return;
    diagnosis.value = result;
    item.root_cause = result.root_cause;
  } catch {
    if (selected.value?.id === item.id) {
      diagnosisError.value = "AI 诊断未完成，请检查模型服务配置后重试。未生成替代诊断。";
    }
  } finally {
    diagnosing.value = false;
  }
}
async function remediate() {
  const result = (await api.post("/wrong-records/generate-remediation-plan"))
    .data;
  aModal.success({
    title: "补救计划已创建",
    content: `已创建 ${result.created_task_ids.length} 个任务，可在备考计划中查看。`,
  });
}
async function reviewed(item: Wrong) {
  await api.post(`/wrong-records/${item.id}/review`, { passed: true });
  await load();
}
function openCodeLab() {
  if (!selected.value || !diagnosis.value) return;
  localStorage.setItem("yantu.free-code-draft", JSON.stringify({
    language: "python",
    goal: `用代码验证并修正错题根因：${diagnosis.value.root_cause}`,
    stdin: "",
    source: "# 根据错题目标编写最小可验证代码\n",
  }));
  void router.push("/code-lab?mode=free");
}
onMounted(() => void load());
import { Modal as aModal } from "ant-design-vue";
</script>
<template>
  <div class="page-stack wrong-book-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">错题学习记录</p>
        <h1>错题医生</h1>
        <p>按根因归类，复测结果会改变错题状态并影响画像。</p>
      </div>
      <a-button type="primary" @click="remediate"
        ><CalendarPlus :size="15" />生成补救计划</a-button
      >
    </header>
    <a-skeleton v-if="loading" active /><a-empty
      v-else-if="!items.length"
      description="暂时没有错题"
      ><a-button href="#/questions">去练习</a-button></a-empty
    >
    <section v-else class="wrong-layout">
      <div class="wrong-list">
        <article
          v-for="item in items"
          :key="item.id"
          :class="{ active: selected?.id === item.id }"
          @click="selectWrong(item)"
        >
          <div>
            <span>{{ item.error_type }}</span
            ><span>错误 {{ item.wrong_count }} 次</span>
          </div>
          <h2>{{ item.question.stem }}</h2>
          <p>{{ item.root_cause }}</p>
          <footer>
            <small
              >{{ item.question.source_year }} · 下次复习
              {{ new Date(item.next_review_at).toLocaleDateString() }}</small
            ><a-button
              size="small"
              :loading="diagnosing && selected?.id === item.id"
              :disabled="diagnosing"
              @click.stop="diagnose(item)"
              ><Stethoscope :size="14" />AI 诊断</a-button
            >
          </footer>
        </article>
      </div>
      <aside>
        <template v-if="diagnosis"
          ><div class="diagnosis-icon"><Bug :size="20" /></div>
          <h2>可能错因分析</h2>
          <span>AI 辅助分析 · {{ diagnosis.model }} · 需通过后续作答验证</span>
          <dl>
            <div>
              <dt>表面错误</dt>
              <dd>{{ diagnosis.surface_error }}</dd>
            </div>
            <div>
              <dt>可能原因</dt>
              <dd>{{ diagnosis.root_cause }}</dd>
            </div>
            <div>
              <dt>建议复习的基础概念</dt>
              <dd>{{ diagnosis.missing_prerequisites.join("、") }}</dd>
            </div>
            <div>
              <dt>建议练习</dt>
              <dd>{{ diagnosis.suggested_practice_count }} 道同类题</dd>
            </div>
            <div v-if="diagnosis.evidence?.length">
              <dt>作答依据</dt>
              <dd v-for="(evidence, index) in diagnosis.evidence" :key="index">{{ evidence }}</dd>
            </div>
            <div v-if="diagnosis.practice_suggestion">
              <dt>练习方向</dt>
              <dd>{{ diagnosis.practice_suggestion }}</dd>
            </div>
          </dl>
          <a-button v-if="diagnosis.needs_code_lab" block @click="openCodeLab">进入对应代码实验</a-button
          ><a-button
            type="primary"
            block
            @click="selected && reviewed(selected)"
            ><RefreshCw :size="14" />标记复测通过</a-button
          ></template
        ><a-alert v-else-if="diagnosisError" type="error" :message="diagnosisError" show-icon />
        <a-empty v-else :description="diagnosing ? '正在请求 AI 分析，请稍候' : '选择一条错题开始诊断'" />
      </aside>
    </section>
  </div>
</template>
