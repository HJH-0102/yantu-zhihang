import { _electron as electron, expect, test } from '@playwright/test'
import { rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-exam-fullscreen-e2e')

test('exam session occupies the full application viewport', async () => {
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

    for (const size of [{ width: 1280, height: 820 }, { width: 1920, height: 1080 }]) {
      await app.evaluate(({ BrowserWindow }, viewport) => BrowserWindow.getAllWindows()[0]?.setSize(viewport.width, viewport.height), size)
      await main.evaluate(() => { window.location.hash = '/exams' })
      await expect(main.getByRole('button', { name: '开始考试' }).first()).toBeVisible()
      await main.getByRole('button', { name: '开始考试' }).first().click()

      const workspace = main.locator('.exam-fullscreen')
      await expect(workspace).toBeVisible()
      await expect(main.locator('.ant-drawer')).toHaveCount(0)
      const bounds = await workspace.boundingBox()
      const viewport = await main.evaluate(() => ({ width: window.innerWidth, height: window.innerHeight }))
      expect(bounds?.x).toBe(0)
      expect(bounds?.y).toBe(0)
      expect(Math.abs((bounds?.width || 0) - viewport.width)).toBeLessThanOrEqual(1)
      expect(Math.abs((bounds?.height || 0) - viewport.height)).toBeLessThanOrEqual(1)
      await expect(main.locator('.exam-question').first()).toBeVisible()

      await main.getByRole('button', { name: '退出考试' }).click()
      await expect(workspace).toHaveCount(0)
      await expect(main.locator('.exam-workspace')).toBeVisible()
    }
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
