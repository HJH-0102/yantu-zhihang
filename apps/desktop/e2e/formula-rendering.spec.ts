import { expect, test } from '@playwright/test'

test('course workspace renders stored LaTeX as math', async ({ page }) => {
  const pageErrors: string[] = []
  page.on('pageerror', (error) => pageErrors.push(error.message))

  await page.goto('/#/courses/1/workspace')
  await expect(page.locator('.course-workspace')).toBeVisible()
  await page.locator('.editor-tabs button').nth(3).click()

  const formulas = page.locator('.formula-records .math-formula')
  await expect(formulas.first()).toBeVisible()
  await expect(page.locator('.formula-records .katex').first()).toBeVisible()
  await expect(page.locator('.formula-records .katex-html').first()).toContainText('∑')
  await expect(page.locator('.formula-records .math-formula__source')).toHaveCount(0)
  expect(pageErrors).toEqual([])
})
