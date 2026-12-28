import { expect, test } from '@playwright/test'

test('研途助手提供独立入口并与快捷抽屉共享当前会话', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })

  await page.goto('/#/dashboard')
  await page.waitForLoadState('networkidle')
  await page.getByRole('link', { name: /研途助手/ }).click()

  await expect(page).toHaveURL(/#\/assistant$/)
  await expect(page.locator('.assistant-page')).toBeVisible()
  await expect(page.locator('.conversation-item.active')).toBeVisible()
  await expect(page.locator('.assistant-session-label strong')).not.toBeEmpty()
  await expect(page.locator('.chat-message')).toHaveCount(5)
  await expect(page.locator('.chat-message.user')).toHaveCount(2)
  await expect(page.locator('.chat-message.assistant')).toHaveCount(3)
  await expect(page.locator('.chat-message.assistant .citations')).toHaveCount(2)

  await page.getByTitle('AI 助手').click()
  await expect(page.locator('.ai-panel')).toBeVisible()
  await expect(page.locator('.quick-message')).toHaveCount(5)
  await page.getByTitle('进入完整助手').click()
  await expect(page).toHaveURL(/#\/assistant$/)
  await expect(page.locator('.ai-panel')).toHaveCount(0)

  expect(consoleErrors.filter((message) => !message.includes('favicon'))).toEqual([])
  await page.screenshot({ path: '../../output/playwright/assistant-conversation-1440x900.png', fullPage: true })
})
