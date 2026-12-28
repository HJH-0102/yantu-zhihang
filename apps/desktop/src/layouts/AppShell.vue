<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute, useRouter } from "vue-router";
import {
  ArrowLeft,
  Bell,
  Bot,
  Braces,
  Building2,
  CalendarRange,
  ChevronRight,
  CircleGauge,
  FileUp,
  FlaskConical,
  GraduationCap,
  LibraryBig,
  LoaderCircle,
  Minus,
  Maximize2,
  Menu,
  Search,
  Send,
  Settings,
  Sparkles,
  Target,
  Workflow,
  X,
} from "lucide-vue-next";
import { useAppearanceStore } from "@/stores/appearance";
import { useAssistantStore } from "@/stores/assistant";
import { useDashboardStore } from "@/stores/dashboard";
import GlobalSearchDialog from "@/components/GlobalSearchDialog.vue";
import SchoolIntelligenceToast from "@/components/SchoolIntelligenceToast.vue";
import AssistantMindMap from "@/components/AssistantMindMap.vue";
import { hasRenderableAssistantContent, renderAssistantMarkdown } from "@/utils/assistantMarkdown";
import appIcon from "@/assets/app-icon.png";
import { useProductMotion } from "@/composables/useProductMotion";

const route = useRoute();
const router = useRouter();
const appearance = useAppearanceStore();
const assistant = useAssistantStore();
const dashboard = useDashboardStore();
const motion = useProductMotion();
const searchOpen = ref(false);
const quickPrompt = ref("");
const quickScroll = ref<HTMLElement | null>(null);
function renderMarkdown(content: string): string {
  return renderAssistantMarkdown(content);
}
function showQuickMessage(item: { role: string; content: string; streaming?: boolean; error?: string }): boolean {
  return item.role === "user" || hasRenderableAssistantContent(item.content, item.streaming, item.error);
}

const groups = [
  {
    label: "开始",
    items: [
      { path: "/dashboard", label: "总览", icon: CircleGauge },
      { path: "/plan", label: "备考计划", icon: CalendarRange },
    ],
  },
  {
    label: "目标",
    items: [
      { path: "/profile", label: "数字分身", icon: Target },
      { path: "/school-recommendation", label: "智能择校", icon: Sparkles },
      { path: "/schools", label: "院校数据库", icon: Building2 },
    ],
  },
  {
    label: "学习",
    items: [
      { path: "/courses", label: "课程中心", icon: GraduationCap },
      { path: "/data-center", label: "资料中心", icon: FileUp },
      { path: "/resource-studio", label: "资源工坊", icon: Workflow },
      { path: "/questions", label: "题库训练", icon: LibraryBig },
      { path: "/wrong-book", label: "错题医生", icon: FlaskConical },
      { path: "/code-lab", label: "代码实验室", icon: Braces },
    ],
  },
  {
    label: "复试",
    items: [
      { path: "/interview", label: "复试模拟", icon: Bot },
    ],
  },
  {
    label: "助手",
    items: [
      { path: "/assistant", label: "研途助手", icon: Bot },
      { path: "/agent-trace", label: "Agent 轨迹", icon: Workflow },
    ],
  },
  {
    label: "更多",
    items: [
      { path: "/exams", label: "模拟考试", icon: CalendarRange },
      { path: "/formula-cards", label: "公式与知识卡片", icon: LibraryBig },
      { path: "/watchlist", label: "院校信息更新", icon: Bell },
      { path: "/notifications", label: "通知中心", icon: Bell },
    ],
  },
];
const extraSearchNavigation = [
  { path: "/data-center", label: "资料中心", section: "学习", keywords: "文档 文件 导入 OCR" },
  { path: "/watchlist", label: "院校信息更新", section: "目标", keywords: "院校 信息 更新 变化 通知" },
  { path: "/agent-trace", label: "处理记录", section: "助手", keywords: "Agent 运行 轨迹 处理记录" },
  { path: "/exams", label: "模拟考试", section: "学习", keywords: "试卷 考试 自动保存 报告" },
  { path: "/simulators", label: "408 模拟器", section: "学习", keywords: "排序 图 调度 页面置换 TCP" },
  { path: "/formula-cards", label: "公式与知识卡片", section: "学习", keywords: "公式 记忆 复习" },
  { path: "/notifications", label: "通知中心", section: "系统", keywords: "消息 提醒 变化" },
  { path: "/settings", label: "设置", section: "系统", keywords: "模型 Agent 数据 偏好" },
  { path: "/diagnostics", label: "系统诊断", section: "系统", keywords: "健康 备份 恢复 日志" },
];

const pageTitle = computed(() => String(route.meta.title || "研途智航"));
const parentRoute = computed(() => typeof route.meta.parent === "string" ? route.meta.parent : "");
const parentPageTitle = computed(() => {
  if (!parentRoute.value) return "上一级";
  const resolved = router.resolve(parentRoute.value);
  return String(resolved.meta.title || "上一级");
});
const journeyPhase = computed(() => {
  const days = dashboard.data?.exam_target.days_remaining;
  if (days == null) return "备考进行中";
  if (days > 240) return "基础强化";
  if (days > 120) return "系统提升";
  if (days > 45) return "真题强化";
  return "冲刺复盘";
});
const journeyDetail = computed(() => dashboard.data ? `距${dashboard.data.exam_target.label} ${dashboard.data.exam_target.days_remaining} 天` : "正在同步目标");
const journeyProgress = computed(() => {
  const days = dashboard.data?.exam_target.days_remaining;
  return days == null ? 0 : Math.max(4, Math.min(100, Math.round((1 - days / 365) * 100)));
});
const searchNavigation = computed(() => [
  ...groups.flatMap((group) => group.items.map((item) => ({
    path: item.path,
    label: item.label,
    section: group.label,
    keywords: {
    "/dashboard": "首页 今日投入 倒计时",
    "/profile": "掌握度 能力 证据",
    "/school-recommendation": "推荐 冲刺 稳妥 保底",
    "/schools": "学校 高校 专业 分数线",
    "/plan": "任务 日程 计时",
    "/courses": "课程 章节 学习",
    "/resource-studio": "多智能体 个性化 资源 讲解 导图 动画",
    "/questions": "题目 练习 考试",
    "/wrong-book": "错题 复习 补救",
    "/code-lab": "编程 运行 编译",
    "/data-center": "文档 文件 导入",
    "/interview": "复试 麦克风 语音",
    "/watchlist": "院校 信息 更新 变化 通知",
    "/agent-trace": "Agent 运行 轨迹",
    "/assistant": "研途助手 Agent 提问 引用 学习建议",
    }[item.path] || "",
  }))),
  ...extraSearchNavigation,
]);

function keyboard(event: KeyboardEvent): void {
  if (event.ctrlKey && event.key.toLowerCase() === "k") {
    event.preventDefault();
    searchOpen.value = true;
  }
  if (event.ctrlKey && event.shiftKey && event.key.toLowerCase() === "a") {
    event.preventDefault();
    appearance.aiPanelOpen = !appearance.aiPanelOpen;
  }
}
async function sendQuickMessage(): Promise<void> {
  const text = quickPrompt.value.trim();
  if (!text || assistant.sending) return;
  quickPrompt.value = "";
  const pending = assistant.sendMessage({
    message: text,
    responseMode: "text",
    contextId: String(route.name || route.path),
    pageContext: `${pageTitle.value}\n${(document.querySelector(".content-area")?.textContent || "")
      .replace(/\s+/g, " ").trim().slice(0, 2500)}`,
  });
  await nextTick();
  quickScroll.value?.scrollTo({ top: quickScroll.value.scrollHeight });
  await pending;
  await nextTick();
  quickScroll.value?.scrollTo({ top: quickScroll.value.scrollHeight, behavior: "smooth" });
}
function handleQuickPromptKeydown(event: KeyboardEvent): void {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  void sendQuickMessage();
}
function openAssistantPage(): void {
  appearance.aiPanelOpen = false;
  void router.push("/assistant");
}
function minimizeWindow(): void { void window.yantu?.minimizeWindow(); }
function toggleMaximizeWindow(): void { void window.yantu?.toggleMaximizeWindow(); }
function closeWindow(): void { void window.yantu?.closeWindow(); }
function exitSecondaryPage(): void {
  if (parentRoute.value) void router.push(parentRoute.value);
}
watch(() => appearance.aiPanelOpen, async (open) => {
  if (!open) return;
  await assistant.loadConversation();
  await nextTick();
  quickScroll.value?.scrollTo({ top: quickScroll.value.scrollHeight });
});
watch(() => route.fullPath, async (current, previous) => {
  const content = document.querySelector<HTMLElement>(".content-area");
  if (previous && content) sessionStorage.setItem(`yantu.scroll:${previous}`, String(content.scrollTop));
  await nextTick();
  const restored = Number(sessionStorage.getItem(`yantu.scroll:${current}`) || 0);
  document.querySelector<HTMLElement>(".content-area")?.scrollTo({ top: restored });
});
onMounted(() => {
  window.addEventListener("keydown", keyboard);
  void assistant.loadConversation();
  if (!dashboard.data) void dashboard.load();
  void nextTick(() => {
    const restored = Number(sessionStorage.getItem(`yantu.scroll:${route.fullPath}`) || 0);
    document.querySelector<HTMLElement>(".content-area")?.scrollTo({ top: restored });
  });
});
onBeforeUnmount(() => window.removeEventListener("keydown", keyboard));
</script>

<template>
  <div class="app-shell">
    <a class="skip-link" href="#main-content">跳到主要内容</a>
    <header class="topbar">
      <div class="product-lockup">
        <div class="mini-mark"><img :src="appIcon" alt="" aria-hidden="true" /></div>
        <strong>研途智航</strong><span>V2.0</span>
      </div>
      <button class="global-search" type="button" aria-label="打开搜索" title="搜索" @click="searchOpen = true">
        <Search :size="16" /><span aria-hidden="true"></span><kbd>Ctrl K</kbd>
      </button>
      <div class="top-actions">
        <button
          class="icon-button"
          title="AI 助手"
          aria-label="打开研途助手"
          @click="appearance.aiPanelOpen = !appearance.aiPanelOpen"
        >
          <Bot :size="18" />
        </button>
        <button
          class="icon-button"
          title="通知"
          aria-label="打开通知中心"
          @click="router.push('/notifications')"
        >
          <Bell :size="18" /><i />
        </button>
        <button
          class="icon-button"
          title="设置"
          aria-label="打开设置"
          @click="router.push('/settings')"
        >
          <Settings :size="18" />
        </button>
        <span class="window-control-divider" />
        <div class="window-controls" aria-label="窗口控制">
          <button title="最小化" aria-label="最小化" @click="minimizeWindow"><Minus :size="16" /></button>
          <button title="最大化或还原" aria-label="最大化或还原" @click="toggleMaximizeWindow"><Maximize2 :size="15" /></button>
          <button class="window-close" title="关闭" aria-label="关闭" @click="closeWindow"><X :size="16" /></button>
        </div>
      </div>
    </header>

    <aside class="rail">
      <Menu :size="19" /><span class="rail-line" /><span class="rail-label"
        >408</span
      >
    </aside>
    <aside class="sidebar">
      <div class="journey-track">
        <div><span>当前阶段</span><strong>{{ journeyPhase }}</strong></div>
        <b>{{ journeyDetail }}</b>
        <div class="journey-progress"><i :style="{ width: `${journeyProgress}%` }" /></div>
      </div>
      <nav aria-label="主导航">
        <section v-for="group in groups" :key="group.label">
          <p>{{ group.label }}</p>
          <RouterLink
            v-for="item in group.items"
            :key="item.path"
            :to="item.path"
          >
            <component :is="item.icon" :size="17" /><span>{{ item.label }}</span
            ><ChevronRight :size="14" class="nav-chevron" />
          </RouterLink>
        </section>
      </nav>
    </aside>

    <main id="main-content" class="content-area" tabindex="-1">
      <div class="page-context">
        <button
          v-if="parentRoute"
          class="page-context-back"
          type="button"
          :title="`返回${parentPageTitle}`"
          :aria-label="`返回${parentPageTitle}`"
          @click="exitSecondaryPage"
        >
          <ArrowLeft :size="15" />
          <span>返回{{ parentPageTitle }}</span>
        </button>
        <span>研途智航</span><ChevronRight :size="13" /><strong>{{
          pageTitle
        }}</strong>
      </div>
      <slot />
    </main>

    <Transition
      :css="false"
      @enter="motion.enterAssistant"
      @leave="motion.leaveAssistant"
      @enter-cancelled="motion.cancel"
      @leave-cancelled="motion.cancel"
    >
    <aside v-if="appearance.aiPanelOpen" class="ai-panel">
      <header>
        <div><Bot :size="18" /><strong>研途助手</strong></div>
        <div class="ai-panel-actions">
          <button class="icon-button" title="进入完整助手" aria-label="进入完整助手" @click="openAssistantPage"><Maximize2 :size="16" /></button>
          <button class="icon-button" title="收起助手" aria-label="收起助手" @click="appearance.aiPanelOpen = false"><X :size="17" /></button>
        </div>
      </header>
      <div class="ai-context">
        <span>当前上下文</span><strong>{{ pageTitle }}</strong>
        <p>优先检索本地资料，并区分事实、通用知识与推断。</p>
      </div>
      <div ref="quickScroll" class="quick-chat-scroll">
        <template v-for="(item, index) in assistant.messages" :key="item.id || index">
        <article v-if="showQuickMessage(item)" :class="['quick-message', item.role]">
          <Sparkles v-if="item.role === 'assistant'" :size="14" />
          <section>
            <img v-if="item.role === 'user' && item.imagePreview" class="quick-message-image" :src="item.imagePreview" alt="随问题发送的屏幕截图" />
            <AssistantMindMap v-if="item.role === 'assistant' && item.responseMode === 'diagram' && !item.streaming" :content="item.content" compact />
            <div v-else-if="item.streaming && !item.content.trim()" class="quick-thinking" role="status" aria-live="polite"><LoaderCircle :size="14" />{{ item.statusText || "正在思考…" }}</div>
            <div v-else-if="item.content.trim()" class="quick-message-content" v-html="renderMarkdown(item.content)" />
            <div v-if="item.error" class="quick-message-error" role="alert">{{ item.error }}</div>
            <i v-if="item.streaming" class="typing-caret" />
          </section>
        </article>
        </template>
      </div>
      <div class="ai-composer">
        <textarea v-model="quickPrompt" placeholder="结合当前页面提问…" @keydown="handleQuickPromptKeydown" />
        <button title="发送" aria-label="发送助手问题" :disabled="assistant.sending || !quickPrompt.trim()" @click="sendQuickMessage">
          <Send :size="15" />
        </button>
      </div>
    </aside>
    </Transition>

    <GlobalSearchDialog v-model="searchOpen" :navigation-items="searchNavigation" />
    <SchoolIntelligenceToast />
  </div>
</template>
