<script setup lang="ts">
import { computed } from "vue";
import katex from "katex";
import "katex/dist/katex.min.css";

const props = withDefaults(defineProps<{
  latex: string;
  displayMode?: boolean;
}>(), {
  displayMode: true,
});

const rendered = computed(() => {
  try {
    return {
      html: katex.renderToString(props.latex, {
        displayMode: props.displayMode,
        output: "htmlAndMathml",
        strict: "warn",
        throwOnError: true,
        trust: false,
      }),
      error: "",
    };
  } catch (error) {
    return {
      html: "",
      error: error instanceof Error ? error.message : "LaTeX 语法错误",
    };
  }
});
</script>

<template>
  <div v-if="!rendered.error" class="math-formula" v-html="rendered.html" />
  <div v-else class="math-formula math-formula--invalid" role="status" :title="rendered.error">
    <code class="math-formula__source">{{ latex }}</code>
    <small>公式暂无法渲染</small>
  </div>
</template>
