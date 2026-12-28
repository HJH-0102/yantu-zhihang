import { ref } from 'vue'
import { defineStore } from 'pinia'

export const useAppearanceStore = defineStore('appearance', () => {
  const theme = ref<'light'>('light')
  const aiPanelOpen = ref(false)
  const commandOpen = ref(false)
  const scaleVersion = '3'
  const savedScale = localStorage.getItem('yantu.font-scale-version') === scaleVersion
    ? Number(localStorage.getItem('yantu.font-scale') || '1')
    : 1
  const fontScale = ref([0.95, 1, 1.1, 1.2].includes(savedScale) ? savedScale : 1)
  const applyFontScale = (value: number): void => {
    fontScale.value = value
    document.documentElement.style.setProperty('--ui-font-scale', String(value))
    localStorage.setItem('yantu.font-scale', String(value))
  }
  document.documentElement.dataset.theme = 'light'
  localStorage.setItem('yantu.theme', 'light')
  localStorage.setItem('yantu.font-scale-version', scaleVersion)
  applyFontScale(fontScale.value)

  return { theme, aiPanelOpen, commandOpen, fontScale, applyFontScale }
})
