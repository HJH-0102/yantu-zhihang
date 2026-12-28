import { expect, test } from '@playwright/test'

const runs = Array.from({ length: 30 }, (_, index) => ({
  id: 30 - index,
  task_type: index % 2 ? 'document_chapter_summary' : 'document_ingestion',
  provider: 'local_agent_pipeline',
  model: 'local-tools',
  status: 'completed',
  input_summary: `数据结构资料处理任务 ${30 - index}`,
  output_summary: '处理完成',
  started_at: '2026-07-18T08:04:28Z',
  ended_at: '2026-07-18T08:05:28Z',
  error: null,
  token_usage: 0,
}))

test('trace list scrolls independently while detail stays fixed', async ({ page }) => {
  let visibleRuns = [...runs]
  await page.route(/\/api\/v1\/ai\/runs$/, async (route) => {
    if (route.request().method() === 'DELETE') {
      visibleRuns = []
      await route.fulfill({ json: { deleted: runs.length, retained_active: 0 } })
      return
    }
    await route.fulfill({ json: visibleRuns })
  })
  await page.route(/\/api\/v1\/ai\/runs\/\d+$/, async (route) => {
    const id = Number(route.request().url().split('/').at(-1))
    if (route.request().method() === 'DELETE') {
      visibleRuns = visibleRuns.filter((item) => item.id !== id)
      await route.fulfill({ json: { status: 'deleted', id } })
      return
    }
    const run = runs.find((item) => item.id === id) || runs[0]
    await route.fulfill({
      json: {
        run,
        privacy: '仅展示结构化摘要，不包含模型私密思维链',
        steps: Array.from({ length: 5 }, (_, index) => ({
          id: index + 1,
          agent_name: index === 4 ? 'VerificationAgent' : 'DocumentParseAgent',
          status: 'completed',
          output_summary: `执行步骤 ${index + 1} 已完成`,
          tool_calls: [],
          citations: [],
        })),
      },
    })
  })

  await page.goto('/#/agent-trace')
  const layout = page.locator('.trace-layout')
  const list = layout.locator('> aside')
  const detail = layout.locator('> main')
  await expect(list.locator('.trace-run-select')).toHaveCount(30)
  await expect(detail).toBeVisible()

  const initialDetailBox = await detail.boundingBox()
  const geometry = await list.evaluate((element) => ({
    clientHeight: element.clientHeight,
    scrollHeight: element.scrollHeight,
  }))
  expect(geometry.scrollHeight).toBeGreaterThan(geometry.clientHeight)

  await list.evaluate((element) => { element.scrollTop = element.scrollHeight })
  await expect.poll(() => list.evaluate((element) => element.scrollTop)).toBeGreaterThan(0)

  const finalDetailBox = await detail.boundingBox()
  expect(finalDetailBox?.y).toBe(initialDetailBox?.y)
  expect(await detail.evaluate((element) => element.scrollTop)).toBe(0)
  expect(await page.locator('.content-area').evaluate((element) => element.scrollTop)).toBe(0)

  await list.locator('.trace-run-delete').first().click()
  await page.getByRole('button', { name: '确认删除' }).click()
  await expect(list.locator('.trace-run-select')).toHaveCount(29)
  await expect(list.locator('.trace-run-item').first()).toHaveClass(/active/)
})
