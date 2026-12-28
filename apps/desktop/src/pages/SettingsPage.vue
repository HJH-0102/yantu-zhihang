<script setup lang="ts">
import { computed, onMounted, ref, watch } from "vue";
import { Archive, BookOpen, Braces, Database, Download, Eraser, Info, RefreshCw, Save, ServerCog, ShieldCheck, Target, Wifi } from "lucide-vue-next";
import { message, Modal } from "ant-design-vue";
import { api, setBackendConnection } from "@/services/api";
import { useAppearanceStore } from "@/stores/appearance";
import { majorSelectOptions, targetRegionOptions } from "@/constants/schoolPreferences";

const sections = ["通用与 AI", "学习", "择校", "代码", "数据与隐私", "关于"];
const activeSection = ref(sections[0]);
const provider = ref<"deepseek" | "xfyun_spark">("deepseek");
const configuredSecrets = ref({ deepseek: false, spark: false });
const maskedSecrets = ref({ deepseek: "", spark: "" });
const apiKey = ref("");
const editingApiKey = ref(false);
const baseUrl = ref("");
const model = ref("");
const credentialReady = ref(false);
const testing = ref(false);
const switching = ref(false);
const testResult = ref<{ status: string; message: string } | null>(null);
const savingPreferences = ref(false);
const busy = ref("");
const actionResult = ref("");
const environment = ref<any>(null);
const appInfo = ref<{ version: string; packaged: boolean }>({ version: "1.0.0", packaged: false });
const openAtLogin = ref(false);
const appearance = useAppearanceStore();
const savingStartup = ref(false);
const preferences = ref({ daily_study_hours: 5, expected_score: 330, target_major: "计算机技术", target_regions: ["华南"], risk_preference: "均衡" });

const providerLabel = computed(() => provider.value === "deepseek" ? "DeepSeek" : "讯飞星火");
const secretStatus = computed(() => credentialReady.value ? `${providerLabel.value} 凭据已就绪` : `${providerLabel.value} 凭据未完整配置`);
const maskedApiKey = computed(() => provider.value === "deepseek" ? maskedSecrets.value.deepseek : maskedSecrets.value.spark);

async function loadSecretDescription(name: "deepseek" | "xfyun_spark") {
  if (!window.yantu) return { configured: false, masked: "" };
  const description = await window.yantu.describeSecret(`${name}.api_key`);
  if (name === "deepseek") {
    configuredSecrets.value.deepseek = description.configured;
    maskedSecrets.value.deepseek = description.masked;
  } else {
    configuredSecrets.value.spark = description.configured;
    maskedSecrets.value.spark = description.masked;
  }
  return description;
}

watch(provider, async (next) => {
  baseUrl.value = next === "deepseek" ? "https://api.deepseek.com" : "https://spark-api-open.xf-yun.com/x2/";
  model.value = next === "deepseek" ? "deepseek-v4-flash" : "spark-x";
  apiKey.value = "";
  editingApiKey.value = false;
  const description = await loadSecretDescription(next);
  credentialReady.value = description.configured;
});

async function syncBackendConnection() {
  if (!window.yantu) return;
  const info = await window.yantu.getBackendInfo();
  if (info.status === "ready") {
    setBackendConnection(info);
    return;
  }
  setBackendConnection(await window.yantu.restartBackend());
}

async function saveAgentConfig() {
  switching.value = true;
  testResult.value = null;
  try {
    await api.put("/settings", { values: {
      "ai.provider": provider.value,
      [`${provider.value}.base_url`]: baseUrl.value.trim(),
      [`${provider.value}.model`]: model.value.trim(),
    } });
    const newApiKey = apiKey.value.trim();
    if (window.yantu && newApiKey) await window.yantu.setSecret(`${provider.value}.api_key`, newApiKey);
    const description = await loadSecretDescription(provider.value);
    credentialReady.value = description.configured;
    apiKey.value = "";
    editingApiKey.value = false;
    if (window.yantu) setBackendConnection(await window.yantu.restartBackend());
    message.success(`已保存 ${providerLabel.value} 模型服务配置`);
  } catch (error) {
    const value = error as { response?: { data?: { detail?: string } } };
    message.error(value.response?.data?.detail || "智能服务切换失败，请稍后重试");
  } finally { switching.value = false; }
}
async function testConnection() {
  if (switching.value) return;
  testing.value = true; testResult.value = null;
  try {
    await syncBackendConnection();
    const payload = { provider: provider.value, base_url: baseUrl.value.trim(), model: model.value.trim(), api_key: apiKey.value.trim() || undefined };
    testResult.value = (await api.post("/ai/providers/test", payload, { timeout: 45_000 })).data;
  } catch (error) {
    const value = error as { response?: { data?: { detail?: string } } };
    testResult.value = { status: "failed", message: value.response?.data?.detail || "智能服务连接失败" };
  } finally { testing.value = false; }
}
async function savePreferences() {
  savingPreferences.value = true;
  try {
    preferences.value = (await api.put("/settings/preferences", preferences.value)).data;
    message.success("学习与择校偏好已保存");
  } finally { savingPreferences.value = false; }
}
async function runAction(name: string, url: string) {
  busy.value = name; actionResult.value = "";
  try {
    const result = (await api.post(url)).data;
    actionResult.value = `${name}完成：${result.path || result.message || result.detail || result.status}`;
  } finally { busy.value = ""; }
}
async function toggleStartup(enabled: boolean) {
  if (!window.yantu) return;
  savingStartup.value = true;
  try {
    const result = await window.yantu.setLoginItem(enabled);
    openAtLogin.value = result.openAtLogin;
    message.success(result.openAtLogin ? "已启用开机自启" : "已关闭开机自启");
  } catch {
    openAtLogin.value = !enabled;
    message.error("开机自启设置失败");
  } finally { savingStartup.value = false; }
}
function restoreDemoData() {
  if (!window.yantu) return;
  Modal.confirm({
    title: "恢复演示数据",
    content: "此操作会清除当前本地学习记录、助手对话、上传资料和生成资源，并恢复展示用初始数据。接口凭据和应用设置不会被清除。",
    okText: "恢复演示数据",
    cancelText: "取消",
    okButtonProps: { danger: true },
    async onOk() {
      busy.value = "恢复演示数据";
      try {
        await window.yantu!.restoreDemoData();
        message.loading({ content: "正在恢复展示数据并重新启动应用", duration: 0 });
      } catch (error) {
        const value = error as Error;
        message.error(value.message || "演示数据恢复失败，请稍后重试");
      } finally { busy.value = ""; }
    },
  });
}

onMounted(async () => {
  const [settings, preferenceResult, codeEnvironment] = await Promise.all([
    api.get<Record<string, unknown>>("/settings").then((response) => response.data),
    api.get("/settings/preferences").then((response) => response.data),
    api.get("/code/environment").then((response) => response.data),
  ]);
  provider.value = settings["ai.provider"] === "xfyun_spark" ? "xfyun_spark" : "deepseek";
  const selectedPrefix = provider.value;
  baseUrl.value = String(settings[`${selectedPrefix}.base_url`] || (provider.value === "deepseek" ? "https://api.deepseek.com" : "https://spark-api-open.xf-yun.com/x2/"));
  model.value = String(settings[`${selectedPrefix}.model`] || (provider.value === "deepseek" ? "deepseek-v4-flash" : "spark-x"));
  preferences.value = preferenceResult;
  environment.value = codeEnvironment;
  if (window.yantu) {
    await Promise.all([loadSecretDescription("deepseek"), loadSecretDescription("xfyun_spark")]);
  }
  credentialReady.value = provider.value === "deepseek" ? configuredSecrets.value.deepseek : configuredSecrets.value.spark;
  if (window.yantu) appInfo.value = await window.yantu.getAppInfo();
  if (window.yantu) openAtLogin.value = (await window.yantu.getLoginItem()).openAtLogin;
});
</script>

<template>
  <div class="page-stack">
    <header class="page-heading"><div><p class="eyebrow">设置中心</p><h1>本地工作台设置</h1><p>客户端固定使用浅色界面，所有偏好与业务数据保存在本机。</p></div></header>
    <section class="settings-layout">
      <aside><button v-for="section in sections" :key="section" :class="{ active: activeSection === section }" @click="activeSection = section">{{ section }}</button></aside>
      <div class="settings-form">
        <template v-if="activeSection === '通用与 AI'">
          <div class="settings-panel-header"><ServerCog :size="18" /><div><h2>智能服务</h2><p>系统通过统一 Provider 接口接入可配置的大语言模型服务。</p></div></div>
          <a-alert :type="credentialReady ? 'success' : 'warning'" show-icon :message="secretStatus" description="模型服务参数可在本页直接编辑，保存后仅用于本机调用。" />
          <a-form layout="vertical" style="margin-top:16px">
            <a-form-item label="模型供应商"><a-segmented v-model:value="provider" :disabled="switching" block :options="[{ label: 'DeepSeek', value: 'deepseek' }, { label: '讯飞星火', value: 'xfyun_spark' }]" /></a-form-item>
            <a-form-item label="接口地址"><a-input v-model:value="baseUrl" placeholder="https://..." /></a-form-item>
            <a-form-item label="模型名称"><a-input v-model:value="model" placeholder="例如 spark-x" /></a-form-item>
            <a-form-item label="API 密钥">
              <a-space-compact v-if="credentialReady && !editingApiKey" block>
                <a-input data-testid="stored-api-key" :value="maskedApiKey" readonly aria-label="已保存的 API 密钥末四位" />
                <a-button @click="editingApiKey = true">更换密钥</a-button>
              </a-space-compact>
              <a-input-password v-else data-testid="new-api-key" v-model:value="apiKey" autocomplete="new-password" placeholder="输入新的 API 密钥" />
            </a-form-item>
            <a-space><a-button type="primary" :loading="switching" @click="saveAgentConfig"><Save :size="14" />保存模型服务</a-button><a-button :loading="testing" :disabled="switching" @click="testConnection"><Wifi :size="14" />测试当前连接</a-button></a-space>
          </a-form>
          <a-alert v-if="testResult" :type="testResult.status === 'success' ? 'success' : 'error'" show-icon :message="testResult.status === 'success' ? '连接成功' : '连接失败'" :description="testResult.message" />
          <a-alert style="margin-top:14px" message="凭据不会写入普通配置、数据库或诊断包；切换后新的 Agent 请求使用当前 Provider。" type="info" show-icon><template #icon><ShieldCheck /></template></a-alert>
          <div class="settings-inline-option"><div><strong>随系统启动</strong><small>登录 Windows 后自动打开客户端，可随时关闭。</small></div><a-switch :checked="openAtLogin" :loading="savingStartup" @change="toggleStartup" /></div>
          <div class="settings-inline-option"><div><strong>界面文字大小</strong><small>按屏幕尺寸和阅读习惯调整，不影响页面内容。</small></div><a-segmented :value="appearance.fontScale" :options="[{ label: '紧凑', value: 0.95 }, { label: '标准', value: 1 }, { label: '较大', value: 1.1 }, { label: '更大', value: 1.2 }]" @change="(value: string | number) => appearance.applyFontScale(Number(value))" /></div>
        </template>
        <template v-else-if="activeSection === '学习'">
          <div class="settings-panel-header"><BookOpen :size="18" /><div><h2>学习目标</h2><p>这些值会立即影响总览进度和每日投入目标。</p></div></div>
          <a-form layout="vertical"><a-form-item label="每日学习时长"><a-input-number v-model:value="preferences.daily_study_hours" :min="0.5" :max="16" :step="0.5" /> 小时</a-form-item><a-form-item label="目标总分"><a-input-number v-model:value="preferences.expected_score" :min="0" :max="500" style="width:180px" /></a-form-item><a-button type="primary" :loading="savingPreferences" @click="savePreferences"><Save :size="14" />保存学习目标</a-button></a-form>
        </template>
        <template v-else-if="activeSection === '择校'">
          <div class="settings-panel-header"><Target :size="18" /><div><h2>择校偏好</h2><p>用于确定性评分与风险分组，不会产生录取承诺。</p></div></div>
          <a-form layout="vertical"><a-form-item label="目标专业"><a-select v-model:value="preferences.target_major" :options="majorSelectOptions" show-search option-filter-prop="label" /></a-form-item><a-form-item label="目标地区"><a-checkbox-group v-model:value="preferences.target_regions" class="region-option-grid" :options="targetRegionOptions.map((value) => ({ label: value, value }))" /></a-form-item><a-form-item label="风险偏好"><a-segmented v-model:value="preferences.risk_preference" :options="['保守', '均衡', '进取']" block /></a-form-item><a-button type="primary" :loading="savingPreferences" :disabled="!preferences.target_regions.length" @click="savePreferences"><Save :size="14" />保存择校偏好</a-button></a-form>
        </template>
        <template v-else-if="activeSection === '代码'">
          <div class="settings-panel-header"><Braces :size="18" /><div><h2>代码运行环境</h2><p>显示当前客户端实际检测到的编译与运行能力。</p></div></div>
          <a-descriptions bordered :column="1" size="small"><a-descriptions-item label="Python">{{ environment?.python?.available ? environment.python.version : '不可用' }}</a-descriptions-item><a-descriptions-item label="C">{{ environment?.c?.available ? `${environment.c.source === 'bundled' ? '应用内置' : '本机'} · ${environment.c.version || '已检测'}` : '不可用' }}</a-descriptions-item><a-descriptions-item label="C++">{{ environment?.cpp?.available ? `${environment.cpp.source === 'bundled' ? '应用内置' : '本机'} · ${environment.cpp.version || '已检测'}` : '不可用' }}</a-descriptions-item></a-descriptions>
          <a-alert v-if="environment?.compiler_installation?.status === 'action_required'" type="warning" show-icon style="margin-top:14px" :message="environment.compiler_installation.summary" description="代码实验室仍可运行 Python；启用 C/C++ 前请先安装本机编译器并重新启动客户端。"><template #description><div>{{ environment.compiler_installation.summary }}。推荐使用 MSYS2 UCRT64 MinGW-w64。</div><a :href="environment.compiler_installation.recommended.url" target="_blank" rel="noreferrer">打开安装页面</a><div class="settings-command">{{ environment.compiler_installation.recommended.command }}</div></template></a-alert>
          <a-alert v-else type="success" show-icon style="margin-top:14px" message="C/C++ 编译器已就绪" :description="environment?.compiler_installation?.summary" />
          <a-alert type="warning" show-icon style="margin-top:14px" :message="environment?.security_notice || '代码在受限本地进程中运行'" /><a-button type="primary" href="#/code-lab" style="margin-top:14px">打开代码实验室</a-button>
        </template>
        <template v-else-if="activeSection === '数据与隐私'">
          <div class="settings-panel-header"><Database :size="18" /><div><h2>数据与隐私</h2><p>备份、导出和索引维护均排除安全存储中的密钥。</p></div></div>
          <a-alert v-if="actionResult" type="success" show-icon :message="actionResult" style="margin-bottom:12px" />
          <div class="settings-action-list"><button @click="runAction('备份', '/settings/backup')"><Archive :size="17" /><span><strong>备份本地数据</strong><small>创建 SQLite 一致性快照</small></span><RefreshCw v-if="busy === '备份'" class="spinning" :size="14" /></button><button @click="runAction('导出', '/settings/export')"><Download :size="17" /><span><strong>导出业务数据</strong><small>生成不含密钥的审计 JSON</small></span></button><button @click="runAction('重建索引', '/settings/rebuild-index')"><RefreshCw :size="17" /><span><strong>重建本地索引</strong><small>保留原始资料与结构化数据</small></span></button></div>
          <a-button danger :loading="busy === '恢复演示数据'" style="margin-top:14px" @click="restoreDemoData"><Eraser :size="14" />恢复演示数据</a-button>
          <a-button href="#/diagnostics" style="margin-top:14px;margin-left:8px">打开系统诊断</a-button>
        </template>
        <template v-else>
          <div class="settings-panel-header"><Info :size="18" /><div><h2>关于研途智航</h2><p>基于LLM的个性化考研学习多智能体系统</p></div></div>
          <a-descriptions bordered :column="1" size="small"><a-descriptions-item label="版本">v{{ appInfo.version }}</a-descriptions-item><a-descriptions-item label="运行形态">{{ appInfo.packaged ? '已安装客户端' : '本地客户端' }}</a-descriptions-item><a-descriptions-item label="数据位置">本机数据目录</a-descriptions-item><a-descriptions-item label="学习辅助">分析、检索与个性化建议</a-descriptions-item></a-descriptions>
        </template>
      </div>
    </section>
  </div>
</template>
