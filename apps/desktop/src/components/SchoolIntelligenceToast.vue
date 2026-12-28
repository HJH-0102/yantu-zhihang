<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { useRouter } from "vue-router";
import { CheckCircle2, CircleAlert, RefreshCw, School, X } from "lucide-vue-next";
import { api } from "@/services/api";

type SyncStatus = "loading" | "success" | "error";

const router = useRouter();
const visible = ref(false);
const status = ref<SyncStatus>("loading");
const title = ref("正在检索院校最新消息");
const detail = ref("根据目标院校与收藏院校筛选官方来源");
let closeTimer: number | undefined;

function scheduleClose(delay = 6000): void {
  window.clearTimeout(closeTimer);
  closeTimer = window.setTimeout(() => { visible.value = false; }, delay);
}

async function refreshOnStartup(): Promise<void> {
  try {
    const context = (await api.get("/school-intelligence/context", { timeout: 6_000 })).data.items;
    if (!context.length) return;
  } catch {
    return;
  }

  status.value = "loading";
  title.value = "正在检索院校最新消息";
  detail.value = "根据目标院校与收藏院校筛选官方来源";
  try {
    const result = (
      await api.post("/notifications/sync-school-intelligence", undefined, { timeout: 45_000 })
    ).data;
    if (result.status !== "skipped" && (result.created || result.updated)) {
      visible.value = true;
      status.value = "success";
      title.value = "院校情报已更新";
      detail.value = `新增 ${result.created || 0} 条，更新 ${result.updated || 0} 条已筛选情报`;
      scheduleClose();
    }
    window.dispatchEvent(new CustomEvent("school-intelligence-updated"));
  } catch {
    visible.value = false;
  }
}

function openNotifications(): void {
  visible.value = false;
  void router.push("/notifications");
}

onMounted(() => void refreshOnStartup());
onBeforeUnmount(() => window.clearTimeout(closeTimer));
</script>

<template>
  <Transition name="intelligence-toast">
    <aside v-if="visible" class="startup-intelligence-toast" :class="status" aria-live="polite" @click="openNotifications">
      <div class="toast-status-icon">
        <RefreshCw v-if="status === 'loading'" :size="17" />
        <CheckCircle2 v-else-if="status === 'success'" :size="17" />
        <CircleAlert v-else :size="17" />
      </div>
      <div><strong>{{ title }}</strong><span>{{ detail }}</span></div>
      <School :size="15" class="toast-school" />
      <button title="关闭提示" aria-label="关闭提示" @click.stop="visible = false"><X :size="14" /></button>
    </aside>
  </Transition>
</template>

<style scoped>
.startup-intelligence-toast{position:fixed;right:22px;bottom:42px;z-index:30;display:grid;grid-template-columns:32px minmax(220px,1fr) 20px 24px;align-items:center;gap:8px;width:min(390px,calc(100vw - 32px));padding:11px 10px;border:1px solid #b9cbed;border-radius:6px;background:#fff;box-shadow:0 10px 28px rgba(44,66,98,.16);cursor:pointer}.toast-status-icon{width:30px;height:30px;display:grid;place-items:center;border-radius:5px;background:#edf4ff;color:#3269dd}.startup-intelligence-toast.loading .toast-status-icon svg{animation:toast-spin 1.2s linear infinite}.startup-intelligence-toast.success{border-color:#b7decf}.startup-intelligence-toast.success .toast-status-icon{background:#e8f6f0;color:#218262}.startup-intelligence-toast.error{border-color:#ead2a5}.startup-intelligence-toast.error .toast-status-icon{background:#fff6e6;color:#a57016}.startup-intelligence-toast strong,.startup-intelligence-toast span{display:block}.startup-intelligence-toast strong{font-size: var(--type-body-sm);color:var(--text)}.startup-intelligence-toast span{margin-top:2px;font-size: var(--type-caption);color:var(--muted)}.toast-school{color:#8a98aa}.startup-intelligence-toast button{width:24px;height:24px;display:grid;place-items:center;border:0;border-radius:4px;background:transparent;color:var(--muted)}.startup-intelligence-toast button:hover{background:#eef1f4;color:var(--text)}.intelligence-toast-enter-active,.intelligence-toast-leave-active{transition:opacity .18s ease,transform .18s ease}.intelligence-toast-enter-from,.intelligence-toast-leave-to{opacity:0;transform:translateY(8px)}@keyframes toast-spin{to{transform:rotate(360deg)}}@media(prefers-reduced-motion:reduce){.startup-intelligence-toast.loading .toast-status-icon svg{animation:none}}@media(max-width:600px){.startup-intelligence-toast{right:16px;bottom:38px;grid-template-columns:32px minmax(0,1fr) 24px}.toast-school{display:none}}
</style>
