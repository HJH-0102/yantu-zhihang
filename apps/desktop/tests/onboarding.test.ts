import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/vue'

const { api } = vi.hoisted(() => ({ api: {
  get: vi.fn(),
  put: vi.fn().mockResolvedValue({ data: {} }),
} }))
vi.mock('@/services/api', () => ({ api }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('ant-design-vue', () => ({ message: { warning: vi.fn() } }))

import OnboardingPage from '@/pages/OnboardingPage.vue'

const stubs = {
  'a-steps': { template: '<div aria-label="配置步骤"><slot /></div>' },
  'a-button': { props: ['disabled'], emits: ['click'], template: '<button :disabled="disabled" @click="$emit(\'click\')"><slot /></button>' },
  'a-form': { template: '<form><slot /></form>' },
  'a-form-item': { template: '<label><slot /></label>' },
  'a-input': { template: '<input />' },
  'a-input-number': { template: '<input type="number" />' },
  'a-select': { template: '<select><slot /></select>' },
  'a-checkbox-group': { template: '<div><slot /></div>' },
  'a-slider': { template: '<input type="range" />' },
  'a-progress': { template: '<div role="progressbar" />' },
  'a-alert': { props: ['message'], template: '<div>{{ message }}</div>' },
  'a-radio-group': { template: '<div><slot /></div>' },
  'a-radio-button': { template: '<button type="button"><slot /></button>' },
  'a-result': { props: ['title'], template: '<div>{{ title }}</div>' },
}

describe('onboarding wizard', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    api.get.mockResolvedValue({ data: {} })
  })
  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('advances through the wizard and autosaves its draft', async () => {
    render(OnboardingPage, { global: { stubs } })
    await screen.findByTestId('onboarding-wizard')
    await fireEvent.click(screen.getByRole('button', { name: '下一步' }))
    expect(screen.getByText('基本情况')).toBeTruthy()
    await vi.advanceTimersByTimeAsync(400)
    await waitFor(() => expect(api.put).toHaveBeenCalledWith('/settings', expect.objectContaining({ values: expect.objectContaining({ 'onboarding.draft': expect.objectContaining({ step: 1 }) }) })))
  })

  it('restores the saved AI service step after remount', async () => {
    api.get.mockResolvedValue({ data: { 'onboarding.draft': { step: 4, profile: {} } } })
    render(OnboardingPage, { global: { stubs } })
    expect(await screen.findByText('AI 服务')).toBeTruthy()
    expect(screen.getByText('Agent 服务已连接')).toBeTruthy()
  })
})
