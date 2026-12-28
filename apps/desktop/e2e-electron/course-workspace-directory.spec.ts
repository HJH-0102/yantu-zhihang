import { _electron as electron, expect, test } from '@playwright/test'
import { rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-course-directory-e2e')

test('course directory avoids duplicate labels and preserves its scroll position', async () => {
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
    await main.locator('a[href="#/courses"]').click()
    await expect(main.locator('.course-grid')).toBeVisible()
    await main.locator('.course-grid').getByRole('button', { name: /进入学习/ }).first().click()
    const directory = main.locator('.workspace-tree')
    await expect(directory).toBeVisible()
    await expect(directory.locator('button')).not.toHaveCount(0)

    const duplicateTitles = await directory.evaluate((tree) => [...tree.querySelectorAll('section')]
      .filter((section) => {
        const title = section.querySelector('p')?.textContent?.trim()
        const entries = [...section.querySelectorAll('button span')].map((item) => item.textContent?.trim())
        return entries.length === 1 && entries[0] === title
      }).length)
    expect(duplicateTitles).toBe(0)

    const before = await directory.evaluate((tree) => {
      const element = tree as HTMLElement
      element.scrollTop = element.scrollHeight
      return element.scrollTop
    })
    const nextPoint = directory.locator('button:not(.active)').last()
    await nextPoint.click()
    await expect.poll(() => directory.evaluate((tree) => (tree as HTMLElement).scrollTop)).toBeGreaterThanOrEqual(before)
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
