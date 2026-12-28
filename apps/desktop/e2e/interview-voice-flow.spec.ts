import { expect, test } from '@playwright/test'

test('voice interview keeps a continuous transcript without an in-session composer', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('interview.voice.enabled', 'false')
    let recognitionCount = 0
    Object.defineProperty(window, 'yantu', {
      configurable: true,
      value: {
        getBackendInfo: async () => ({
          baseUrl: 'http://127.0.0.1:8000/api/v1',
          token: 'development-only-token',
          status: 'ready',
        }),
        restartBackend: async () => ({
          baseUrl: 'http://127.0.0.1:8000/api/v1',
          token: 'development-only-token',
          status: 'ready',
        }),
        getSecret: async () => '',
        getSpeechCapabilities: async () => ({
          available: true,
          recognizers: [{ culture: 'zh-CN', description: 'Windows 中文语音识别' }],
        }),
        recognizeSpeech: async () => {
          recognitionCount += 1
          if (recognitionCount === 1) {
            return { text: '慢启动阶段拥塞窗口指数增长。', confidence: 0.92, reason: 'recognized' }
          }
          return new Promise(() => undefined)
        },
        cancelSpeechRecognition: async () => undefined,
      },
    })
  })
  await page.route(/\/api\/v1\/interviews$/, async (route) => {
    await route.fulfill({ json: { id: 1, question: '请介绍 TCP 拥塞控制的基本原理。' } })
  })
  await page.route(/\/api\/v1\/interviews\/1\/answer$/, async (route) => {
    await route.fulfill({
      json: { follow_up: '发生丢包后拥塞窗口如何调整？', answered: 1, can_finish: false },
    })
  })

  await page.goto('/#/interview')
  await expect(page.getByText('麦克风已就绪，开始后将自动持续聆听')).toBeVisible()
  await page.getByRole('button', { name: '开始模拟' }).click()

  await expect(page.getByText('慢启动阶段拥塞窗口指数增长。')).toBeVisible()
  await expect(page.getByText('发生丢包后拥塞窗口如何调整？')).toBeVisible()
  await expect(page.locator('.interview-live-bar')).toBeVisible()
  await expect(page.locator('.interview-room textarea')).toHaveCount(0)
  await expect(page.locator('.interview-audio-panel')).toHaveCount(0)
  await expect(page.getByTitle('语音设置')).toHaveCount(0)

  // Match the smallest normal desktop workspace we accept in the Electron
  // client. Ultra-compact sizes below this are outside the app's min window.
  await page.setViewportSize({ width: 1174, height: 826 })
  const room = await page.locator('.interview-room').boundingBox()
  const viewport = await page.evaluate(() => ({ width: innerWidth, height: innerHeight, bodyWidth: document.body.scrollWidth }))
  expect(room).not.toBeNull()
  expect((room?.y || 0) + (room?.height || 0)).toBeLessThanOrEqual(viewport.height - 12)
  expect(viewport.bodyWidth).toBeLessThanOrEqual(viewport.width)
})

test('English interview shows translated questions and can end before two answers', async ({ page }) => {
  await page.addInitScript(() => {
    localStorage.setItem('interview.voice.enabled', 'false')
    Object.defineProperty(window, 'yantu', {
      configurable: true,
      value: {
        getBackendInfo: async () => ({
          baseUrl: 'http://127.0.0.1:8000/api/v1',
          token: 'development-only-token',
          status: 'ready',
        }),
        restartBackend: async () => ({
          baseUrl: 'http://127.0.0.1:8000/api/v1',
          token: 'development-only-token',
          status: 'ready',
        }),
        getSecret: async () => '',
        getSpeechCapabilities: async () => ({
          available: true,
          recognizers: [
            { culture: 'zh-CN', description: 'Windows 中文语音识别' },
            { culture: 'en-US', description: 'Windows English speech recognition' },
          ],
        }),
        recognizeSpeech: async () => new Promise(() => undefined),
        cancelSpeechRecognition: async () => undefined,
      },
    })
  })

  await page.route(/\/api\/v1\/interviews$/, async (route) => {
    expect(route.request().postDataJSON().mode).toBe('英语口语')
    await route.fulfill({
      json: {
        id: 2,
        question: 'Please describe a technical challenge you solved.',
        question_en: 'Please describe a technical challenge you solved.',
        question_zh: '请介绍一个你解决过的技术难题。',
      },
    })
  })
  await page.route(/\/api\/v1\/interviews\/2\/cancel$/, async (route) => {
    await route.fulfill({ json: { id: 2, status: 'cancelled', answered: 0 } })
  })

  await page.goto('/#/interview')
  await page.getByText('英语口语', { exact: true }).click()
  await expect(page.getByText('问题展示')).toBeVisible()
  await page.getByText('中英双语', { exact: true }).click()
  await expect(page.getByText('麦克风已就绪，开始后将自动持续聆听')).toBeVisible()
  await page.getByRole('button', { name: '开始模拟' }).click()

  await expect(page.getByText('Please describe a technical challenge you solved.')).toBeVisible()
  await expect(page.getByText('请介绍一个你解决过的技术难题。')).toBeVisible()
  const endButton = page.getByRole('button', { name: '结束面试' })
  await expect(endButton).toBeEnabled()
  await endButton.click()
  await page.getByRole('button', { name: '确认结束' }).click()
  await expect(page.getByRole('button', { name: '开始模拟' })).toBeVisible()
})
