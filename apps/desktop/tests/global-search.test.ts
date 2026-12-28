import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/vue'

const { api, push } = vi.hoisted(() => ({
  api: { get: vi.fn() },
  push: vi.fn(),
}))

vi.mock('@/services/api', () => ({ api }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push }) }))

import GlobalSearchDialog from '@/components/GlobalSearchDialog.vue'

const stubs = {
  'a-modal': {
    props: ['open'],
    emits: ['update:open'],
    template: '<div v-if="open" role="dialog"><slot /></div>',
  },
  'a-input': {
    props: ['value'],
    emits: ['update:value'],
    methods: { focus() {} },
    template: '<input :value="value" @input="$emit(\'update:value\', $event.target.value)" />',
  },
}

const navigationItems = [
  { path: '/dashboard', label: '总览', section: '决策', keywords: '首页 今日投入' },
  { path: '/diagnostics', label: '系统诊断', section: '系统', keywords: '健康 备份 恢复 日志' },
]

describe('global search dialog', () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    localStorage.clear()
    api.get.mockResolvedValue({ data: { items: [] } })
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
  })

  it('searches local entities and opens the exact business route', async () => {
    api.get.mockResolvedValue({
      data: {
        items: [{
          key: 'knowledge:8', kind: 'knowledge', title: '快速排序', subtitle: '数据结构 · 知识点',
          description: '通过分区递归完成排序', route: '/courses/1/knowledge-graph?q=%E5%BF%AB%E9%80%9F%E6%8E%92%E5%BA%8F',
          badge: '重要度 90', score: 104,
        }],
      },
    })
    render(GlobalSearchDialog, {
      props: { modelValue: true, navigationItems },
      global: { stubs },
    })

    await fireEvent.update(screen.getByPlaceholderText('搜索学校、专业、知识点、题目、资料或功能'), '快速排序')
    await vi.advanceTimersByTimeAsync(200)
    expect(await screen.findByText('快速排序')).toBeTruthy()
    expect(api.get).toHaveBeenCalledWith('/global-search', { params: { q: '快速排序', limit: 36 } })

    await fireEvent.click(screen.getByText('快速排序'))
    await waitFor(() => expect(push).toHaveBeenCalledWith('/courses/1/knowledge-graph?q=%E5%BF%AB%E9%80%9F%E6%8E%92%E5%BA%8F'))
    expect(JSON.parse(localStorage.getItem('global-search.recent') || '[]')).toHaveLength(1)
  })

  it('finds navigation commands through operational keywords', async () => {
    render(GlobalSearchDialog, {
      props: { modelValue: true, navigationItems },
      global: { stubs },
    })
    await fireEvent.update(screen.getByPlaceholderText('搜索学校、专业、知识点、题目、资料或功能'), '备份')
    await vi.advanceTimersByTimeAsync(200)
    expect(await screen.findByText('系统诊断')).toBeTruthy()
    await fireEvent.click(screen.getByText('系统诊断'))
    expect(push).toHaveBeenCalledWith('/diagnostics')
  })

  it('adds screened official web evidence without blocking local search', async () => {
    api.get.mockImplementation((url: string) => {
      if (url === '/trusted-web-search') {
        return Promise.resolve({ data: {
          query: '北京大学计算机复试线',
          intent: { intent: 'school', label: '院校与招生', confidence: .96, method: 'deepseek' },
          rewritten_query: '北京大学计算机复试线 研究生 招生 官网',
          blocked_count: 3,
          review_method: 'agent_and_rules',
          policy_label: '招生信息仅采用官方来源',
          safeguards: ['招生政策与院校事实仅保留官方来源'],
          items: [{
            key: 'web:18', kind: 'web', title: '北京大学研究生招生网',
            subtitle: '高校官网 · admissions.pku.edu.cn', description: '复试基本分数线公告',
            route: '/browser/18', badge: '官方来源', score: 76, verification_status: 'agent_screened',
          }],
        } })
      }
      return Promise.resolve({ data: { items: [] } })
    })
    render(GlobalSearchDialog, {
      props: { modelValue: true, navigationItems },
      global: { stubs },
    })

    await fireEvent.update(screen.getByPlaceholderText('搜索学校、专业、知识点、题目、资料或功能'), '北京大学计算机复试线')
    await vi.advanceTimersByTimeAsync(500)
    expect(await screen.findByText('北京大学研究生招生网')).toBeTruthy()
    expect(screen.getByText('Agent 判断：院校与招生')).toBeTruthy()
    expect(screen.getByText(/已排除 3 条/)).toBeTruthy()
    expect(screen.getByText(/请结合来源等级与原文核对/)).toBeTruthy()

    await fireEvent.click(screen.getByText('北京大学研究生招生网'))
    expect(push).toHaveBeenCalledWith('/browser/18')
  })
})
