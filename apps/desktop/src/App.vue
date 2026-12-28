<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { RouterView } from 'vue-router'
import AppShell from '@/layouts/AppShell.vue'
import StartupOverlay from '@/components/StartupOverlay.vue'
import DesktopCompanion from '@/components/DesktopCompanion.vue'
import ScreenSelection from '@/components/ScreenSelection.vue'
import { useSystemStore } from '@/stores/system'
import { useAppearanceStore } from '@/stores/appearance'
import { typographyPx } from '@/theme/typography'
import { useProductMotion } from '@/composables/useProductMotion'
import zhCN from 'ant-design-vue/es/locale/zh_CN'

const system = useSystemStore()
const appearance = useAppearanceStore()
const motion = useProductMotion()
const componentFontSize = computed(() => {
  appearance.fontScale
  return Math.round(typographyPx('control'))
})
const shellReady = ref(false)
const desktopMode = computed(() => {
  const mode = new URLSearchParams(window.location.search).get('window')
  const marker = window.location.hash.match(/^#__desktop_(floating|assistant|selection)$/)?.[1] as 'floating' | 'assistant' | 'selection' | undefined
  if (marker) return marker
  return mode === 'floating' || mode === 'assistant' || mode === 'selection' ? mode : null
})
if (desktopMode.value) {
  document.documentElement.style.background = 'transparent'
  document.body.style.background = 'transparent'
  document.documentElement.classList.add('desktop-overlay-window')
  document.documentElement.classList.add(`desktop-${desktopMode.value}-window`)
}
onMounted(async () => {
  if (desktopMode.value) return
  await system.initialize()
  shellReady.value = true
})
</script>

<template>
  <a-config-provider :locale="zhCN" :style="desktopMode ? { background: 'transparent' } : undefined" :theme="{ token: { borderRadius: 8, colorPrimary: '#3569d4', colorInfo: '#3569d4', colorSuccess: '#18745f', colorWarning: '#a86612', colorError: '#bd3e4d', fontSize: componentFontSize, fontFamily: 'Segoe UI Variable, Segoe UI, Microsoft YaHei UI, Microsoft YaHei, sans-serif' } }">
    <ScreenSelection v-if="desktopMode === 'selection'" />
    <DesktopCompanion v-else-if="desktopMode" :mode="desktopMode" />
    <template v-else-if="!system.ready || !shellReady"><StartupOverlay /></template>
    <AppShell v-else>
      <RouterView v-slot="{ Component, route }">
        <Transition
          mode="out-in"
          :css="false"
          @enter="motion.enterPage"
          @leave="motion.leavePage"
          @enter-cancelled="motion.cancel"
          @leave-cancelled="motion.cancel"
        >
          <component :is="Component" :key="route.fullPath" />
        </Transition>
      </RouterView>
    </AppShell>
  </a-config-provider>
</template>
