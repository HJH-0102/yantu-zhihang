<script setup lang="ts">
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { Markmap } from "markmap-view";
import { Transformer } from "markmap-lib";

const props = defineProps<{ content: string; compact?: boolean }>();

const canvas = ref<SVGSVGElement | null>(null);
const transformer = new Transformer();
let map: Markmap | null = null;
let observer: ResizeObserver | null = null;

async function render(): Promise<void> {
  observer?.disconnect();
  observer = null;
  map?.destroy();
  map = null;
  await nextTick();
  if (!canvas.value || !props.content.trim()) return;

  const { root } = transformer.transform(props.content);
  map = Markmap.create(canvas.value, {
    autoFit: true,
    duration: 220,
    embedGlobalCSS: true,
    fitRatio: 0.88,
    initialExpandLevel: 3,
    maxInitialScale: 1.15,
    pan: true,
    scrollForPan: true,
    toggleRecursively: true,
    zoom: true,
    maxWidth: props.compact ? 150 : 230,
    nodeMinHeight: 18,
    paddingX: 10,
    spacingHorizontal: props.compact ? 48 : 64,
    spacingVertical: 8,
    color: (node: { state: { depth: number } }) => ["#3269dd", "#43a995", "#e6a84a", "#8c6bd8", "#e36b78"][Math.max(0, node.state.depth - 1) % 5],
  }, root);
  await map.fit();
  observer = new ResizeObserver(() => window.requestAnimationFrame(() => void map?.fit()));
  observer.observe(canvas.value);
}

watch(() => [props.content, props.compact], () => void render());
onMounted(() => void render());
onBeforeUnmount(() => {
  observer?.disconnect();
  map?.destroy();
});
</script>

<template>
  <section :class="['assistant-mind-map', { compact }]" aria-label="AI 图解">
    <header><strong>交互式图解</strong><span>拖动查看 · 滚轮缩放 · 点击节点折叠</span></header>
    <svg ref="canvas" class="assistant-mind-map-canvas" role="img" aria-label="AI 生成的思维导图" />
  </section>
</template>

<style scoped>
.assistant-mind-map { overflow: hidden; border: 1px solid var(--line); border-radius: 5px; background: #fbfcfe; }
.assistant-mind-map header { display: flex; justify-content: space-between; gap: 10px; align-items: center; min-height: 34px; padding: 0 10px; border-bottom: 1px solid var(--line-soft); }
.assistant-mind-map strong { color: var(--text); font-size: var(--type-body-sm); }
.assistant-mind-map span { color: var(--muted); font-size: var(--type-caption); }
.assistant-mind-map-canvas { display: block; width: 100%; height: 310px; --markmap-font: 500 var(--type-body-lg)/var(--type-leading-body) Inter, "Segoe UI", "Microsoft YaHei", sans-serif; --markmap-text-color: #25324a; }
.assistant-mind-map.compact .assistant-mind-map-canvas { height: 220px; --markmap-font: 500 var(--type-body-sm)/var(--type-leading-compact) Inter, "Segoe UI", "Microsoft YaHei", sans-serif; }
.assistant-mind-map.compact header span { display: none; }
</style>
