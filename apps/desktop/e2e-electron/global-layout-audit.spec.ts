import { _electron as electron, expect, test } from '@playwright/test'
import { rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-global-layout-e2e')

const routes = [
  '/dashboard',
  '/profile',
  '/school-recommendation',
  '/schools',
  '/schools/1/programs/1',
  '/school-compare?ids=1,2',
  '/data-center',
  '/plan',
  '/courses',
  '/resource-studio',
  '/courses/1/workspace',
  '/courses/1/knowledge-graph',
  '/formula-cards',
  '/questions',
  '/practice/1',
  '/exams',
  '/wrong-book',
  '/code-lab',
  '/simulators',
  '/assistant',
  '/interview',
  '/watchlist',
  '/notifications',
  '/agent-trace',
  '/settings',
  '/diagnostics',
  '/browser/1',
  '/onboarding',
]

test('audits all primary pages at compact and full-screen sizes', async () => {
  rmSync(testData, { recursive: true, force: true })
  const app = await electron.launch({
    args: ['.', '--no-sandbox'],
    cwd: desktopRoot,
    env: {
      ...process.env,
      VITE_DEV_SERVER_URL: 'http://127.0.0.1:5173',
      YANTU_PYTHON: python,
      YANTU_USER_DATA_DIR: testData,
    },
  })

  try {
    const main = await app.firstWindow()
    await main.waitForLoadState('domcontentloaded')
    await expect(main.locator('.app-shell')).toBeVisible()
    await expect.poll(() => main.evaluate(() => getComputedStyle(document.documentElement).getPropertyValue('--ui-font-scale').trim())).toBe('1')

    for (const viewport of [
      { width: 1174, height: 826, name: 'compact' },
      { width: 2560, height: 1400, name: 'fullscreen' },
    ]) {
      await app.evaluate(({ BrowserWindow }, size) => BrowserWindow.getAllWindows()[0]?.setSize(size.width, size.height), viewport)
      const report: Array<Record<string, unknown>> = []

      for (const route of routes) {
        await main.evaluate((path) => { window.location.hash = path }, route)
        await main.waitForTimeout(650)
        await expect(main.locator('.route-fade-enter-active, .route-fade-leave-active')).toHaveCount(0)
        await main.locator('.ant-skeleton').first().waitFor({ state: 'detached', timeout: 5_000 }).catch(() => undefined)
        const metrics = await main.locator('.content-area').evaluate((content) => {
          const viewportWidth = window.innerWidth
          const contentRect = content.getBoundingClientRect()
          const root = content.querySelector(':scope > :not(.page-context)') as HTMLElement | null
          const overflow = [...content.querySelectorAll<HTMLElement>('*')]
            .filter((element) => {
              const style = getComputedStyle(element)
              if (style.display === 'none' || style.visibility === 'hidden' || style.position === 'fixed') return false
              const rect = element.getBoundingClientRect()
              return rect.width > 2 && rect.right > viewportWidth + 2
            })
            .slice(0, 4)
            .map((element) => ({
              className: String(element.className).slice(0, 100),
              right: Math.round(element.getBoundingClientRect().right),
            }))

          return {
            rootClass: root?.className || '',
            pageScroll: Math.max(0, content.scrollHeight - content.clientHeight),
            horizontalScroll: Math.max(0, content.scrollWidth - content.clientWidth),
            rootWidth: Math.round(root?.getBoundingClientRect().width || 0),
            availableWidth: Math.round(contentRect.width),
            sections: root
              ? [...root.children].map((element) => ({
                  className: String((element as HTMLElement).className).slice(0, 80),
                  height: Math.round(element.getBoundingClientRect().height),
                }))
              : [],
            overflow,
          }
        })
        report.push({ route, ...metrics })

        const routeName = route.slice(1).replace(/[^a-zA-Z0-9-]+/g, '-') || 'dashboard'
        await main.screenshot({
          path: resolve(workspaceRoot, `output/playwright/global-${routeName}-${viewport.name}-${viewport.width}x${viewport.height}.png`),
        })
      }

      console.log(`LAYOUT_AUDIT_${viewport.name.toUpperCase()}=${JSON.stringify(report)}`)
    }
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
