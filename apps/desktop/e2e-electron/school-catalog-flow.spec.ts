import { _electron as electron, expect, test } from '@playwright/test'
import { rmSync } from 'node:fs'
import { resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-school-catalog-e2e')

test('filters directory and recommendation by an audited 0854 offering', async () => {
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
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.setSize(2560, 1400))

    await main.evaluate(() => { window.location.hash = '/schools' })
    await expect(main.locator('.schools-directory-page')).toBeVisible()
    const directoryResponse = main.waitForResponse((response) => response.url().includes('/schools') && response.url().includes('major_code=085412'))
    await main.getByRole('button', { name: /085412.*网络与信息安全/ }).click()
    await directoryResponse
    await expect(main.locator('.directory-summary strong')).toHaveText('41')
    await expect(main.locator('.school-directory-card')).toHaveCount(18)
    await expect(main.locator('.school-directory-card .school-mark img')).toHaveCount(18)
    await expect(main.locator('.school-program-focus')).toHaveCount(18)
    expect(await main.locator('.school-program-focus').allTextContents()).toEqual(
      expect.arrayContaining([expect.stringContaining('085412')]),
    )
    expect((await main.locator('.school-program-focus').allTextContents()).every((text) => text.includes('085412'))).toBe(true)
    await main.screenshot({ path: resolve(workspaceRoot, 'output/playwright/school-directory-085412-2560x1400.png') })

    const allSchoolsResponse = main.waitForResponse((response) => response.url().includes('/schools?') && !response.url().includes('major_code='))
    await main.getByRole('button', { name: '全部院校', exact: true }).click()
    await allSchoolsResponse
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.setSize(1440, 900))
    await expect.poll(() => main.locator('.school-directory-grid').evaluate((element) => getComputedStyle(element).gridTemplateColumns.split(' ').length)).toBe(2)
    await main.screenshot({ path: resolve(workspaceRoot, 'output/playwright/school-directory-all-1440x900.png') })
    const emptySchoolResponse = main.waitForResponse((response) => response.url().includes('/schools?') && decodeURIComponent(response.url()).includes('search=上海中医药大学'))
    await main.locator('.directory-search input').fill('上海中医药大学')
    await emptySchoolResponse
    await expect(main.locator('.school-directory-card.no-offering')).toHaveCount(1)
    await expect(main.locator('.school-program-empty')).toContainText('当前目录未检索到 0854 项目')
    await expect(main.locator('.school-program-empty')).toContainText('目录年度2026')
    await app.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.setSize(1174, 826))
    await main.screenshot({ path: resolve(workspaceRoot, 'output/playwright/school-directory-empty-1174x826.png') })

    await main.evaluate(() => {
      localStorage.removeItem('yantu.schoolRecommendation.filters')
      window.location.hash = '/school-recommendation'
    })
    await expect(main.locator('.recommend-layout')).toBeVisible()
    await expect(main.locator('.major-filter-list')).toHaveCount(0)
    await expect(main.locator('.major-field-select')).toContainText('085404  计算机技术')
    const majorSelect = main.locator('.major-field-select')
    await majorSelect.click()
    const majorDropdown = main.locator('.major-field-dropdown')
    await expect(majorDropdown).toBeVisible()
    const dropdownStyle = await majorDropdown.evaluate((element) => {
      const style = getComputedStyle(element)
      const holder = element.querySelector('.rc-virtual-list-holder') as HTMLElement | null
      return { background: style.backgroundColor, border: style.borderTopWidth, holderHeight: holder ? Math.round(holder.getBoundingClientRect().height) : 0 }
    })
    expect(dropdownStyle.background).toMatch(/rgb\(255, 255, 255\)|rgba\(255, 255, 255, 1\)/)
    expect(dropdownStyle.border).toBe('1px')
    expect(dropdownStyle.holderHeight).toBeLessThanOrEqual(300)
    await main.keyboard.press('Escape')
    await majorSelect.locator('[role="combobox"]').focus()
    for (let step = 0; step < 8; step += 1) await main.keyboard.press('ArrowDown')
    await main.keyboard.press('Enter')
    await expect(majorSelect).toContainText('085412  网络与信息安全')
    const recommendationResponse = main.waitForResponse((response) => response.url().includes('/school-recommendation') && response.request().method() === 'POST')
    await main.getByRole('button', { name: /重新生成/ }).click()
    await recommendationResponse
    const resultCards = main.locator('.school-results article')
    await expect(resultCards).toHaveCount(41)
    expect((await resultCards.allTextContents()).every((text) => text.includes('网络与信息安全 085412'))).toBe(true)

    await main.locator('.filter-panel .ant-input-number-input').nth(0).fill('250')
    const lowScoreResponse = main.waitForResponse((response) => response.url().includes('/school-recommendation') && response.request().method() === 'POST')
    await main.getByRole('button', { name: /重新生成/ }).click()
    const lowScoreRequest = (await lowScoreResponse).request().postDataJSON()
    expect(lowScoreRequest).toMatchObject({ major_code: '085412', expected_score: 250 })
    await expect(resultCards).toHaveCount(41)
    expect((await resultCards.allTextContents()).every((text) => text.includes('网络与信息安全 085412'))).toBe(true)
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }
})
