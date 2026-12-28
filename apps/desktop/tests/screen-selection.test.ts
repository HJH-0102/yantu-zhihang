import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import ScreenSelection from '@/components/ScreenSelection.vue'

describe('screen selection', () => {
  afterEach(() => { delete window.yantu })

  it('keeps the selection visible until the user confirms it', async () => {
    const completeScreenSelection = vi.fn().mockResolvedValue(undefined)
    const cancelScreenSelection = vi.fn().mockResolvedValue(undefined)
    window.yantu = {
      getScreenSelectionFrame: vi.fn().mockResolvedValue({ preview: 'data:image/png;base64,frame' }),
      completeScreenSelection,
      cancelScreenSelection,
    } as unknown as NonNullable<typeof window.yantu>
    const wrapper = mount(ScreenSelection)
    await flushPromises()

    await wrapper.find('.selection-layer').trigger('pointerdown', { button: 0, pointerId: 1, clientX: 20, clientY: 30 })
    await wrapper.find('.selection-layer').trigger('pointermove', { pointerId: 1, clientX: 220, clientY: 150 })
    await wrapper.find('.selection-layer').trigger('pointerup', { pointerId: 1 })

    expect(completeScreenSelection).not.toHaveBeenCalled()
    expect(wrapper.find('.selection-toolbar').exists()).toBe(true)
    await wrapper.find('.selection-toolbar .confirm').trigger('click')
    expect(completeScreenSelection).toHaveBeenCalledWith({ x: 20, y: 30, width: 200, height: 120 })
    wrapper.unmount()
  })

  it('unlocks confirmation and explains the error when the main process rejects it', async () => {
    window.yantu = {
      getScreenSelectionFrame: vi.fn().mockResolvedValue({ preview: 'data:image/png;base64,frame' }),
      completeScreenSelection: vi.fn().mockRejectedValue(new Error('截图会话已失效，请重新截图。')),
      cancelScreenSelection: vi.fn().mockResolvedValue(undefined),
    } as unknown as NonNullable<typeof window.yantu>
    const wrapper = mount(ScreenSelection)
    await flushPromises()

    await wrapper.find('.selection-layer').trigger('pointerdown', { button: 0, pointerId: 2, clientX: 40, clientY: 50 })
    await wrapper.find('.selection-layer').trigger('pointermove', { pointerId: 2, clientX: 260, clientY: 190 })
    await wrapper.find('.selection-layer').trigger('pointerup', { pointerId: 2 })
    await wrapper.find('.selection-toolbar .confirm').trigger('click')
    await flushPromises()

    expect(wrapper.find('.selection-toolbar .confirm').attributes('disabled')).toBeUndefined()
    expect(wrapper.text()).toContain('截图会话已失效，请重新截图。')
    wrapper.unmount()
  })
})
