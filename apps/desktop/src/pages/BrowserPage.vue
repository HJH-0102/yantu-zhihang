<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import { useRoute } from "vue-router";
import { ArrowLeft, ArrowRight, CheckCircle2, ExternalLink, Globe2, LoaderCircle, RotateCw, ShieldCheck, X } from "lucide-vue-next";
import { api } from "@/services/api";
import "@/assets/browser.css";

interface WebResource {
  id: number;
  title: string;
  url: string;
  excerpt: string;
  source_name: string;
  source_domain: string;
  official: boolean;
  safety_status: string;
  verification_status: string;
  credibility_score: number;
  published_at: string | null;
  fetched_at: string;
  evidence: {
    content_hash: string;
    discovered_on: string | null;
    write_policy: string;
    agent_screened: boolean;
  };
}

interface ElectronWebview extends HTMLElement {
  reload(): void;
  stop(): void;
  goBack(): void;
  goForward(): void;
  canGoBack(): boolean;
  canGoForward(): boolean;
  getURL(): string;
}

interface DidFailLoadEvent extends Event {
  errorCode?: number;
  errorDescription?: string;
  isMainFrame?: boolean;
}

const route = useRoute();
const resource = ref<WebResource | null>(null);
const webview = ref<ElectronWebview | null>(null);
const loading = ref(true);
const pageLoading = ref(true);
const pageReady = ref(false);
const slowLoading = ref(false);
const error = ref("");
const currentUrl = ref("");
const canGoBack = ref(false);
const canGoForward = ref(false);
const verifying = ref(false);
let attachedWebview: ElectronWebview | null = null;
let slowLoadingTimer: ReturnType<typeof setTimeout> | null = null;

const loadingLabel = computed(() => {
  if (slowLoading.value && pageReady.value) return "部分资源响应较慢，正文可继续浏览";
  if (slowLoading.value) return "来源页面响应较慢，可停止后重试";
  if (pageReady.value) return "正文已显示，正在加载其余资源";
  return "正在连接来源页面";
});

const verificationLabel = computed(() => ({
  source_verified: "来源已核验",
  agent_screened: "来源与内容已复核",
  domain_verified: "官方域名已核验",
  review_required: "建议交叉核对",
  user_verified: "原文已核对",
}[resource.value?.verification_status || ""] || "待核对"));

function updateNavigationState() {
  if (!webview.value) return;
  currentUrl.value = webview.value.getURL() || resource.value?.url || "";
  canGoBack.value = webview.value.canGoBack();
  canGoForward.value = webview.value.canGoForward();
}

function clearSlowLoadingTimer() {
  if (slowLoadingTimer) clearTimeout(slowLoadingTimer);
  slowLoadingTimer = null;
}

function beginPageLoading() {
  clearSlowLoadingTimer();
  error.value = "";
  pageLoading.value = true;
  pageReady.value = false;
  slowLoading.value = false;
  slowLoadingTimer = setTimeout(() => {
    if (pageLoading.value) slowLoading.value = true;
  }, 8000);
}

function markPageReady() {
  pageReady.value = true;
  updateNavigationState();
}

function finishPageLoading() {
  clearSlowLoadingTimer();
  pageLoading.value = false;
  pageReady.value = true;
  slowLoading.value = false;
  updateNavigationState();
}

function handleLoadFailure(event: Event) {
  const failure = event as DidFailLoadEvent;
  if (failure.errorCode === -3 || failure.isMainFrame === false) return;
  clearSlowLoadingTimer();
  pageLoading.value = false;
  slowLoading.value = false;
  error.value = failure.errorDescription
    ? `原文加载失败：${failure.errorDescription}`
    : "原文加载失败，可稍后重试";
}

function detachWebviewListeners() {
  if (!attachedWebview) return;
  attachedWebview.removeEventListener("did-start-loading", beginPageLoading);
  attachedWebview.removeEventListener("dom-ready", markPageReady);
  attachedWebview.removeEventListener("did-finish-load", markPageReady);
  attachedWebview.removeEventListener("did-stop-loading", finishPageLoading);
  attachedWebview.removeEventListener("did-navigate", updateNavigationState);
  attachedWebview.removeEventListener("did-navigate-in-page", updateNavigationState);
  attachedWebview.removeEventListener("did-fail-load", handleLoadFailure);
  attachedWebview = null;
}

function attachWebviewListeners(view: ElectronWebview) {
  if (attachedWebview === view) return;
  detachWebviewListeners();
  attachedWebview = view;
  view.addEventListener("did-start-loading", beginPageLoading);
  view.addEventListener("dom-ready", markPageReady);
  view.addEventListener("did-finish-load", markPageReady);
  view.addEventListener("did-stop-loading", finishPageLoading);
  view.addEventListener("did-navigate", updateNavigationState);
  view.addEventListener("did-navigate-in-page", updateNavigationState);
  view.addEventListener("did-fail-load", handleLoadFailure);
  beginPageLoading();
}

function reloadPage() {
  beginPageLoading();
  webview.value?.reload();
}

function stopPageLoading() {
  webview.value?.stop();
  clearSlowLoadingTimer();
  pageLoading.value = false;
  slowLoading.value = false;
  updateNavigationState();
}

async function openInSystemBrowser() {
  const url = currentUrl.value || resource.value?.url;
  if (!url) return;
  if (window.yantu) await window.yantu.openExternal(url);
  else window.open(url, "_blank", "noopener,noreferrer");
}

async function verify() {
  if (!resource.value) return;
  verifying.value = true;
  try {
    resource.value = (await api.post(`/web-resources/${resource.value.id}/verify`)).data;
  } finally {
    verifying.value = false;
  }
}

watch(webview, (view) => {
  if (view) attachWebviewListeners(view);
  else detachWebviewListeners();
}, { flush: "post" });

onMounted(async () => {
  try {
    resource.value = (await api.get(`/web-resources/${route.params.resourceId}`)).data;
    currentUrl.value = resource.value?.url || "";
  } catch (caught) {
    error.value = caught instanceof Error ? caught.message : "网页资源加载失败";
  } finally {
    loading.value = false;
  }
});

onBeforeUnmount(() => {
  clearSlowLoadingTimer();
  detachWebviewListeners();
});
</script>

<template>
  <div class="browser-page">
    <a-skeleton v-if="loading" active :paragraph="{ rows: 10 }" />
    <a-result v-else-if="error && !resource" status="error" title="无法打开网页" :sub-title="error" />
    <template v-else-if="resource">
      <header class="browser-toolbar">
        <button type="button" class="icon-button" title="后退" aria-label="后退" :disabled="!canGoBack" @click="webview?.goBack()"><ArrowLeft :size="17" /></button>
        <button type="button" class="icon-button" title="前进" aria-label="前进" :disabled="!canGoForward" @click="webview?.goForward()"><ArrowRight :size="17" /></button>
        <button v-if="pageLoading" type="button" class="icon-button" title="停止加载" aria-label="停止加载" @click="stopPageLoading"><X :size="17" /></button>
        <button v-else type="button" class="icon-button" title="刷新" aria-label="刷新页面" @click="reloadPage"><RotateCw :size="16" /></button>
        <div class="browser-address">
          <ShieldCheck :size="15" /><span>{{ currentUrl }}</span>
        </div>
        <span v-if="pageLoading" class="browser-load-label" :class="{ slow: slowLoading }">
          <LoaderCircle :size="14" />{{ loadingLabel }}
        </span>
        <span class="browser-source"><Globe2 :size="14" />{{ resource.source_domain }}</span>
        <button type="button" class="icon-button" title="在系统浏览器打开" aria-label="在系统浏览器打开" @click="openInSystemBrowser"><ExternalLink :size="16" /></button>
      </header>
      <section class="browser-evidence-bar">
        <div>
          <ShieldCheck :size="16" />
          <span><strong>{{ verificationLabel }}</strong><small>{{ resource.source_name }} · 可信度 {{ Math.round(resource.credibility_score * 100) }}%</small></span>
        </div>
        <div class="evidence-policy">
          <span>证据范围：网页原文</span><span>写入策略：核对后确认</span>
        </div>
        <a-button size="small" :loading="verifying" :disabled="resource.verification_status === 'user_verified'" @click="verify">
          <CheckCircle2 :size="14" />{{ resource.verification_status === "user_verified" ? "已核对" : "标记已核对" }}
        </a-button>
      </section>
      <div class="browser-notices">
        <a-alert v-if="error" type="error" show-icon :message="error" closable @close="error = ''" />
      </div>
      <div class="browser-content">
        <div v-if="pageLoading" class="browser-loading" :class="{ slow: slowLoading }" aria-hidden="true"><span /></div>
        <webview ref="webview" :src="resource.url" partition="persist:yantu-browser" allowpopups />
      </div>
    </template>
  </div>
</template>
