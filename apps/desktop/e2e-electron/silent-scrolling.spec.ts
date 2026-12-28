import { _electron as electron, expect, test } from '@playwright/test'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')

test('keeps profile content scrollable without a visible scrollbar track', async () => {
  const app = await electron.launch({
    args: ['.', '--no-sandbox'],
    cwd: desktopRoot,
    env: {
      ...process.env,
      VITE_DEV_SERVER_URL: 'http://127.0.0.1:5173',
      YANTU_PYTHON: python,
      YANTU_USER_DATA_DIR: resolve('D:/CodexWorkplace/artifacts/yantu-silent-scroll-e2e'),
    },
  })

  try {
    const main = await app.firstWindow()
    await main.waitForLoadState('domcontentloaded')
    await expect(main.locator('.app-shell')).toBeVisible()
    await main.evaluate(() => { window.location.hash = '/profile' })
    const grid = main.locator('.profile-dimensions-panel .dimension-grid')
    await expect(grid).toBeVisible()

    const behavior = await grid.evaluate((element) => {
      const html = element as HTMLElement
      const before = html.scrollTop
      html.scrollTop = 100
      const style = getComputedStyle(html)
      return {
        scrollHeight: html.scrollHeight,
        clientHeight: html.clientHeight,
        before,
        after: html.scrollTop,
        scrollbarWidth: style.scrollbarWidth,
      }
    })
    expect(behavior.scrollHeight).toBeGreaterThan(behavior.clientHeight)
    expect(behavior.after).toBeGreaterThan(behavior.before)
    expect(behavior.scrollbarWidth).toBe('none')
    await main.screenshot({ path: resolve(workspaceRoot, 'output/playwright/profile-silent-scroll.png') })
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
