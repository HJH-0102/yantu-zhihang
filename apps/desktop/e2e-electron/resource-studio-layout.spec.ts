import { _electron as electron, expect, test } from '@playwright/test'
import { copyFileSync, mkdirSync, rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testDataRoot = resolve('D:/CodexWorkplace/artifacts/yantu-resource-layout-e2e-v2')
const seedData = resolve(desktopRoot, 'build/seed-data')

test('keeps the resource studio usable from a compact window through full screen', async () => {
  const testData = resolve(testDataRoot, `run-${process.pid}-${Date.now()}`)
  const runtimeData = resolve(testData, 'data')
  mkdirSync(runtimeData, { recursive: true })
  copyFileSync(resolve(seedData, 'yantu.db'), resolve(runtimeData, 'yantu.db'))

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
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.setSize(1174, 826))
    await main.evaluate(() => { window.location.hash = '/resource-studio' })
    await expect(main.locator('.studio-layout')).toBeVisible()
    await expect.poll(() => main.locator('.resource-tabs button').count()).toBe(6)
    await expect(main.locator('.resource-tabs')).toContainText('交互课件')
    await expect(main.locator('.resource-tabs')).toContainText('知识导图')
    await expect(main.locator('.resource-tabs')).toContainText('学习音频')
    await expect(main.locator('.resource-tabs')).toContainText('考点纠偏')
    await expect(main.locator('.resource-tabs')).toContainText('分层练习')
    await expect(main.locator('.resource-tabs')).toContainText('代码实操')
    await expect(main.locator('.resource-tabs')).not.toContainText('文本讲义')

    const tabMetrics = await main.locator('.resource-tabs').evaluate((element) => ({
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
      height: element.getBoundingClientRect().height,
    }))
    expect(tabMetrics.scrollWidth).toBeLessThanOrEqual(tabMetrics.clientWidth + 1)
    expect(tabMetrics.height).toBeLessThanOrEqual(46)

    await main.locator('.resource-tabs button').filter({ hasText: '\u5b66\u4e60\u97f3\u9891' }).click()
    await expect(main.locator('.audio-review-resource')).toBeVisible()
    await expect(main.locator('.audio-primary-control')).toBeEnabled()

    await main.locator('.resource-tabs button').filter({ hasText: '\u8003\u70b9\u7ea0\u504f' }).click()
    await expect(main.locator('.pitfall-resource')).toBeVisible()
    const pitfallCardCount = await main.locator('.pitfall-card').count()
    expect(pitfallCardCount).toBeGreaterThanOrEqual(3)
    expect(pitfallCardCount).toBeLessThanOrEqual(5)
    await expect(main.locator('.pitfall-transfer')).toBeVisible()

    await main.locator('.resource-tabs button').filter({ hasText: '\u4ea4\u4e92\u8bfe\u4ef6' }).click()
    const deck = main.locator('.review-deck-resource')
    await expect(deck).toBeVisible()
    await expect(main.locator('.deck-toolbar nav span')).toContainText('1 /')
    await deck.focus()
    await deck.press('ArrowRight')
    await expect(main.locator('.deck-toolbar nav span')).toContainText('2 /')
    await expect(deck.locator('.deck-objective-list')).toBeVisible()
    await expect(deck.locator('.deck-visual')).toBeVisible()

    await main.locator('.resource-tabs button').filter({ hasText: '\u77e5\u8bc6\u5bfc\u56fe' }).click()
    const map = main.locator('.map-resource')
    await expect(map).toBeVisible()
    await expect(main.locator('.map-markmap-panel')).toBeVisible()
    await expect(main.locator('.map-structured-panel')).toBeVisible()

    for (const viewport of [
      { width: 1174, height: 826, name: 'compact' },
      { width: 1440, height: 900, name: 'desktop' },
      { width: 1920, height: 1080, name: 'fullscreen' },
    ]) {
      await app.evaluate(({ BrowserWindow }, size) => BrowserWindow.getAllWindows()[0]?.setSize(size.width, size.height), viewport)
      await main.waitForTimeout(250)
      await map.scrollIntoViewIfNeeded()

      const layout = await map.evaluate((element) => {
        const mapPanel = element.querySelector('.map-markmap-panel')?.getBoundingClientRect()
        const detailPanel = element.querySelector('.map-structured-panel')?.getBoundingClientRect()
        const workbench = element.closest('.studio-workbench')?.getBoundingClientRect()
        return {
          documentOverflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          mapWidth: mapPanel?.width || 0,
          mapHeight: mapPanel?.height || 0,
          detailWidth: detailPanel?.width || 0,
          detailHeight: detailPanel?.height || 0,
          mapRight: mapPanel?.right || 0,
          detailRight: detailPanel?.right || 0,
          workbenchRight: workbench?.right || 0,
          viewportWidth: window.innerWidth,
        }
      })
      expect(layout.documentOverflow).toBeLessThanOrEqual(1)
      expect(layout.mapWidth).toBeGreaterThan(300)
      expect(layout.mapHeight).toBeGreaterThan(120)
      expect(layout.detailWidth).toBeGreaterThanOrEqual(240)
      expect(layout.detailHeight).toBeGreaterThan(120)
      expect(layout.mapRight).toBeLessThanOrEqual(layout.viewportWidth + 1)
      expect(layout.detailRight).toBeLessThanOrEqual(layout.viewportWidth + 1)
      expect(layout.workbenchRight).toBeLessThanOrEqual(layout.viewportWidth + 1)

      const evidence = main.locator('.resource-evidence')
      await evidence.scrollIntoViewIfNeeded()
      await expect(evidence).toBeInViewport()
      await main.screenshot({
        path: resolve(workspaceRoot, `output/playwright/resource-studio-layout-${viewport.name}-${viewport.width}x${viewport.height}.png`),
        fullPage: true,
      })
    }
  } finally {
    await app.close().catch(() => undefined)
    rmSync(testData, { recursive: true, force: true, maxRetries: 10, retryDelay: 200 })
  }
})
