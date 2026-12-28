import { expect, test } from '@playwright/test'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const surfaces = [
  { route: '/dashboard', name: 'dashboard', ready: '[data-testid="page-dashboard"]' },
  { route: '/school-recommendation', name: 'school-recommendation', ready: '[data-testid="page-school-recommendation"]' },
  { route: '/schools', name: 'school-directory', ready: '.schools-directory-page' },
  { route: '/data-center', name: 'data-center', ready: '.document-list' },
  { route: '/questions', name: 'questions', ready: '[data-testid="page-questions"]' },
  { route: '/resource-studio', name: 'resources', ready: '.studio-page' },
  { route: '/assistant', name: 'assistant', ready: '.assistant-page' },
  { route: '/code-lab', name: 'code-lab', ready: '.code-lab-page' },
]

test('captures representative product surfaces at normal and fullscreen sizes', async ({ page }) => {
  for (const viewport of [
    { name: 'normal', width: 1174, height: 826 },
    { name: 'fullscreen', width: 2560, height: 1400 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height })

    for (const surface of surfaces) {
      await page.goto(`/#${surface.route}`)
      await expect(page.locator('.app-shell')).toBeVisible()
      await expect(page.locator('.content-area')).toBeVisible()
      await expect(page).toHaveURL(new RegExp(`#${surface.route.replaceAll('/', '\\/')}$`))
      await expect(page.locator(surface.ready).first()).toBeVisible()
      await page.locator('.ant-skeleton').first().waitFor({ state: 'detached', timeout: 5_000 }).catch(() => undefined)
      await expect.poll(async () => page.evaluate(() => document.body.scrollWidth <= window.innerWidth + 1)).toBe(true)
      await page.screenshot({
        path: resolve(workspaceRoot, `output/playwright/ui-${surface.name}-${viewport.name}.png`),
        animations: 'disabled',
      })
    }
  }
})
