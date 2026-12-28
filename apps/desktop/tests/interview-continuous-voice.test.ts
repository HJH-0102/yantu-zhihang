import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/vue'
import { createMemoryHistory, createRouter } from 'vue-router'

const { api, recognizeSpeech, cancelSpeechRecognition, getSpeechCapabilities } = vi.hoisted(() => ({
  api: { post: vi.fn() },
  recognizeSpeech: vi.fn(),
  cancelSpeechRecognition: vi.fn().mockResolvedValue(undefined),
  getSpeechCapabilities: vi.fn().mockResolvedValue({
    available: true,
    recognizers: [{ culture: 'zh-CN', description: 'Windows 中文语音识别' }],
  }),
}))

vi.mock('@/services/api', () => ({ api }))

import InterviewPage from '@/pages/InterviewPage.vue'

const stubs = {
  'a-alert': { props: ['message'], template: '<div>{{ message }}</div>' },
  'a-popconfirm': { template: '<div><slot /></div>' },
  'a-button': {
    props: ['disabled', 'loading'],
    emits: ['click'],
    template: '<button type="button" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  'a-form': { template: '<div><slot /></div>' },
  'a-form-item': { template: '<label><slot /></label>' },
  'a-segmented': { template: '<div />' },
  'a-slider': { template: '<input type="range" />' },
  'a-switch': { template: '<input type="checkbox" />' },
  'a-select': { template: '<select />' },
  'a-result': { template: '<div />' },
  'a-progress': { template: '<div />' },
  'a-modal': { props: ['open'], template: '<div v-if="open"><slot /></div>' },
  'a-textarea': { template: '<textarea />' },
}

describe('continuous voice interview', () => {
  beforeEach(() => {
    localStorage.setItem('interview.voice.enabled', 'false')
    Object.defineProperty(window, 'yantu', {
      configurable: true,
      value: { getSpeechCapabilities, recognizeSpeech, cancelSpeechRecognition },
    })
    api.post.mockImplementation((url: string) => {
      if (url === '/interviews') {
        return Promise.resolve({ data: { id: 1, question: '请介绍 TCP 拥塞控制。' } })
      }
      if (url === '/interviews/1/answer') {
        return Promise.resolve({ data: { follow_up: '拥塞窗口在丢包后如何变化？', answered: 1, can_finish: false } })
      }
      return Promise.reject(new Error(`Unexpected request: ${url}`))
    })
    recognizeSpeech
      .mockResolvedValueOnce({ text: '慢启动阶段拥塞窗口指数增长。', confidence: 0.91, reason: 'recognized' })
      .mockImplementationOnce(() => new Promise(() => undefined))
  })

  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
    localStorage.clear()
    Reflect.deleteProperty(window, 'yantu')
  })

  it('automatically submits speech and resumes listening without an in-session text box', async () => {
    const router = createRouter({
      history: createMemoryHistory(),
      routes: [{ path: '/interview', component: InterviewPage }],
    })
    await router.push('/interview')
    await router.isReady()
    const view = render(InterviewPage, { global: { plugins: [router], stubs } })
    expect(await screen.findByText('麦克风已就绪，开始后将自动持续聆听')).toBeTruthy()

    await fireEvent.click(screen.getByRole('button', { name: '开始模拟' }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      '/interviews/1/answer',
      { answer: '慢启动阶段拥塞窗口指数增长。' },
      { timeout: 45_000 },
    ))
    expect(await screen.findByText('拥塞窗口在丢包后如何变化？')).toBeTruthy()
    await waitFor(() => expect(recognizeSpeech).toHaveBeenCalledTimes(2))
    expect(view.container.querySelector('textarea')).toBeNull()
    expect(screen.queryByTitle('语音设置')).toBeNull()
    expect(screen.getByText('已回答 1 轮')).toBeTruthy()
    expect((screen.getByRole('button', { name: '结束面试' }) as HTMLButtonElement).disabled).toBe(false)
  })
})
