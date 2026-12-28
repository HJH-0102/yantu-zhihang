import { _electron as electron, expect, test } from '@playwright/test'
import { rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-code-lab-action-e2e')

test('code lab primary agent action keeps white text on the blue surface', async () => {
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
    await main.getByRole('link', { name: '代码实验室' }).click()
    await main.waitForURL(/#\/code-lab(?:\?|$)/)
    await expect(main.locator('.code-lab-page')).toBeVisible({ timeout: 60_000 })
    const freeCode = main.getByRole('button', { name: '自由代码' })
    await expect(freeCode).toBeVisible()
    await freeCode.click()
    const button = main.getByRole('button', { name: 'Agent 评审' })
    await expect(button).toBeVisible()
    await expect(button).toHaveCSS('color', 'rgb(255, 255, 255)')
    await expect(button.locator('svg')).toHaveCSS('color', 'rgb(255, 255, 255)')
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
