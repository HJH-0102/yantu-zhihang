import { _electron as electron, expect, test } from '@playwright/test'
import { rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-secondary-navigation-e2e')

test('secondary pages provide an explicit return to their primary page', async () => {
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
    const cases = [
      ['/schools/1/programs/1', '/schools', '返回院校数据库'],
      ['/courses/1/workspace', '/courses', '返回课程中心'],
      ['/practice/1', '/questions', '返回智能题库'],
      ['/diagnostics', '/settings', '返回设置'],
    ] as const

    for (const [secondary, primary, label] of cases) {
      await main.evaluate((path) => { window.location.hash = path }, secondary)
      await expect(main.locator('.page-context-back')).toBeVisible()
      await expect(main.locator('.page-context-back')).toContainText(label)
      await main.locator('.page-context-back').click()
      await expect.poll(() => main.evaluate(() => window.location.hash)).toBe(`#${primary}`)
      await expect(main.locator('.page-context-back')).toHaveCount(0)
    }
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
