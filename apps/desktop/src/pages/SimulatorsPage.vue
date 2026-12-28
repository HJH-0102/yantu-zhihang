<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { ChevronLeft, ChevronRight, Pause, Play, RotateCcw } from "lucide-vue-next";
import { api } from "@/services/api";

interface Simulator { type: string; title: string; category: string }
interface SimulatorStep { action?: string; array?: number[]; indices?: number[]; pivot_index?: number; frames?: number[]; process?: string; start?: number; end?: number; [key: string]: unknown }

const simulators = ref<Simulator[]>([]);
const selected = ref<Simulator | null>(null);
const steps = ref<SimulatorStep[]>([]);
const result = ref<unknown>(null);
const current = ref(0);
const playing = ref(false);
const speed = ref(700);
const loading = ref(false);
const error = ref("");
let requestId = 0;
let timer: number | undefined;

const defaults: Record<string, Record<string, unknown>> = {
  quick_sort: { values: [5, 2, 8, 1, 9, 3] },
  merge_sort: { values: [5, 2, 8, 1, 9, 3] },
  bfs: { graph: { A: ["B", "C"], B: ["D"], C: ["D"], D: [] }, start: "A" },
  dijkstra: { graph: { A: [["B", 2], ["C", 5]], B: [["C", 1]], C: [] }, start: "A" },
  round_robin: { bursts: [5, 3, 4], quantum: 2 },
  lru: { reference: [1, 2, 3, 1, 4, 2, 5, 1], frames: 3 },
  cache_mapping: { addresses: [0, 4, 16, 20, 33], block_size: 4, sets: 4 },
  tcp_handshake: {},
};
const actionLabels: Record<string, string> = {
  select_pivot: "选择基准元素",
  swap: "交换元素",
  partition: "完成一轮分区",
  merge: "合并有序区间",
  visit: "访问节点",
  relax: "更新最短路径",
  run: "执行时间片",
  hit: "页面命中",
  fault: "发生缺页",
  map: "映射缓存地址",
  SYN: "发送连接请求",
  "SYN-ACK": "确认并响应连接",
  ACK: "确认建立连接",
};
const step = computed(() => steps.value[current.value] || null);
const actionLabel = computed(() => actionLabels[String(step.value?.action || "")] || "等待运行");
const fieldLabels: Record<string, string> = {
  pivot: "基准值", pivot_index: "基准位置", range: "处理区间", indices: "交换位置",
  node: "当前节点", queue: "待访问队列", visited: "已访问节点", edge: "松弛边",
  distances: "当前距离", process: "当前进程", start: "开始时间", end: "结束时间",
  remaining: "剩余执行时间", page: "访问页", faults: "累计缺页", address: "地址",
  block: "块号", set: "组号", tag: "标记", offset: "块内偏移",
  from: "发送端", to: "接收端", seq: "序列号", ack: "确认号",
};
const details = computed(() => Object.entries(step.value || {}).filter(([key]) => !["action", "array", "frames"].includes(key)));
const inputSummary = computed(() => Object.entries(defaults[selected.value?.type || ""] || {}).map(([key, value]) => `${({ values: "初始序列", graph: "图", start: "起点", bursts: "执行时间", quantum: "时间片", reference: "访问序列", frames: "页框数", addresses: "地址序列", block_size: "块大小", sets: "组数" } as Record<string, string>)[key] || key}：${format(value)}`).join("；") || "客户端与服务端建立连接");
function format(value: unknown): string { return typeof value === "string" ? value : JSON.stringify(value) ?? "—"; }
function summarize(item: SimulatorStep): string {
  return Object.entries(item).filter(([key]) => key !== "action").map(([key, value]) => `${fieldLabels[key] || ({ array: "序列", frames: "页框" } as Record<string, string>)[key] || key} ${format(value)}`).join(" · ");
}
function selectStep(index: number) { pause(); current.value = index; }

async function run(sim = selected.value) {
  if (!sim) return;
  const id = ++requestId;
  selected.value = sim;
  pause();
  current.value = 0;
  steps.value = [];
  result.value = null;
  loading.value = true;
  error.value = "";
  try {
    const response = (await api.post("/simulators/run", { simulator_type: sim.type, parameters: defaults[sim.type] })).data;
    if (id !== requestId) return;
    steps.value = response.steps;
    result.value = response.result;
  } catch {
    if (id === requestId) error.value = "模拟加载失败，请重新运行。";
  } finally {
    if (id === requestId) loading.value = false;
  }
}
function play() {
  if (!steps.value.length) return;
  playing.value = true;
  window.clearInterval(timer);
  timer = window.setInterval(() => {
    if (current.value >= steps.value.length - 1) pause();
    else current.value += 1;
  }, speed.value);
}
function pause() { playing.value = false; window.clearInterval(timer); }
function prev() { pause(); current.value = Math.max(0, current.value - 1); }
function next() { pause(); current.value = Math.min(steps.value.length - 1, current.value + 1); }
function reset() { pause(); current.value = 0; }

onMounted(async () => {
  try {
    simulators.value = (await api.get<Simulator[]>("/simulators")).data;
    if (simulators.value.length) await run(simulators.value[0]);
  } catch { error.value = "模拟器列表加载失败，请刷新页面重试。"; }
});
onBeforeUnmount(pause);
</script>

<template>
  <div class="page-stack simulators-page">
    <header class="page-heading"><div><h1>408 算法与系统模拟器</h1><p>8 个学科实验 · 单步观察状态变化，点击步骤记录回看计算过程。</p></div></header>
    <p v-if="error" class="sim-error" role="alert">{{ error }}</p>
    <section class="simulator-layout">
      <aside aria-label="选择学科实验"><div v-for="category in ['数据结构', '操作系统', '组成原理', '计算机网络']" :key="category" class="sim-category"><h3>{{ category }}</h3><button v-for="sim in simulators.filter((item) => item.category === category)" :key="sim.type" :class="{ active: selected?.type === sim.type }" :aria-pressed="selected?.type === sim.type" @click="run(sim)">{{ sim.title }}</button></div></aside>
      <main>
        <header>
          <div><h2>{{ selected?.title }}</h2><span>步骤 {{ steps.length ? current + 1 : 0 }}/{{ steps.length }}</span></div>
          <div class="sim-controls">
            <button type="button" title="重新运行当前样例" aria-label="重新运行当前样例" :disabled="loading || !selected" @click="run()"><RotateCcw :size="15" /></button>
            <button type="button" title="上一步" aria-label="上一步" :disabled="!steps.length || current === 0" @click="prev"><ChevronLeft :size="15" /></button>
            <button v-if="!playing" type="button" title="播放" aria-label="播放模拟过程" :disabled="!steps.length || current >= steps.length - 1" @click="play"><Play :size="15" /></button>
            <button v-else type="button" title="暂停" aria-label="暂停模拟过程" @click="pause"><Pause :size="15" /></button>
            <button type="button" title="下一步" aria-label="下一步" :disabled="!steps.length || current >= steps.length - 1" @click="next"><ChevronRight :size="15" /></button>
            <button type="button" title="回到首步" aria-label="重置模拟器" :disabled="!steps.length" @click="reset"><RotateCcw :size="15" /></button>
            <a-select v-model:value="speed" style="width: 95px" :options="[{ label: '慢速', value: 1100 }, { label: '正常', value: 700 }, { label: '快速', value: 300 }]" @change="playing && play()" />
          </div>
        </header>
        <div class="sim-body" :aria-busy="loading">
          <p class="sim-input"><strong>输入条件</strong>{{ inputSummary }}</p>
          <section class="sim-current">
            <div class="sim-stage">
              <div class="sim-state-heading"><h3>当前状态</h3><span>{{ loading ? '正在计算…' : actionLabel }}</span></div>
              <div v-if="step?.array || step?.frames" class="array-visual"><div v-for="(value, valueIndex) in (step.array || step.frames)" :key="valueIndex" class="sim-cell"><span :class="{ active: step.indices?.includes(valueIndex) || step.pivot_index === valueIndex || (step.action === 'select_pivot' && Array.isArray(step.range) && step.range[0] === valueIndex) }">{{ value }}</span><small>{{ step.array ? '下标' : '页框' }} {{ valueIndex }}</small></div></div>
              <div v-else-if="step?.process" class="timeline-visual"><strong>{{ step.process }}</strong><span>{{ step.start }} → {{ step.end }}</span></div>
              <div v-else class="state-json"><pre>{{ step ? JSON.stringify(step, null, 2) : (loading ? '正在加载模拟状态…' : '暂无步骤') }}</pre></div>
            </div>
            <section class="sim-details"><h3>本步关键字段</h3><dl><template v-for="[key, value] in details" :key="key"><dt>{{ fieldLabels[key] || key }}</dt><dd>{{ format(value) }}</dd></template></dl><p v-if="!details.length">状态见当前序列。</p><small>下标与区间位置从 0 开始。</small></section>
          </section>
          <section class="sim-history"><header><h3>步骤记录</h3><span>点击任一步回看 · 共 {{ steps.length }} 步</span></header><ol><li v-for="(item, index) in steps" :key="index"><button type="button" :class="{ 'is-current': current === index }" :aria-current="current === index ? 'step' : undefined" @click="selectStep(index)"><span class="sim-step-number">{{ index + 1 }}</span><strong>{{ actionLabels[String(item.action)] || item.action }}</strong><span class="sim-step-summary">{{ summarize(item) }}</span></button></li></ol></section>
        </div>
        <footer><div><span>当前动作 · {{ steps.length ? current + 1 : 0 }}/{{ steps.length }}</span><strong>{{ actionLabel }}</strong></div><div><span>完整计算结果（非当前步骤状态）</span><code>{{ result === null ? '—' : JSON.stringify(result) }}</code></div></footer>
      </main>
    </section>
  </div>
</template>

<style scoped>
.simulators-page { height: calc(100dvh - 156px); min-height: 480px; padding-bottom: 20px; box-sizing: border-box; display: flex; flex-direction: column; gap: 16px; }
.simulators-page .page-heading { flex: none; min-height: 0; margin: 0; }
.simulators-page .page-heading h1 { font-size: var(--type-title-sm); }
.simulators-page .page-heading p { margin-bottom: 0; }
.simulator-layout { flex: 1; min-height: 0; grid-template-columns: 192px minmax(0, 1fr); }
.simulator-layout > aside { min-height: 0; overflow: auto; padding: 16px 8px; }
.sim-category + .sim-category { margin-top: 24px; }
.sim-category h3 { margin: 0 8px 8px; font-size: var(--type-label); color: var(--muted); }
.simulator-layout > main { min-width: 0; min-height: 0; grid-template-rows: auto minmax(0, 1fr) auto; }
.simulator-layout > main > header { gap: 16px; flex-wrap: wrap; padding: 12px 16px; }
.sim-controls { align-items: center; flex-wrap: wrap; }
.sim-controls > button { width: 32px; height: 32px; cursor: pointer; }
.sim-controls > button:disabled { opacity: .4; cursor: not-allowed; }
button:focus-visible { outline: 2px solid var(--blue); outline-offset: 2px; }
.sim-body { min-height: 0; overflow: auto; padding: 16px; display: flex; flex-direction: column; gap: 16px; }
.sim-input { flex: none; margin: 0; font-size: var(--type-body-sm); line-height: 1.6; overflow-wrap: anywhere; color: var(--muted); }
.sim-input strong { color: var(--text); margin-right: 16px; }
.sim-current { display: grid; grid-template-columns: minmax(0, 1fr) minmax(180px, .5fr); border-block: 1px solid var(--line); flex: none; }
.sim-stage { display: flex; flex-direction: column; justify-content: center; align-items: stretch; min-height: clamp(220px, 25vh, 360px); padding: 20px; gap: 24px; border-radius: 0; background: var(--surface-2); }
.sim-state-heading, .sim-history > header { display: flex; justify-content: space-between; align-items: center; gap: 12px; }
.sim-state-heading h3, .sim-details h3, .sim-history h3 { margin: 0; font-size: var(--type-body); }
.sim-state-heading > span, .sim-history > header > span { color: var(--muted); font-size: var(--type-label); }
.array-visual { justify-content: center; flex-wrap: wrap; gap: 12px; margin-block: 8px; }
.sim-cell { text-align: center; }
.sim-cell > span { width: 52px; height: 52px; font-size: var(--type-heading-md); }
.sim-cell small { display: block; margin-top: 8px; color: var(--muted); font-size: var(--type-caption); }
.sim-details { padding: 20px; min-width: 0; border-left: 1px solid var(--line); }
.sim-details dl { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 12px; margin: 16px 0; font-size: var(--type-body-sm); }
.sim-details dt, .sim-details > small, .sim-details > p { color: var(--muted); }
.sim-details dd { margin: 0; overflow-wrap: anywhere; font-variant-numeric: tabular-nums; }
.sim-details > small { font-size: var(--type-caption); }
.sim-history { flex: 1; min-height: 180px; display: flex; flex-direction: column; }
.sim-history > header { padding-bottom: 12px; }
.sim-history ol { flex: 1; min-height: 0; display: grid; grid-auto-rows: minmax(44px, 1fr); overflow: auto; list-style: none; margin: 0; padding: 0; }
.sim-history li + li { border-top: 1px solid var(--line-soft); }
.sim-history button { display: grid; grid-template-columns: 28px 140px minmax(0, 1fr); gap: 12px; align-items: center; width: 100%; min-height: 100%; padding: 12px; background: transparent; border: 0; text-align: left; color: inherit; border-radius: 4px; cursor: pointer; font-size: var(--type-body-sm); }
.sim-history button:hover { background: var(--surface-2); }
.sim-history button.is-current { background: var(--blue-soft); color: var(--blue); }
.sim-step-number { font-variant-numeric: tabular-nums; }
.sim-step-summary { overflow-wrap: anywhere; color: var(--muted); }
.simulator-layout > main > footer { grid-template-columns: minmax(160px, .6fr) minmax(0, 1fr); background: var(--surface); }
.simulator-layout > main > footer > div { padding: 12px 16px; min-width: 0; }
.simulator-layout > main > footer code { overflow-wrap: anywhere; }
.timeline-visual { justify-content: center; }
.timeline-visual span { min-width: 120px; }
.state-json { max-width: none; }
.state-json pre { margin: 0; overflow-wrap: anywhere; }
.sim-error { color: var(--red); margin: 0; }
@media (max-width: 1180px) {
  .simulator-layout { grid-template-columns: 160px minmax(0, 1fr); }
  .sim-current { grid-template-columns: minmax(0, 1fr); }
  .sim-stage { min-height: 180px; }
  .sim-details { border-left: 0; border-top: 1px solid var(--line); }
  .sim-details dl { grid-template-columns: auto minmax(0, 1fr); }
  .sim-history button { grid-template-columns: 24px minmax(0, 1fr); }
  .sim-step-summary { grid-column: 2; }
}
@media (max-width: 760px) {
  .simulators-page { height: auto; min-height: 0; }
  .simulator-layout { display: flex; flex-direction: column; }
  .simulator-layout > aside { max-height: 220px; }
  .simulator-layout > main { display: block; }
  .sim-body { overflow: visible; }
  .simulator-layout > main > footer { grid-template-columns: 1fr; }
}
</style>
