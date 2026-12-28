import { computed, onBeforeUnmount, onMounted, ref } from "vue";

export interface ScreenCaptureAttachment {
  captureId: string;
  preview: string;
  summary: string;
  status: "processing" | "ready" | "failed";
}

function normalizeScreenSummary(value: string): string {
  return value
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line) => line.trim().replace(/^#{1,6}\s+/, "").replace(/\*\*(.*?)\*\*/g, "$1"))
    .filter(Boolean)
    .join("\n")
    .slice(0, 8000);
}

export function useScreenCapture() {
  const screenshot = ref<ScreenCaptureAttachment | null>(null);
  const capturing = ref(false);
  const captureError = ref("");
  const previewOpen = ref(false);
  const contextualizing = ref(false);
  const understanding = computed(() => screenshot.value?.status === "processing" || contextualizing.value);
  let pendingUnderstanding: { captureId: string; summary: string; error?: string } | null = null;
  let removeUnderstoodListener: (() => void) | undefined;

  async function captureScreen(): Promise<void> {
    if (!window.yantu || capturing.value) return;
    capturing.value = true;
    captureError.value = "";
    try {
      const captured = await window.yantu.selectScreen();
      screenshot.value = { ...captured, status: captured.summary.trim() ? "ready" : "processing" };
      if (pendingUnderstanding?.captureId === captured.captureId) {
        applyUnderstanding(pendingUnderstanding);
        pendingUnderstanding = null;
      }
    } catch (error) {
      const detail = error instanceof Error ? error.message : "截图未能添加，请重新截图。";
      if (!detail.includes("已取消截图")) captureError.value = detail;
    } finally {
      capturing.value = false;
    }
  }

  function clearScreenshot(): void {
    const captureId = screenshot.value?.captureId;
    screenshot.value = null;
    previewOpen.value = false;
    captureError.value = "";
    if (captureId) void window.yantu?.discardScreenContext(captureId);
  }

  async function screenshotPrompt(message: string): Promise<string> {
    const attachment = screenshot.value;
    if (!attachment) return message;
    if (!window.yantu) throw new Error("当前环境不支持截图内容理解。");
    contextualizing.value = true;
    captureError.value = "";
    try {
      const retry = attachment.status === "failed";
      if (retry && screenshot.value?.captureId === attachment.captureId) screenshot.value.status = "processing";
      const result = await window.yantu.getScreenContext(attachment.captureId, retry);
      const summary = normalizeScreenSummary(result.summary);
      if (!summary) throw new Error("图片理解服务未返回有效内容");
      if (screenshot.value?.captureId === attachment.captureId) {
        screenshot.value.summary = summary;
        screenshot.value.status = "ready";
      }
      return `${message}\n\n[屏幕截图理解]\n${summary}`;
    } catch (error) {
      const detail = error instanceof Error ? error.message : "截图内容识别失败，请重试。";
      captureError.value = detail;
      if (screenshot.value?.captureId === attachment.captureId) screenshot.value.status = "failed";
      throw error;
    } finally {
      contextualizing.value = false;
    }
  }

  function applyUnderstanding(value: { captureId: string; summary: string; error?: string }): void {
    if (!screenshot.value || screenshot.value.captureId !== value.captureId) return;
    if (value.error) {
      screenshot.value.status = "failed";
      captureError.value = `截图内容识别失败：${value.error}`;
      return;
    }
    screenshot.value.summary = value.summary;
    screenshot.value.status = value.summary.trim() ? "ready" : "processing";
  }

  onMounted(() => {
    removeUnderstoodListener = window.yantu?.onScreenUnderstood((value) => {
      if (screenshot.value?.captureId === value.captureId) applyUnderstanding(value);
      else pendingUnderstanding = value;
    });
  });
  onBeforeUnmount(() => removeUnderstoodListener?.());

  return {
    screenshot,
    capturing,
    captureError,
    previewOpen,
    contextualizing,
    understanding,
    captureScreen,
    clearScreenshot,
    screenshotPrompt,
  };
}
