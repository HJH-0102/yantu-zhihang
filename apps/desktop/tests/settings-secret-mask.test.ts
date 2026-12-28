import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/vue'

const { api, setBackendConnection, message } = vi.hoisted(() => ({
  api: { get: vi.fn(), put: vi.fn(), post: vi.fn() },
  setBackendConnection: vi.fn(),
  message: { success: vi.fn(), error: vi.fn(), loading: vi.fn() },
}))

vi.mock('@/services/api', () => ({ api, setBackendConnection }))
vi.mock('@/stores/appearance', () => ({ useAppearanceStore: () => ({ fontScale: 1, applyFontScale: vi.fn() }) }))
vi.mock('ant-design-vue', () => ({ message, Modal: { confirm: vi.fn() } }))

import SettingsPage from '@/pages/SettingsPage.vue'

const stubs = {
  'a-alert': { props: ['message'], template: '<div>{{ message }}</div>' },
  'a-form': { template: '<div><slot /></div>' },
  'a-form-item': { props: ['label'], template: '<label>{{ label }}<slot /></label>' },
  'a-input': { props: ['value', 'readonly'], template: '<input :value="value" :readonly="readonly" />' },
  'a-input-password': {
    props: ['value'],
    emits: ['update:value'],
    template: '<input :value="value" @input="$emit(\'update:value\', $event.target.value)" />',
  },
  'a-button': { props: ['loading', 'disabled'], emits: ['click'], template: '<button type="button" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>' },
  'a-space': { template: '<div><slot /></div>' },
  'a-space-compact': { template: '<div><slot /></div>' },
  'a-segmented': { template: '<div />' },
  'a-switch': { template: '<button />' },
  'a-input-number': { template: '<input type="number" />' },
  'a-select': { template: '<select />' },
  'a-checkbox-group': { template: '<div />' },
  'a-descriptions': { template: '<div><slot /></div>' },
  'a-descriptions-item': { template: '<div><slot /></div>' },
}

describe('settings API key masking', () => {
  const setSecret = vi.fn()
  const getSecret = vi.fn()
  const describeSecret = vi.fn(async (key: string) => ({
    configured: true,
    masked: key.startsWith('deepseek') ? '••••••••1bc3' : '••••••••GayG',
  }))

  beforeEach(() => {
    api.get.mockImplementation((url: string) => {
      if (url === '/settings') return Promise.resolve({ data: { 'ai.provider': 'deepseek' } })
      if (url === '/settings/preferences') return Promise.resolve({ data: { daily_study_hours: 5, expected_score: 330, target_major: '计算机技术', target_regions: ['华南'], risk_preference: '均衡' } })
      return Promise.resolve({ data: {} })
    })
    api.put.mockResolvedValue({ data: {} })
    Object.defineProperty(window, 'yantu', { configurable: true, value: {
      describeSecret,
      getSecret,
      setSecret,
      getBackendInfo: vi.fn().mockResolvedValue({ status: 'ready', baseUrl: 'http://127.0.0.1:8000', token: 'test' }),
      restartBackend: vi.fn(),
      getAppInfo: vi.fn().mockResolvedValue({ version: '1.0.0', packaged: false }),
      getLoginItem: vi.fn().mockResolvedValue({ openAtLogin: false }),
    } })
  })

  afterEach(() => cleanup())

  it('shows only the masked suffix and replaces the secret only after new input', async () => {
    render(SettingsPage, { global: { stubs } })

    const stored = await screen.findByLabelText('已保存的 API 密钥末四位') as HTMLInputElement
    expect(stored.value).toBe('••••••••1bc3')
    expect(getSecret).not.toHaveBeenCalled()

    await fireEvent.click(screen.getByRole('button', { name: '保存模型服务' }))
    await waitFor(() => expect(api.put).toHaveBeenCalled())
    expect(setSecret).not.toHaveBeenCalled()
    expect(window.yantu?.restartBackend).toHaveBeenCalled()

    await fireEvent.click(screen.getByRole('button', { name: '更换密钥' }))
    const input = await screen.findByPlaceholderText('输入新的 API 密钥')
    await fireEvent.update(input, 'sk-new-secret-9876')
    await fireEvent.click(screen.getByRole('button', { name: '保存模型服务' }))
    await waitFor(() => expect(setSecret).toHaveBeenCalledWith('deepseek.api_key', 'sk-new-secret-9876'))
  })
})
