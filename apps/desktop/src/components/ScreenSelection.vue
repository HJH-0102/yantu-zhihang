<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";
import { Check, X } from "lucide-vue-next";

const start = ref<{ x: number; y: number; pointerId: number } | null>(null);
const box = ref<{ x: number; y: number; width: number; height: number } | null>(null);
const background = ref("");
const confirming = ref(false);
const loading = ref(true);
const selectionError = ref("");
function begin(event: PointerEvent): void {
  if (event.button !== 0 || confirming.value) return;
  (event.currentTarget as HTMLElement).setPointerCapture?.(event.pointerId);
  start.value = { x: event.clientX, y: event.clientY, pointerId: event.pointerId };
  box.value = null;
}
function move(event: PointerEvent): void {
  if (!start.value) return;
  box.value = { x: Math.min(start.value.x, event.clientX), y: Math.min(start.value.y, event.clientY), width: Math.abs(event.clientX - start.value.x), height: Math.abs(event.clientY - start.value.y) };
}
function finishDrawing(event: PointerEvent): void {
  if (start.value?.pointerId !== event.pointerId) return;
  start.value = null;
  if (box.value && (box.value.width <= 16 || box.value.height <= 16)) box.value = null;
}
async function confirm(): Promise<void> {
  if (!box.value || confirming.value) return;
  confirming.value = true;
  selectionError.value = "";
  const rect = {
    x: Number(box.value.x),
    y: Number(box.value.y),
    width: Number(box.value.width),
    height: Number(box.value.height),
  };
  try { await window.yantu?.completeScreenSelection(rect); }
  catch (error) {
    confirming.value = false;
    selectionError.value = error instanceof Error ? error.message : "截图处理失败，请重新确认选区。";
  }
}
async function cancel(): Promise<void> {
  try { await window.yantu?.cancelScreenSelection(); }
  catch (error) {
    confirming.value = false;
    selectionError.value = error instanceof Error ? error.message : "无法取消截图，请按 Esc 返回。";
  }
}
function keydown(event: KeyboardEvent): void {
  if (event.key === "Escape") cancel();
  if (event.key === "Enter" && box.value) confirm();
}
const toolbarStyle = computed(() => {
  if (!box.value) return {};
  const width = 132;
  const left = Math.min(window.innerWidth - width - 12, Math.max(12, box.value.x + box.value.width - width));
  const preferredTop = box.value.y + box.value.height + 8;
  const top = preferredTop + 44 < window.innerHeight ? preferredTop : Math.max(12, box.value.y - 44);
  return { left: `${left}px`, top: `${top}px` };
});
const selectionStyle = computed(() => {
  if (!box.value || !background.value) return {};
  return {
    left: `${box.value.x}px`, top: `${box.value.y}px`, width: `${box.value.width}px`, height: `${box.value.height}px`,
    backgroundImage: `url(${background.value})`, backgroundPosition: `-${box.value.x}px -${box.value.y}px`,
    backgroundSize: `${window.innerWidth}px ${window.innerHeight}px`,
  };
});
const layerStyle = computed(() => background.value ? { backgroundImage: `url(${background.value})` } : {});
onMounted(async () => {
  window.addEventListener("keydown", keydown);
  try { background.value = (await window.yantu?.getScreenSelectionFrame())?.preview || ""; }
  catch (error) { selectionError.value = error instanceof Error ? error.message : "无法载入冻结画面。"; }
  finally { loading.value = false; }
});
onBeforeUnmount(() => {
  window.removeEventListener("keydown", keydown);
});
</script>

<template><main class="selection-layer" :style="layerStyle" @pointerdown="begin" @pointermove="move" @pointerup="finishDrawing"><section v-if="box" class="selection-box" :style="selectionStyle"><span>{{ Math.round(box.width) }} × {{ Math.round(box.height) }}</span></section><div v-if="box" class="selection-toolbar" :style="toolbarStyle" @pointerdown.stop @pointerup.stop><button type="button" title="取消截图" aria-label="取消截图" @click.stop="cancel"><X :size="17" /></button><button type="button" class="confirm" title="完成截图" aria-label="完成截图" :disabled="confirming" @click.stop="confirm"><Check :size="18" /></button></div><p>{{ selectionError || (loading ? '正在准备截图画面…' : confirming ? '正在生成截图…' : box ? '确认选区后截图 · Enter 完成 · Esc 取消' : '拖拽框选要添加到对话的区域 · Esc 取消') }}</p></main></template>

<style scoped>.selection-layer{position:fixed;inset:0;cursor:crosshair;background:#101827 center/100% 100% no-repeat;user-select:none;touch-action:none}.selection-layer::before{content:"";position:absolute;inset:0;background:rgba(9,18,32,.48);pointer-events:none}.selection-box{position:absolute;z-index:1;box-sizing:border-box;border:2px solid #5b8cff;background-repeat:no-repeat;box-shadow:0 0 0 1px rgba(255,255,255,.3)}.selection-box>span{position:absolute;left:-2px;top:-27px;padding:4px 7px;border-radius:4px;background:#2457bd;color:#fff;font:var(--type-body-sm)/1.2 Consolas,monospace}.selection-toolbar{position:fixed;z-index:3;width:132px;height:38px;display:flex;align-items:center;justify-content:flex-end;gap:6px;padding:4px 6px;border:1px solid rgba(255,255,255,.24);border-radius:6px;background:#17243a;box-shadow:0 8px 24px rgba(0,0,0,.3);cursor:default}.selection-toolbar button{width:30px;height:30px;display:grid;place-items:center;border:0;border-radius:4px;background:transparent;color:#dbe6f7;cursor:pointer}.selection-toolbar button:hover{background:#263650}.selection-toolbar .confirm{background:#5b8cff;color:#fff}.selection-toolbar .confirm:hover{background:#4778df}.selection-toolbar button:disabled{opacity:.55;cursor:wait}.selection-layer>p{position:fixed;z-index:3;left:50%;bottom:28px;transform:translateX(-50%);margin:0;padding:8px 13px;background:rgba(17,28,45,.88);color:#fff;border-radius:5px;font-size: var(--type-body)}</style>
