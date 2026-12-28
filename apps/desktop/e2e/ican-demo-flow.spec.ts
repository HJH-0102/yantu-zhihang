import { expect, test } from '@playwright/test'

const headers = { 'x-session-token': 'development-only-token' }

test.beforeEach(async ({ request }) => {
  const response = await request.post('http://127.0.0.1:8000/api/v1/system/reset-demo', { headers })
  expect(response.ok(), `reset failed: ${response.status()} ${await response.text()}`).toBeTruthy()
})

test('iCAN核心展示链路保持完整且可重复', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })

  await test.step('目标与今日任务可见', async () => {
    await page.goto('/#/dashboard')
    await expect(page.getByTestId('page-dashboard')).toBeVisible()
    await expect(page.locator('.dashboard-lead')).toBeVisible()
    await expect(page.locator('.task-list')).toBeVisible()
  })

  await test.step('个人资料库具备可用内容', async () => {
    await page.goto('/#/data-center')
    await expect(page.getByTestId('page-data-center')).toBeVisible()
    await expect(page.locator('.document-list article').first()).toBeVisible()
  })

  await test.step('课程内容能够进入学习工作台', async () => {
    await page.goto('/#/courses')
    await expect(page.getByTestId('page-courses')).toBeVisible()
    await page.getByRole('button', { name: /进入学习/ }).first().click()
    await expect(page.locator('.course-workspace')).toBeVisible()
  })

  await test.step('助手展示连续会话与本地证据', async () => {
    await page.goto('/#/assistant')
    await expect(page.locator('.assistant-page')).toBeVisible()
    await expect(page.locator('.chat-message.user')).toHaveCount(2)
    await expect(page.locator('.chat-message.assistant .citations')).toHaveCount(2)
    await expect(page.locator('.assistant-composer textarea')).toBeEditable()
  })

  await test.step('学习画像能够显示反馈状态', async () => {
    await page.goto('/#/profile')
    await expect(page.getByTestId('page-profile')).toBeVisible()
    await expect(page.locator('.dimension-grid article').first()).toBeVisible()
  })

  await test.step('择校条件能够产生结构化结果', async () => {
    await page.goto('/#/school-recommendation')
    await expect(page.getByTestId('page-school-recommendation')).toBeVisible()
    await expect(page.locator('.school-results article').first()).toBeVisible()
  })

  await test.step('复试训练入口完整可用', async () => {
    await page.goto('/#/interview')
    await expect(page.getByTestId('page-interview')).toBeVisible()
    await expect(page.locator('.interview-setup')).toBeVisible()
    await expect(page.getByRole('button', { name: /开始模拟/ })).toBeVisible()
  })

  expect(consoleErrors.filter((message) => !message.includes('favicon'))).toEqual([])
})
