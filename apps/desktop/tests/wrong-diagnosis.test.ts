import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/vue'

const { api } = vi.hoisted(() => ({ api: { get: vi.fn(), post: vi.fn() } }))
vi.mock('@/services/api', () => ({ api }))
vi.mock('vue-router', () => ({ useRouter: () => ({ push: vi.fn() }) }))
vi.mock('ant-design-vue', () => ({ Modal: { success: vi.fn() } }))
import WrongBookPage from '@/pages/WrongBookPage.vue'

const stubs = {
  'a-button': { props: ['disabled'], emits: ['click'], template: '<button :disabled="disabled" @click="$emit(\'click\', $event)"><slot /></button>' },
  'a-skeleton': { template: '<div />' },
  'a-empty': { props: ['description'], template: '<p>{{ description }}</p>' },
  'a-alert': { props: ['message'], template: '<p role="alert">{{ message }}</p>' },
}
function setup() {
  api.get.mockResolvedValue({ data: [1, 2].map(id => ({ id, question: { stem: `题目${id}`, source_year: 2026 },
    error_type: '未分类', root_cause: '待诊断', wrong_count: 1, next_review_at: '2026-11-17' })) })
  render(WrongBookPage, { global: { stubs } })
}
const result = { root_cause: '可能混淆边界条件', model: 'test-model', surface_error: '选项不同',
  missing_prerequisites: ['定义'], suggested_practice_count: 2, evidence: ['本题选项错误'], needs_code_lab: false }
afterEach(() => { cleanup(); vi.resetAllMocks() })

it('uses a diagnosis-only timeout and removes the fixed confidence display', async () => {
  setup()
  api.post.mockResolvedValue({ data: result })
  const buttons = await screen.findAllByRole('button', { name: 'AI 诊断' })
  await fireEvent.click(buttons[0])
  expect((await screen.findAllByText(result.root_cause)).length).toBe(2)
  expect(api.post).toHaveBeenCalledWith('/wrong-records/1/diagnose', undefined, { timeout: 75_000 })
  expect(screen.queryByText(/可信度/)).toBeNull()
})

it('ignores a late response after selecting a different wrong question', async () => {
  let resolve!: (value: unknown) => void
  setup()
  api.post.mockImplementation(() => new Promise(r => { resolve = r }))
  await fireEvent.click((await screen.findAllByRole('button', { name: 'AI 诊断' }))[0])
  await fireEvent.click(screen.getByText('题目2'))
  resolve({ data: result })
  await waitFor(() => expect(screen.queryByText('正在请求 AI 分析，请稍候')).toBeNull())
  expect(screen.queryByText('可能错因分析')).toBeNull()
})

it('shows failure and allows retry without a substitute diagnosis', async () => {
  setup()
  api.post.mockRejectedValue(new Error('offline'))
  await fireEvent.click((await screen.findAllByRole('button', { name: 'AI 诊断' }))[0])
  expect(await screen.findByRole('alert')).toHaveProperty('textContent', expect.stringContaining('未生成替代诊断'))
  expect(screen.queryByText('可能错因分析')).toBeNull()
  api.post.mockResolvedValue({ data: result })
  await fireEvent.click(screen.getAllByRole('button', { name: 'AI 诊断' })[0])
  expect(await screen.findByText('可能错因分析')).toBeTruthy()
})
