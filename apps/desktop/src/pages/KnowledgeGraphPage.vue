<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import cytoscape, { type Core, type NodeSingular } from "cytoscape";
import { Search, ZoomIn, ZoomOut } from "lucide-vue-next";
import { api } from "@/services/api";
import { typographyPx } from "@/theme/typography";

const route = useRoute();
const graphEl = ref<HTMLElement | null>(null);
const query = ref(String(route.query.q || ""));
const selected = ref<{ id: number; label: string; mastery: number } | null>(null);
const loading = ref(true);
let cy: Core | null = null;

function selectNode(node: NodeSingular) {
  selected.value = {
    id: Number(node.data("point_id")),
    label: String(node.data("label")),
    mastery: Number(node.data("mastery")),
  };
}

function focusPoint(value: string) {
  if (!cy) return;
  cy.elements().unselect();
  const hit = cy.nodes().filter((node) => String(node.data("label")).includes(value));
  if (value && hit.length) {
    cy.fit(hit, 80);
    hit.select();
    selectNode(hit.first() as NodeSingular);
  }
}

async function load() {
  loading.value = true;
  const data = (await api.get(`/courses/${route.params.courseId}/knowledge-graph`)).data;
  await nextTick();
  cy = cytoscape({
    container: graphEl.value,
    elements: [
      ...data.nodes.map((node: Record<string, unknown>) => ({ data: node })),
      ...data.edges.map((edge: Record<string, unknown>) => ({ data: edge })),
    ],
    layout: { name: "cose", animate: false },
    style: [
      {
        selector: "node",
        style: {
          label: "data(label)", "font-size": typographyPx("caption"), "text-wrap": "wrap", "text-max-width": "90px",
          "background-color": (element: NodeSingular) => element.data("mastery") < 55 ? "#ef6a74" : element.data("mastery") < 70 ? "#e6a84a" : "#43c59e",
          color: "#243146", "text-outline-color": "#ffffff", "text-outline-width": "2px",
          width: (element: NodeSingular) => 24 + element.data("importance") * 18,
          height: (element: NodeSingular) => 24 + element.data("importance") * 18,
        },
      },
      {
        selector: "edge",
        style: { width: "1.2px", "line-color": "#94a3b8", "target-arrow-color": "#94a3b8", "target-arrow-shape": "triangle", "curve-style": "bezier" },
      },
      { selector: ":selected", style: { "border-color": "#3269dd", "border-width": "3px" } },
    ],
  });
  cy.on("tap", "node", (event) => selectNode(event.target as NodeSingular));
  focusPoint(query.value);
  loading.value = false;
}

watch(query, focusPoint);
watch(() => route.query.q, (value) => { query.value = String(value || ""); });
onMounted(() => void load());
onBeforeUnmount(() => cy?.destroy());
</script>

<template>
  <div class="page-stack graph-page">
    <header class="page-heading">
      <div><p class="eyebrow">交互式知识网络</p><h1>408 知识图谱</h1><p>颜色表示掌握度，大小表示考试重要度；可缩放、拖动、搜索和打开节点。</p></div>
      <div class="graph-tools">
        <a-input v-model:value="query" placeholder="搜索知识点"><template #prefix><Search :size="14" /></template></a-input>
        <a-button title="放大" @click="cy?.zoom(cy.zoom() * 1.2)"><ZoomIn :size="15" /></a-button>
        <a-button title="缩小" @click="cy?.zoom(cy.zoom() / 1.2)"><ZoomOut :size="15" /></a-button>
      </div>
    </header>
    <section class="graph-surface">
      <a-spin v-if="loading" tip="正在布局知识图谱" />
      <div ref="graphEl" class="cy-container" />
      <aside v-if="selected">
        <span>知识点</span><h2>{{ selected.label }}</h2><a-progress :percent="selected.mastery" />
        <p>点击“进入学习”将在课程工作台打开对应讲义。</p>
        <a-button class="graph-enter-button" type="primary" :href="`#/courses/${route.params.courseId}/workspace?point=${selected.id}&tab=lecture`">进入学习</a-button>
      </aside>
    </section>
  </div>
</template>
