export type TypographyRole =
  | 'micro'
  | 'caption-xs'
  | 'caption'
  | 'label'
  | 'body-sm'
  | 'body'
  | 'body-lg'
  | 'control'
  | 'heading-xs'
  | 'heading-sm'
  | 'heading-md'
  | 'heading-lg'
  | 'title-sm'
  | 'title'
  | 'display-sm'
  | 'display'
  | 'display-lg'

const fallbackPixels: Record<TypographyRole, number> = {
  micro: 9,
  'caption-xs': 10,
  caption: 11,
  label: 12,
  'body-sm': 13,
  body: 14,
  'body-lg': 15,
  control: 16,
  'heading-xs': 16,
  'heading-sm': 18,
  'heading-md': 20,
  'heading-lg': 22,
  'title-sm': 24,
  title: 28,
  'display-sm': 28,
  display: 32,
  'display-lg': 42,
}

export function typographyPx(role: TypographyRole): number {
  if (typeof document === 'undefined') return fallbackPixels[role]
  const probe = document.createElement('span')
  probe.style.cssText = `position:fixed;visibility:hidden;font-size:var(--type-${role})`
  document.documentElement.appendChild(probe)
  const value = Number.parseFloat(getComputedStyle(probe).fontSize)
  probe.remove()
  return Number.isFinite(value) ? value : fallbackPixels[role]
}
