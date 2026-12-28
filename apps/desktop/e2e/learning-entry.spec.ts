import { expect, test } from '@playwright/test'

test('learning entries open the lecture and graph action uses white text', async ({ page }) => {
  await page.goto('/#/courses/1/workspace')
  const tabs = page.locator('.editor-tabs button')
  await expect(tabs.nth(1)).toHaveClass(/active/)
  await expect(page.locator('.workspace-content-view').first()).toBeVisible()
  await expect(page.locator('.note-split')).toHaveCount(0)

  await page.goto('/#/courses/1/knowledge-graph?q=线性表')
  const enter = page.locator('.graph-enter-button')
  await expect(enter).toBeVisible()
  await expect(enter).toHaveCSS('color', 'rgb(255, 255, 255)')
  await expect(enter).toHaveAttribute('href', /point=\d+&tab=lecture/)
  await enter.click()
  await expect(tabs.nth(1)).toHaveClass(/active/)
})
