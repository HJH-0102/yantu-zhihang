<script setup lang="ts">
import { computed, ref } from "vue";
import { RotateCcw } from "lucide-vue-next";
import { useSystemStore } from "@/stores/system";
import appIcon from "@/assets/app-icon.png";

const system = useSystemStore();
const logsOpen = ref(false);
const diagnostic = computed(
  () => system.error || "本地数据库、索引与 Agent 服务将在启动时自动检查。",
);
</script>

<template>
  <main class="startup-screen">
    <section class="startup-panel" aria-live="polite">
      <div class="brand-mark"><img :src="appIcon" alt="" aria-hidden="true" /></div>
      <p class="startup-kicker">研途智航 · DESKTOP</p>
      <h1>研途智航</h1>
      <p class="startup-subtitle">基于LLM的个性化考研学习多智能体系统</p>
      <p class="startup-phase">{{ system.phase }}</p>
      <a-progress
        :percent="system.progress"
        :status="system.error ? 'exception' : 'active'"
        :show-info="false"
      />
      <button class="text-action" type="button" @click="logsOpen = !logsOpen">
        {{ logsOpen ? "收起详细信息" : "查看详细信息" }}
      </button>
      <div v-if="logsOpen" class="startup-log">{{ diagnostic }}</div>
      <div v-if="system.error" class="startup-actions">
        <a-button type="primary" @click="system.initialize"
          ><RotateCcw :size="16" />重试</a-button
        >
      </div>
    </section>
  </main>
</template>
