import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/vue'

const { api, message } = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn() },
  message: { info: vi.fn(), warning: vi.fn(), success: vi.fn() },
}))

vi.mock('@/services/api', () => ({ api }))
vi.mock('ant-design-vue', () => ({ message }))

import WatchlistPage from '@/pages/WatchlistPage.vue'

const target = {
  id: 42,
  school_name: '海南大学',
  college: '计算机科学与技术学院',
  program_code: '085404',
  program_name: '计算机技术',
  latest: {
    exam_subjects: ['思想政治理论', '英语（二）', '数学（二）', '408 计算机学科专业基础'],
    source_id: 7,
  },
}

const stubs = {
  'a-button': {
    props: ['disabled', 'loading'],
    emits: ['click'],
    template: '<button type="button" :disabled="disabled" @click="$emit(\'click\')"><slot /></button>',
  },
  'a-skeleton': { template: '<div />' },
  'a-empty': { props: ['description'], template: '<div><span>{{ description }}</span><slot /></div>' },
  'a-drawer': { template: '<div><slot /></div>' },
  'a-timeline': { template: '<div><slot /></div>' },
  'a-timeline-item': { template: '<div><slot /></div>' },
}

describe('school update target context', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('loads and checks only the current target program', async () => {
    api.get.mockImplementation((url: string) => {
      if (url === '/target-school/impact') return Promise.resolve({ data: { target_program_id: 42 } })
      if (url === '/programs/42') return Promise.resolve({ data: target })
      if (url === '/watchlist') return Promise.resolve({ data: [] })
      return Promise.reject(new Error(`Unexpected request: ${url}`))
    })
    api.post.mockResolvedValue({ data: { id: 9 } })

    render(WatchlistPage, { global: { stubs } })
    expect(await screen.findByText('海南大学 · 计算机技术')).toBeTruthy()
    expect(screen.getByText('暂未发现 海南大学 的信息变化')).toBeTruthy()

    await fireEvent.click(screen.getByRole('button', { name: '检查资料更新' }))
    await waitFor(() => expect(api.post).toHaveBeenCalledWith('/watchlist/compare', expect.objectContaining({
      entity_type: 'school_program',
      entity_id: 42,
      source_id: 7,
    })))
    expect(api.get).not.toHaveBeenCalledWith('/programs')
  })
})
