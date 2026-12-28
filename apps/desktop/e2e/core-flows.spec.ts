import { expect, test } from '@playwright/test'

test('18-step offline demonstration workflow', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (message) => { if (message.type() === 'error') consoleErrors.push(message.text()) })

  await test.step('1. 载入内置演示数据并进入工作台', async () => {
    await page.goto('/#/dashboard')
    await expect(page.getByTestId('page-dashboard')).toBeVisible()
    await expect(page.locator('.product-lockup strong')).toHaveText('研途智航')
    await expect(page.locator('.topbar')).toBeVisible()
    await expect(page.locator('.statusbar')).toHaveCount(0)
    await expect(page).not.toHaveURL(/onboarding/)
  })

  await test.step('2. 查看总览', async () => {
    await page.goto('/#/dashboard')
    await expect(page.getByTestId('page-dashboard')).toBeVisible()
    await expect(page.getByText('今日任务').first()).toBeVisible()
  })

  await test.step('3. 生成择校推荐', async () => {
    await page.goto('/#/school-recommendation')
    await expect(page.getByTestId('page-school-recommendation')).toBeVisible()
    await page.getByRole('button', { name: /重新生成/ }).click()
    await expect(page.locator('.school-results article').first()).toBeVisible()
  })

  await test.step('4. 对比院校', async () => {
    const add = page.getByRole('button', { name: /加入对比/ })
    await add.nth(0).click()
    await add.nth(1).click()
    await page.getByRole('button', { name: /对比 2 个项目/ }).click()
    await expect(page.getByRole('heading', { name: '院校专业对比' })).toBeVisible()
  })

  await test.step('5. 设置目标院校', async () => {
    await page.goto('/#/school-recommendation')
    await page.getByRole('button', { name: /设置目标/ }).first().click()
    await expect(page.getByText('目标院校已更新')).toBeVisible()
  })

  await test.step('6. 生成计划', async () => {
    await page.goto('/#/plan')
    await page.getByRole('button', { name: /AI 生成计划/ }).click()
    await expect(page.getByText('计划生成差异预览')).toBeVisible()
    await page.getByRole('button', { name: '应用所选任务' }).click()
    await expect(page.getByText('周看板')).toBeVisible()
  })

  await test.step('7. 导入示例资料', async () => {
    await page.goto('/#/data-center')
    await expect(page.locator('.import-drop')).toBeVisible()
    await page.getByRole('button', { name: /导入示例讲义/ }).click()
    await expect(page.getByText('数据结构讲义.md').first()).toBeVisible()
  })

  await test.step('8. 查看解析结果', async () => {
    await expect(page.locator('.import-status.completed').first()).toBeVisible({ timeout: 20_000 })
    await expect(page.locator('.document-list article').filter({ hasText: '数据结构讲义' }).first()).toBeVisible()
  })

  await test.step('9. 打开课程', async () => {
    await page.goto('/#/courses')
    await page.getByRole('button', { name: /进入学习/ }).first().click()
    await expect(page.locator('.course-workspace')).toBeVisible()
  })

  await test.step('10. 查看知识图谱', async () => {
    await page.goto('/#/courses/1/knowledge-graph')
    await expect(page.getByRole('heading', { name: '知识图谱' })).toBeVisible()
    await expect(page.locator('.cy-container')).toBeVisible()
  })

  await test.step('11. 完成一道练习', async () => {
    await page.goto('/#/questions')
    await expect(page.getByTestId('page-questions')).toBeVisible()
    const secondPage = page.waitForResponse((response) =>
      response.url().includes('/questions?') && response.url().includes('page=2'),
    )
    await page.locator('.ant-pagination-item-2').click()
    await secondPage
    const firstPage = page.waitForResponse((response) =>
      response.url().includes('/questions?') && response.url().includes('page=1'),
    )
    await page.locator('.ant-pagination-item-1').click()
    await firstPage
    await page.getByRole('button', { name: /开始练习/ }).first().click()
    await page.locator('.practice-options button').last().click()
    await page.getByRole('button', { name: '提交答案' }).click()
    await expect(page.locator('.answer-result')).toBeVisible()
  })

  await test.step('12. 查看错题', async () => {
    await page.goto('/#/wrong-book')
    await expect(page.getByRole('heading', { name: '错题医生' })).toBeVisible()
    await expect(page.locator('.wrong-list article').first()).toBeVisible()
  })

  await test.step('13. 运行代码实验', async () => {
    await page.goto('/#/code-lab')
    await expect(page.locator('.monaco-host')).toBeVisible({ timeout: 20_000 })
    await page.getByRole('button', { name: /^运行测试$/ }).click()
    await expect(page.locator('.terminal-host')).toContainText(/tests:\s*\d+\/\d+|测试|通过|失败|退出码/, { timeout: 20_000 })
  })

  await test.step('14. 查看掌握度变化', async () => {
    await page.goto('/#/profile')
    await expect(page.getByTestId('page-profile')).toBeVisible()
    await expect(page.locator('.dimension-grid article').first()).toBeVisible()
  })

  await test.step('15. 查看 Agent 轨迹', async () => {
    await page.goto('/#/agent-trace')
    await expect(page.locator('.trace-flow article').first()).toBeVisible()
  })

  await test.step('16. 验证统一浅色主题', async () => {
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  })

  await test.step('17. 备份数据', async () => {
    await page.goto('/#/diagnostics')
    await expect(page.getByTestId('page-diagnostics')).toBeVisible()
    await page.getByRole('button', { name: '立即备份' }).click()
    await expect(page.getByText(/备份完成|备份操作完成/)).toBeVisible()
  })

  await test.step('18. 重启应用并恢复状态', async () => {
    await page.reload()
    await expect(page.getByRole('heading', { name: '系统诊断' })).toBeVisible()
    await expect(page.locator('html')).toHaveAttribute('data-theme', 'light')
  })

  expect(consoleErrors.filter((message) => !message.includes('favicon'))).toEqual([])
  await page.screenshot({ path: '../../output/playwright/yantu-1440x900.png', fullPage: true })
  await page.setViewportSize({ width: 1280, height: 720 })
  await page.goto('/#/dashboard')
  await expect(page.locator('.app-shell')).toBeVisible()
  await expect(page.locator('body')).toHaveJSProperty('scrollWidth', 1280)
  await page.screenshot({ path: '../../output/playwright/yantu-1280x720.png', fullPage: true })
})
