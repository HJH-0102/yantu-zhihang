import { _electron as electron, expect, test, type ElectronApplication, type Page } from '@playwright/test'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-screenshot-e2e')

async function findWindow(app: ElectronApplication, mode: string): Promise<Page> {
  const windowMode = (page: Page): string => {
    try { return new URL(page.url()).searchParams.get('window') || '' }
    catch { return '' }
  }
  await expect.poll(() => app.windows().map((page) => windowMode(page))).toContain(mode)
  const page = app.windows().find((candidate) => windowMode(candidate) === mode)
  if (!page) throw new Error(`Electron window ${mode} was not created`)
  return page
}

async function takeRegionScreenshot(app: ElectronApplication, assistant: Page): Promise<void> {
  await assistant.getByRole('button', { name: '截图' }).click()
  const selection = await findWindow(app, 'selection')
  await expect(selection.locator('.selection-layer')).toHaveCSS('background-image', /data:image\/jpeg;base64/)

  const layer = selection.locator('.selection-layer')
  const bounds = await layer.boundingBox()
  if (!bounds) throw new Error('Selection layer has no bounds')
  await selection.mouse.move(bounds.x + 120, bounds.y + 120)
  await selection.mouse.down()
  await selection.mouse.move(bounds.x + 440, bounds.y + 340)
  await selection.mouse.up()
  await expect(selection.locator('.selection-toolbar')).toBeVisible()
  await selection.locator('.selection-toolbar .confirm').click()
  await expect(assistant.locator('.screen-context')).toBeVisible()
  await expect(assistant.locator('.screen-context img')).toHaveAttribute('src', /^data:image\/jpeg;base64,/)
}

test('captures and returns two independent regions through the floating assistant', async () => {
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
  app.process().stderr?.on('data', (chunk) => console.error(String(chunk)))
  try {
    const main = await app.firstWindow()
    await main.waitForLoadState('domcontentloaded')
    await expect.poll(() => main.evaluate(() => Boolean(window.yantu?.openFloatingAssistant))).toBe(true)
    await main.evaluate(() => window.yantu!.openFloatingAssistant())
    const assistant = await findWindow(app, 'assistant')
    await assistant.waitForLoadState('domcontentloaded')
    await expect.poll(() => app.evaluate(({ BrowserWindow }) => Object.fromEntries(
      BrowserWindow.getAllWindows().map((item) => {
        const url = new URL(item.webContents.getURL())
        return [url.searchParams.get('window') || 'main', item.isVisible()]
      }),
    ))).toMatchObject({ main: false, floating: false, assistant: true })
    await assistant.screenshot({ path: resolve(workspaceRoot, 'output/playwright/floating-assistant-430x620.png') })

    await takeRegionScreenshot(app, assistant)
    await assistant.getByRole('button', { name: '删除截图' }).click()
    await expect(assistant.locator('.screen-context')).toHaveCount(0)
    await takeRegionScreenshot(app, assistant)
    await assistant.getByRole('button', { name: '收起助手' }).click()
    await expect.poll(() => app.evaluate(({ BrowserWindow }) => Object.fromEntries(
      BrowserWindow.getAllWindows().map((item) => {
        const url = new URL(item.webContents.getURL())
        return [url.searchParams.get('window') || 'main', item.isVisible()]
      }),
    ))).toMatchObject({ main: false, floating: true, assistant: false })
    const floating = await findWindow(app, 'floating')
    await floating.screenshot({ path: resolve(workspaceRoot, 'output/playwright/floating-orb-76x76.png') })
    await main.evaluate(() => window.yantu!.showMainWindow())
    await expect.poll(() => app.evaluate(({ BrowserWindow }) => Object.fromEntries(
      BrowserWindow.getAllWindows().map((item) => {
        const url = new URL(item.webContents.getURL())
        return [url.searchParams.get('window') || 'main', item.isVisible()]
      }),
    ))).toMatchObject({ main: true, floating: false, assistant: false })
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})

test('adds a selected screen region to the full assistant composer', async () => {
  const app = await electron.launch({
    args: ['.', '--no-sandbox'],
    cwd: desktopRoot,
    env: {
      ...process.env,
      VITE_DEV_SERVER_URL: 'http://127.0.0.1:5173',
      YANTU_PYTHON: python,
      YANTU_USER_DATA_DIR: resolve('D:/CodexWorkplace/artifacts/yantu-full-assistant-screenshot-e2e'),
    },
  })
  try {
    const main = await app.firstWindow()
    await main.waitForLoadState('domcontentloaded')
    await expect(main.locator('.app-shell')).toBeVisible()
    await main.evaluate(() => { window.location.hash = '/assistant' })
    await expect(main.locator('.assistant-composer')).toBeVisible()
    await main.getByRole('button', { name: '截图' }).click()
    const selection = await findWindow(app, 'selection')
    const layer = selection.locator('.selection-layer')
    const bounds = await layer.boundingBox()
    if (!bounds) throw new Error('Selection layer has no bounds')
    await selection.mouse.move(bounds.x + 140, bounds.y + 140)
    await selection.mouse.down()
    await selection.mouse.move(bounds.x + 480, bounds.y + 360)
    await selection.mouse.up()
    await selection.locator('.selection-toolbar .confirm').click()
    await expect(main.locator('.assistant-screen-context')).toBeVisible()
    await expect(main.locator('.assistant-screen-context img')).toHaveAttribute('src', /^data:image\/jpeg;base64,/)
    await main.getByRole('button', { name: '删除截图' }).click()
    await expect(main.locator('.assistant-screen-context')).toHaveCount(0)
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
