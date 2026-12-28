<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { ArrowRight, Check, ChevronLeft, ChevronRight, Lightbulb, Maximize2, Minimize2 } from "lucide-vue-next";
import type { ReviewDeckSlide } from "@/services/resourceArtifacts";

const props = defineProps<{
  slides: ReviewDeckSlide[];
  subtitle?: string;
  teachingObjective?: string;
}>();

const index = ref(0);
const expanded = ref(false);
const current = computed(() => props.slides[index.value] || null);
const objectiveItems = computed(() => current.value?.bullets.length ? current.value.bullets : current.value?.steps || []);
const visualDuplicatesCopy = computed(() => {
  if (!current.value?.visual.nodes.length) return false;
  if (current.value.visual.nodes.some((node) => node.detail)) return false;
  const copyItems = current.value.steps.length ? current.value.steps : current.value.bullets;
  return copyItems.length > 0
    && copyItems.length === current.value.visual.nodes.length
    && copyItems.every((item, itemIndex) => item === current.value?.visual.nodes[itemIndex]?.label);
});

const sceneLabels: Record<ReviewDeckSlide["type"], string> = {
  cover: "导入",
  objectives: "目标",
  concept: "概念建模",
  process: "过程拆解",
  comparison: "对比辨析",
  example: "示例迁移",
  pitfall: "边界纠偏",
  summary: "知识收束",
  quiz: "迁移自测",
};

function change(next: number) {
  index.value = Math.max(0, Math.min(props.slides.length - 1, next));
}

function handleKeyboard(event: KeyboardEvent) {
  if (event.key === "ArrowLeft") change(index.value - 1);
  if (event.key === "ArrowRight") change(index.value + 1);
  if (event.key === "Escape" && expanded.value) expanded.value = false;
}

watch(() => props.slides, () => {
  if (index.value >= props.slides.length) index.value = 0;
});
</script>

<template>
  <section :class="['review-deck-resource', { expanded }]" tabindex="0" aria-label="复习课件查看器" @keydown="handleKeyboard">
    <header class="deck-toolbar">
      <div>
        <strong>{{ subtitle || "按教学场景梳理本节重点" }}</strong>
        <span v-if="teachingObjective">学完后：{{ teachingObjective }}</span>
      </div>
      <nav aria-label="课件翻页">
        <button :disabled="index === 0" title="上一页" @click="change(index - 1)"><ChevronLeft :size="17" /></button>
        <span>{{ index + 1 }} / {{ slides.length }}</span>
        <button :disabled="index >= slides.length - 1" title="下一页" @click="change(index + 1)"><ChevronRight :size="17" /></button>
        <button
          :title="expanded ? '退出沉浸查看' : '沉浸查看课件'"
          :aria-label="expanded ? '退出沉浸查看' : '沉浸查看课件'"
          :aria-pressed="expanded"
          @click="expanded = !expanded"
        >
          <Minimize2 v-if="expanded" :size="16" />
          <Maximize2 v-else :size="16" />
        </button>
      </nav>
    </header>

    <div v-if="current" class="deck-stage">
      <article :class="['deck-canvas', `deck-slide-${current.type}`, { 'has-visual': current.visual.nodes.length }]">
        <div class="deck-slide-meta">
          <span>{{ sceneLabels[current.type] }}</span>
          <span>{{ String(index + 1).padStart(2, "0") }}</span>
        </div>

        <div class="deck-slide-layout">
          <section class="deck-copy">
            <h4>{{ current.title }}</h4>
            <p v-if="current.body">{{ current.body }}</p>

            <div v-if="current.type === 'cover'" class="deck-cover-path" aria-label="课程路径">
              <span v-for="(slide, slideIndex) in slides.slice(1, 5)" :key="`${slideIndex}-${slide.title}`">
                <i>{{ String(slideIndex + 1).padStart(2, "0") }}</i><strong>{{ slide.title }}</strong>
              </span>
            </div>

            <div v-else-if="current.type === 'objectives' && objectiveItems.length" class="deck-objective-list">
              <article v-for="(item, itemIndex) in objectiveItems" :key="item">
                <span><Check :size="15" /></span><div><small>目标 {{ itemIndex + 1 }}</small><strong>{{ item }}</strong></div>
              </article>
            </div>

            <ul v-else-if="current.bullets.length && !visualDuplicatesCopy">
              <li v-for="item in current.bullets" :key="item">{{ item }}</li>
            </ul>
            <ol v-if="current.type !== 'objectives' && current.steps.length && !visualDuplicatesCopy" class="deck-process">
              <li v-for="(item, stepIndex) in current.steps" :key="item">
                <span>{{ stepIndex + 1 }}</span><strong>{{ item }}</strong>
              </li>
            </ol>
            <section v-if="current.question" class="deck-quiz">
              <div><Lightbulb :size="16" /><strong>{{ current.question }}</strong></div>
              <details v-if="current.answer"><summary>核对思路</summary><p>{{ current.answer }}</p></details>
            </section>
          </section>

          <section
            v-if="current.visual.nodes.length"
            :class="['deck-visual', `deck-visual-${current.visual.kind || 'layers'}`]"
            :aria-label="current.visual.title || '知识关系图'"
          >
            <strong v-if="current.visual.title" class="deck-visual-title">{{ current.visual.title }}</strong>
            <div v-if="['flow', 'input_output'].includes(current.visual.kind)" class="deck-flow-track">
              <template v-for="(node, nodeIndex) in current.visual.nodes" :key="`${nodeIndex}-${node.label}`">
                <article :class="`tone-${node.tone}`">
                  <small v-if="current.visual.kind === 'input_output'">{{ nodeIndex === 0 ? '输入' : nodeIndex === current.visual.nodes.length - 1 ? '输出' : `处理 ${nodeIndex}` }}</small>
                  <span v-else>{{ String(nodeIndex + 1).padStart(2, "0") }}</span>
                  <strong>{{ node.label }}</strong><p v-if="node.detail">{{ node.detail }}</p>
                </article>
                <ArrowRight v-if="nodeIndex < current.visual.nodes.length - 1" class="deck-node-arrow" :size="18" />
              </template>
            </div>

            <div v-else-if="current.visual.kind === 'timeline'" class="deck-timeline-track">
              <article v-for="(node, nodeIndex) in current.visual.nodes" :key="`${nodeIndex}-${node.label}`" :class="`tone-${node.tone}`">
                <span>{{ String(nodeIndex + 1).padStart(2, "0") }}</span><div><strong>{{ node.label }}</strong><p v-if="node.detail">{{ node.detail }}</p></div>
              </article>
            </div>

            <div v-else-if="current.visual.kind === 'comparison'" class="deck-comparison-grid">
              <article v-for="(node, nodeIndex) in current.visual.nodes.slice(0, 4)" :key="`${nodeIndex}-${node.label}`" :class="`tone-${node.tone}`">
                <small>{{ nodeIndex % 2 === 0 ? '方案 A' : '方案 B' }}</small><strong>{{ node.label }}</strong><p v-if="node.detail">{{ node.detail }}</p>
              </article>
            </div>

            <div v-else-if="current.visual.kind === 'layers'" class="deck-layer-stack">
              <article v-for="(node, nodeIndex) in current.visual.nodes" :key="`${nodeIndex}-${node.label}`" :class="`tone-${node.tone}`">
                <span>{{ current.visual.nodes.length - nodeIndex }}</span><strong>{{ node.label }}</strong><p v-if="node.detail">{{ node.detail }}</p>
              </article>
            </div>

            <div v-else-if="current.visual.kind === 'matrix'" class="deck-matrix-grid">
              <article v-for="(node, nodeIndex) in current.visual.nodes.slice(0, 4)" :key="`${nodeIndex}-${node.label}`" :class="`tone-${node.tone}`">
                <span>{{ String(nodeIndex + 1).padStart(2, "0") }}</span><strong>{{ node.label }}</strong><p v-if="node.detail">{{ node.detail }}</p>
              </article>
            </div>

            <div v-else-if="current.visual.kind === 'formula'" class="deck-formula-board">
              <article v-if="current.visual.nodes[0]" :class="`tone-${current.visual.nodes[0].tone}`">
                <small>核心关系</small><strong>{{ current.visual.nodes[0].label }}</strong><p v-if="current.visual.nodes[0].detail">{{ current.visual.nodes[0].detail }}</p>
              </article>
              <dl v-if="current.visual.nodes.length > 1">
                <div v-for="node in current.visual.nodes.slice(1)" :key="node.label"><dt>{{ node.label }}</dt><dd>{{ node.detail || '关键变量与适用边界' }}</dd></div>
              </dl>
            </div>

            <div v-else class="deck-node-list">
              <article v-for="(node, nodeIndex) in current.visual.nodes" :key="`${nodeIndex}-${node.label}`" :class="`tone-${node.tone}`">
                <span>{{ String(nodeIndex + 1).padStart(2, "0") }}</span><strong>{{ node.label }}</strong><p v-if="node.detail">{{ node.detail }}</p>
              </article>
            </div>
          </section>
        </div>
      </article>
    </div>

    <footer class="deck-page-strip" aria-label="课件页面">
      <button
        v-for="(slide, slideIndex) in slides"
        :key="`${slideIndex}-${slide.title}`"
        :class="{ active: index === slideIndex }"
        :aria-label="`打开第 ${slideIndex + 1} 页：${slide.title}`"
        @click="change(slideIndex)"
      >
        <span>{{ String(slideIndex + 1).padStart(2, "0") }}</span>
        <strong>{{ slide.title }}</strong>
      </button>
    </footer>
  </section>
</template>
