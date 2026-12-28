<script setup lang="ts">
import { useRouter } from "vue-router";
import { ArrowRight, Database, Plus, Search, Sparkles } from "lucide-vue-next";
defineProps<{ title: string; section: string }>();
const router = useRouter();
const records = [
  { title: "本地数据工作流", meta: "本地数据 · 2026-07-17", status: "可用" },
  { title: "最近操作记录", meta: "小研 · 自动保存", status: "已同步" },
];
</script>
<template>
  <div class="page-stack">
    <header class="page-heading">
      <div>
        <p class="eyebrow">{{ section }}工作区</p>
        <h1>{{ title }}</h1>
        <p>本地工作区已就绪，所有变更保存在本地数据库。</p>
      </div>
      <a-button type="primary"><Plus :size="16" />新建</a-button>
    </header>
    <section class="feature-toolbar">
      <a-input placeholder="搜索、筛选当前数据"
        ><template #prefix><Search :size="15" /></template></a-input
      ><a-select
        value="all"
        :options="[{ label: '全部状态', value: 'all' }]"
      /><a-button><Sparkles :size="16" />AI 操作</a-button>
    </section>
    <section class="record-list">
      <article v-for="record in records" :key="record.title">
        <Database :size="18" />
        <div>
          <strong>{{ record.title }}</strong>
          <p>{{ record.meta }}</p>
        </div>
        <span>{{ record.status }}</span
        ><button title="打开" @click="router.push('/dashboard')">
          <ArrowRight :size="16" />
        </button>
      </article>
    </section>
  </div>
</template>
