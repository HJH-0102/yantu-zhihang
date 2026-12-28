<script setup lang="ts">
import { computed, nextTick, ref, watch } from "vue";
import { useRouter } from "vue-router";
import {
  ArrowRight,
  BookOpen,
  Building2,
  Clock3,
  FileText,
  GraduationCap,
  LayoutGrid,
  LibraryBig,
  ListTodo,
  Globe2,
  Network,
  Search,
  ShieldCheck,
  X,
} from "lucide-vue-next";
import { api } from "@/services/api";
import "@/assets/global-search.css";

interface NavigationItem {
  path: string;
  label: string;
  section: string;
  keywords?: string;
}

interface SearchItem {
  key: string;
  kind: string;
  title: string;
  subtitle: string;
  description: string;
  route: string;
  badge: string;
  score: number;
  verification_status?: string;
  engine?: string;
}

interface TrustedSearchResponse {
  query: string;
  intent: { intent: string; label: string; confidence: number; method: string };
  rewritten_query: string;
  items: SearchItem[];
  blocked_count: number;
  review_method: string;
  policy_label: string;
  safeguards: string[];
}

const props = defineProps<{ navigationItems: NavigationItem[] }>();
const open = defineModel<boolean>({ required: true });
const router = useRouter();
const query = ref("");
const remoteItems = ref<SearchItem[]>([]);
const webItems = ref<SearchItem[]>([]);
const loading = ref(false);
const webLoading = ref(false);
const error = ref("");
const webError = ref("");
const webMeta = ref<TrustedSearchResponse | null>(null);
const activeCategory = ref("all");
const selectedIndex = ref(0);
const input = ref<{ focus: () => void } | null>(null);
const recentItems = ref<SearchItem[]>(loadRecent());
let timer = 0;
let webTimer = 0;
let requestVersion = 0;

const categoryDefinitions = [
  { key: "all", label: "全部" },
  { key: "navigation", label: "功能" },
  { key: "school", label: "院校" },
  { key: "learning", label: "学习" },
  { key: "question", label: "题目" },
  { key: "document", label: "资料" },
  { key: "task", label: "计划" },
  { key: "web", label: "网络来源" },
];

function categoryFor(kind: string) {
  if (kind === "school" || kind === "program") return "school";
  if (kind === "course" || kind === "knowledge") return "learning";
  return kind;
}

function navigationScore(label: string, keywords: string, value: string) {
  if (label === value) return 100;
  if (label.startsWith(value)) return 92;
  if (label.includes(value)) return 84;
  return keywords.includes(value) ? 68 : 0;
}

const navigationResults = computed<SearchItem[]>(() => {
  const value = query.value.trim().toLowerCase();
  return props.navigationItems
    .map((item) => {
      const keywords = `${item.section} ${item.keywords || ""}`.toLowerCase();
      const score = value ? navigationScore(item.label.toLowerCase(), keywords, value) : 60;
      return {
        key: `navigation:${item.path}`,
        kind: "navigation",
        title: item.label,
        subtitle: `${item.section} · 功能入口`,
        description: item.keywords || "打开工作台功能",
        route: item.path,
        badge: "功能",
        score,
      };
    })
    .filter((item) => !value || item.score > 0);
});

const allResults = computed(() =>
  [...navigationResults.value, ...remoteItems.value, ...webItems.value].sort((left, right) => right.score - left.score),
);

const categoryCounts = computed(() => {
  const counts: Record<string, number> = { all: allResults.value.length };
  for (const item of allResults.value) {
    const category = categoryFor(item.kind);
    counts[category] = (counts[category] || 0) + 1;
  }
  return counts;
});

const visibleCategories = computed(() =>
  categoryDefinitions.filter((item) => item.key === "all" || categoryCounts.value[item.key]),
);

const visibleItems = computed(() => {
  if (!query.value.trim()) {
    return recentItems.value.length ? recentItems.value : navigationResults.value.slice(0, 8);
  }
  if (activeCategory.value === "all") return allResults.value;
  return allResults.value.filter((item) => categoryFor(item.kind) === activeCategory.value);
});

function loadRecent(): SearchItem[] {
  try {
    const value = JSON.parse(localStorage.getItem("global-search.recent") || "[]") as SearchItem[];
    return Array.isArray(value) ? value.slice(0, 6) : [];
  } catch {
    return [];
  }
}

function storeRecent(item: SearchItem) {
  const next = [item, ...recentItems.value.filter((current) => current.key !== item.key)].slice(0, 6);
  recentItems.value = next;
  localStorage.setItem("global-search.recent", JSON.stringify(next));
}

function clearRecent() {
  recentItems.value = [];
  localStorage.removeItem("global-search.recent");
}

async function searchRemote(value: string, version: number) {
  loading.value = true;
  error.value = "";
  try {
    const response = await api.get<{ items: SearchItem[] }>("/global-search", {
      params: { q: value, limit: 36 },
    });
    if (version === requestVersion) remoteItems.value = response.data.items;
  } catch (caught) {
    if (version === requestVersion) {
      const value = caught as { response?: { data?: { detail?: string } }; message?: string };
      error.value = value.response?.data?.detail || value.message || "本地检索服务暂不可用";
      remoteItems.value = [];
    }
  } finally {
    if (version === requestVersion) loading.value = false;
  }
}

async function searchWeb(value: string, version: number) {
  webLoading.value = true;
  webError.value = "";
  try {
    const response = await api.get<TrustedSearchResponse>("/trusted-web-search", {
      params: { q: value, limit: 8 },
      timeout: 20_000,
    });
    if (version === requestVersion) {
      webItems.value = response.data.items;
      webMeta.value = response.data;
    }
  } catch {
    if (version === requestVersion) {
      webError.value = "可信网页检索暂未返回，本地结果仍可正常使用";
      webItems.value = [];
      webMeta.value = null;
    }
  } finally {
    if (version === requestVersion) webLoading.value = false;
  }
}

watch(query, (value) => {
  window.clearTimeout(timer);
  window.clearTimeout(webTimer);
  requestVersion += 1;
  selectedIndex.value = 0;
  activeCategory.value = "all";
  remoteItems.value = [];
  webItems.value = [];
  error.value = "";
  webError.value = "";
  webMeta.value = null;
  const normalized = value.trim();
  if (!normalized) {
    loading.value = false;
    webLoading.value = false;
    return;
  }
  loading.value = true;
  const version = requestVersion;
  timer = window.setTimeout(() => void searchRemote(normalized, version), 150);
  webTimer = window.setTimeout(() => void searchWeb(normalized, version), 420);
});

watch(open, async (value) => {
  if (value) {
    await nextTick();
    input.value?.focus();
  } else {
    window.clearTimeout(timer);
    window.clearTimeout(webTimer);
    query.value = "";
  }
});

watch(activeCategory, () => { selectedIndex.value = 0; });
watch(visibleItems, () => {
  if (selectedIndex.value >= visibleItems.value.length) selectedIndex.value = Math.max(0, visibleItems.value.length - 1);
});

function iconFor(kind: string) {
  return {
    navigation: LayoutGrid,
    school: Building2,
    program: GraduationCap,
    course: BookOpen,
    knowledge: Network,
    question: LibraryBig,
    document: FileText,
    task: ListTodo,
    web: Globe2,
  }[kind] || Search;
}

function splitMatch(text: string) {
  const needle = query.value.trim().toLowerCase();
  if (!needle) return [{ text, match: false }];
  const index = text.toLowerCase().indexOf(needle);
  if (index < 0) return [{ text, match: false }];
  return [
    { text: text.slice(0, index), match: false },
    { text: text.slice(index, index + needle.length), match: true },
    { text: text.slice(index + needle.length), match: false },
  ].filter((part) => part.text);
}

async function openItem(item: SearchItem) {
  storeRecent(item);
  open.value = false;
  await router.push(item.route);
}

function moveSelection(delta: number) {
  const length = visibleItems.value.length;
  if (!length) return;
  selectedIndex.value = (selectedIndex.value + delta + length) % length;
  void nextTick(() => document.querySelector(".global-result-row.selected")?.scrollIntoView({ block: "nearest" }));
}

function keydown(event: KeyboardEvent) {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    moveSelection(1);
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    moveSelection(-1);
  } else if (event.key === "Enter" && visibleItems.value[selectedIndex.value]) {
    event.preventDefault();
    void openItem(visibleItems.value[selectedIndex.value]);
  } else if (event.key === "Escape") {
    event.preventDefault();
    open.value = false;
  }
}
</script>

<template>
  <a-modal
    v-model:open="open"
    :footer="null"
    :closable="false"
    :width="780"
    centered
    wrap-class-name="global-search-modal"
  >
    <div class="global-search-surface" @keydown="keydown">
      <header class="global-search-input">
        <Search :size="19" />
        <a-input
          ref="input"
          v-model:value="query"
          :bordered="false"
          placeholder="搜索学校、专业、知识点、题目、资料或功能"
          autocomplete="off"
        />
        <button v-if="query" type="button" class="icon-button" title="清空" aria-label="清空搜索内容" @click="query = ''"><X :size="16" /></button>
        <kbd>Esc</kbd>
      </header>

      <div class="global-search-body">
        <aside>
          <template v-if="query.trim()">
            <button
              v-for="category in visibleCategories"
              :key="category.key"
              :class="{ active: activeCategory === category.key }"
              @click="activeCategory = category.key"
            >
              <span>{{ category.label }}</span><b>{{ categoryCounts[category.key] || 0 }}</b>
            </button>
          </template>
          <template v-else>
            <p>{{ recentItems.length ? "最近打开" : "常用功能" }}</p>
            <button v-if="recentItems.length" class="clear-recent" @click="clearRecent">清除记录</button>
          </template>
        </aside>

        <section class="global-search-results">
          <header>
            <span v-if="query.trim()">{{ loading ? "正在检索本机数据" : `${visibleItems.length} 个结果` }}</span>
            <span v-else>{{ recentItems.length ? "继续上次操作" : "快速进入工作区" }}</span>
            <span v-if="query.trim()" class="web-search-state">
              <i v-if="webLoading" />{{ webLoading ? "Agent 正在识别并检索网页" : webMeta ? `Agent 判断：${webMeta.intent.label}` : "" }}
            </span>
            <i v-if="loading" />
          </header>

          <div v-if="webMeta || webError" :class="['web-search-audit', { warning: webError }]">
            <ShieldCheck :size="15" />
            <span v-if="webMeta">
              <strong>{{ webMeta.policy_label }}</strong>
              <small>{{ webMeta.rewritten_query }} · 已排除 {{ webMeta.blocked_count }} 条低相关或不符合当前意图的结果 · 仅作检索证据</small>
            </span>
            <span v-else><strong>网页检索未完成</strong><small>{{ webError }}</small></span>
          </div>

          <div v-if="error && !visibleItems.length" class="global-search-error">
            <strong>检索未完成</strong><span>{{ error }}</span>
            <button @click="searchRemote(query.trim(), ++requestVersion)">重试</button>
          </div>
          <div v-else-if="!loading && !visibleItems.length" class="global-search-empty">
            <Search :size="24" /><strong>没有找到“{{ query.trim() }}”</strong>
            <span>可尝试学校简称、专业代码或更短的知识点名称</span>
          </div>
          <div v-else class="global-result-list">
            <button
              v-for="(item, index) in visibleItems"
              :key="item.key"
              :class="['global-result-row', { selected: selectedIndex === index }]"
              @mouseenter="selectedIndex = index"
              @click="openItem(item)"
            >
              <span class="global-result-icon"><component :is="iconFor(item.kind)" :size="17" /></span>
              <span class="global-result-content">
                <strong>
                  <template v-for="(part, partIndex) in splitMatch(item.title)" :key="partIndex">
                    <mark v-if="part.match">{{ part.text }}</mark><template v-else>{{ part.text }}</template>
                  </template>
                </strong>
                <small>{{ item.subtitle }}</small>
                <p>{{ item.description }}<template v-if="item.kind === 'web'"> · 请结合来源等级与原文核对</template></p>
              </span>
              <span class="global-result-meta">
                <b v-if="item.kind === 'web'" class="verified-badge"><ShieldCheck :size="11" />{{ item.badge }}</b>
                <b v-else>{{ item.badge }}</b><ArrowRight :size="15" />
              </span>
            </button>
          </div>
        </section>
      </div>

      <footer>
        <span><kbd>↑</kbd><kbd>↓</kbd>选择</span>
        <span><kbd>Enter</kbd>打开</span>
        <span><kbd>Esc</kbd>关闭</span>
        <b>本机结果优先 · Agent 分级审核来源 · 网页内容不自动写入业务数据</b>
      </footer>
    </div>
  </a-modal>
</template>
