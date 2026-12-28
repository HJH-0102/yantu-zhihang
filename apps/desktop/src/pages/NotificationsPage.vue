<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import {
  Bot,
  CheckCheck,
  CircleAlert,
  ExternalLink,
  RefreshCw,
  School,
  ShieldCheck,
  Star,
  Target,
  Trash2,
} from "lucide-vue-next";
import { api } from "@/services/api";
import "@/assets/notifications.css";

interface NotificationSource {
  name: string;
  domain: string;
  official: boolean;
  verification_status: string;
  published_at: string | null;
  credibility_score: number;
}

interface SchoolContext {
  program_id: number;
  school_name: string;
  program_name: string;
  relation: "目标院校" | "收藏院校";
}

interface Notification {
  id: number;
  type: string;
  title: string;
  content: string;
  target_route: string;
  read: boolean;
  created_at: string;
  agent_screened: boolean;
  relation: "目标院校" | "收藏院校" | null;
  school_name: string | null;
  program_name: string | null;
  category: string | null;
  summary: string | null;
  attention: string | null;
  relevance: number | null;
  ai_model: string | null;
  source: NotificationSource | null;
}

const router = useRouter();
const items = ref<Notification[]>([]);
const contexts = ref<SchoolContext[]>([]);
const unread = ref(0);
const filter = ref<"all" | "unread">("all");
const loading = ref(true);
const syncing = ref(false);
const clearing = ref(false);
const syncState = ref("");
const error = ref("");

function relevancePercent(value: number | null): number {
  return Math.round(Math.max(0, Math.min(1, value || 0)) * 100);
}

function dateLabel(value: string | null | undefined): string {
  return new Date(value || Date.now()).toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  });
}

async function load(): Promise<void> {
  loading.value = true;
  error.value = "";
  try {
    const [notifications, context] = await Promise.all([
      api.get("/notifications", {
        params: {
          type: "school_intelligence",
          read: filter.value === "unread" ? false : undefined,
        },
      }),
      api.get("/school-intelligence/context"),
    ]);
    items.value = notifications.data.items;
    unread.value = notifications.data.unread;
    contexts.value = context.data.items;
  } catch {
    error.value = "院校情报暂时无法读取，请检查本地服务后重试。";
  } finally {
    loading.value = false;
  }
}

async function syncNotices(): Promise<void> {
  syncing.value = true;
  error.value = "";
  syncState.value = "";
  try {
    const result = (
      await api.post("/notifications/sync-school-intelligence", undefined, {
        timeout: 45_000,
      })
    ).data;
    if (result.status === "skipped") {
      const messages: Record<string, string> = {
        school_context_missing: "请先设置目标院校或收藏院校",
        deepseek_unavailable: "院校情报 Agent 暂时无法连接",
        user_missing: "请先完成基础信息设置",
      };
      syncState.value = messages[result.reason] || "本次未发现可用情报";
    } else if (result.created || result.updated) {
      syncState.value = `新增 ${result.created} 条，更新 ${result.updated} 条`;
    } else {
      syncState.value = result.accepted ? "院校情报已是最新" : "暂未发现新的官方动态";
    }
    await load();
  } catch {
    error.value = "更新未完成，请检查网络与 Agent 服务后重试。";
  } finally {
    syncing.value = false;
  }
}

async function open(item: Notification): Promise<void> {
  if (!item.read) await api.post(`/notifications/${item.id}/read`);
  await router.push(item.target_route);
}

async function readAll(): Promise<void> {
  await api.post("/notifications/read-all", undefined, {
    params: { type: "school_intelligence" },
  });
  await load();
}

async function remove(id: number): Promise<void> {
  await api.delete(`/notifications/${id}`);
  await load();
}

async function clearAll(): Promise<void> {
  clearing.value = true;
  try {
    await api.delete("/notifications", { params: { type: "school_intelligence" } });
    await load();
  } finally {
    clearing.value = false;
  }
}

function handleStartupSync(): void {
  void load();
}

onMounted(() => {
  window.addEventListener("school-intelligence-updated", handleStartupSync);
  void load();
});
onBeforeUnmount(() => window.removeEventListener("school-intelligence-updated", handleStartupSync));
</script>

<template>
  <div class="page-stack intelligence-page">
    <header class="page-heading">
      <div>
        <p class="eyebrow">{{ unread }} 条待查看院校情报</p>
        <h1>通知中心</h1>
        <p>围绕目标院校与收藏院校，由院校情报 Agent 筛选并归纳官方招生动态。</p>
      </div>
      <div class="heading-actions">
        <a-button :loading="syncing" @click="syncNotices">
          <RefreshCw :size="15" />更新院校情报
        </a-button>
        <a-button :disabled="!unread" @click="readAll">
          <CheckCheck :size="15" />全部已读
        </a-button>
        <a-popconfirm title="清空全部院校情报？" description="此操作无法撤销，可通过更新院校情报重新获取。" ok-text="确认清空" cancel-text="取消" @confirm="clearAll">
          <a-button class="clear-list-button" title="清空院校情报" :loading="clearing" :disabled="!items.length"><Trash2 :size="14" />清空</a-button>
        </a-popconfirm>
      </div>
    </header>

    <section v-if="contexts.length" class="school-context-strip" aria-label="当前关注院校">
      <div class="context-title">
        <Target :size="16" />
        <div><strong>当前关注范围</strong><span>仅检索以下院校与专业</span></div>
      </div>
      <div class="context-chips">
        <span v-for="context in contexts" :key="context.program_id" :class="['context-chip', { favorite: context.relation === '收藏院校' }]">
          <Target v-if="context.relation === '目标院校'" :size="13" />
          <Star v-else :size="13" />
          <b>{{ context.relation }}</b>{{ context.school_name }} · {{ context.program_name }}
        </span>
      </div>
    </section>

    <div class="intelligence-toolbar">
      <a-segmented
        v-model:value="filter"
        :options="[{ label: '全部情报', value: 'all' }, { label: '仅看未读', value: 'unread' }]"
        @change="load"
      />
      <span v-if="syncing"><Bot :size="14" />正在检索官方来源并筛选相关内容…</span>
      <span v-else-if="syncState"><CheckCheck :size="14" />{{ syncState }}</span>
    </div>

    <a-alert v-if="error" type="error" show-icon :message="error">
      <template #action><a-button size="small" @click="syncNotices">重试</a-button></template>
    </a-alert>
    <a-skeleton v-if="loading" active :paragraph="{ rows: 7 }" />

    <section v-else-if="!items.length" class="intelligence-empty">
      <School :size="30" />
      <h2>{{ contexts.length ? "暂未发现与你相关的新动态" : "先确定需要关注的院校" }}</h2>
      <p>{{ contexts.length ? "系统只保留通过 AI 相关性筛选的官方信息，可稍后再次更新。" : "设置目标院校或收藏院校后，通知中心会自动整理对应招生动态。" }}</p>
      <a-button type="primary" @click="router.push('/school-recommendation')">
        <Target :size="15" />前往智能择校
      </a-button>
    </section>

    <section v-else class="notification-list intelligence-list">
      <article
        v-for="item in items"
        :key="item.id"
        :class="{ unread: !item.read }"
        tabindex="0"
        @click="open(item)"
        @keydown.enter="open(item)"
      >
        <div class="notification-icon"><School :size="18" /></div>
        <div class="intelligence-content">
          <header>
            <div class="intelligence-badges">
              <span :class="['relation-badge', { favorite: item.relation === '收藏院校' }]">
                <Star v-if="item.relation === '收藏院校'" :size="11" />
                <Target v-else :size="11" />{{ item.relation || "关注院校" }}
              </span>
              <span class="category-badge">{{ item.category || "招生动态" }}</span>
              <span v-if="item.agent_screened" class="screened-badge"><Bot :size="11" />院校 Agent 已筛选</span>
            </div>
            <strong>{{ item.school_name || item.title }}<small v-if="item.program_name">{{ item.program_name }}</small></strong>
          </header>
          <p class="intelligence-summary">{{ item.summary || item.content }}</p>
          <p v-if="item.attention" class="attention-note"><CircleAlert :size="13" />核查建议：{{ item.attention }}</p>
          <footer>
            <span v-if="item.source" class="source-line"><ShieldCheck :size="12" />{{ item.source.name }} · {{ item.source.domain }}</span>
            <span v-if="item.relevance !== null" class="relevance-line">
              AI 相关度 <b>{{ relevancePercent(item.relevance) }}%</b><i><em :style="{ width: `${relevancePercent(item.relevance)}%` }" /></i>
            </span>
            <span>{{ dateLabel(item.source?.published_at || item.created_at) }}</span>
          </footer>
        </div>
        <ExternalLink :size="16" class="notification-open" aria-label="打开官方来源" />
        <button title="删除这条情报" aria-label="删除这条情报" @click.stop="remove(item.id)"><Trash2 :size="14" /></button>
      </article>
    </section>
  </div>
</template>
