import { onBeforeUnmount } from 'vue'
import { gsap } from 'gsap'

type MotionDone = () => void

export function useProductMotion() {
  const activeContexts = new Map<Element, gsap.Context>()
  const reduceMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

  function cancel(element: Element): void {
    activeContexts.get(element)?.revert()
    activeContexts.delete(element)
    gsap.killTweensOf(element)
  }

  function play(
    element: Element,
    from: gsap.TweenVars,
    to: gsap.TweenVars,
    done: MotionDone,
    clearOnComplete = true,
  ): void {
    cancel(element)
    const target = element as HTMLElement
    if (reduceMotion()) {
      gsap.set(target, { ...to, duration: 0 })
      if (clearOnComplete) gsap.set(target, { clearProps: 'transform,opacity,visibility' })
      done()
      return
    }

    const context = gsap.context(() => {
      gsap.fromTo(target, from, {
        ...to,
        overwrite: 'auto',
        onComplete: () => {
          activeContexts.delete(element)
          if (clearOnComplete) gsap.set(target, { clearProps: 'transform,opacity,visibility' })
          done()
        },
      })
    }, target)
    activeContexts.set(element, context)
  }

  function enterPage(element: Element, done: MotionDone): void {
    play(element, { autoAlpha: 0, y: 8 }, { autoAlpha: 1, y: 0, duration: 0.2, ease: 'power2.out' }, done)
  }

  function leavePage(element: Element, done: MotionDone): void {
    play(element, { autoAlpha: 1, y: 0 }, { autoAlpha: 0, y: -4, duration: 0.12, ease: 'power1.in' }, done, false)
  }

  function enterAssistant(element: Element, done: MotionDone): void {
    play(element, { autoAlpha: 0, x: 20, scale: 0.985 }, { autoAlpha: 1, x: 0, scale: 1, duration: 0.2, ease: 'power2.out' }, done)
  }

  function leaveAssistant(element: Element, done: MotionDone): void {
    play(element, { autoAlpha: 1, x: 0, scale: 1 }, { autoAlpha: 0, x: 14, scale: 0.99, duration: 0.14, ease: 'power1.in' }, done, false)
  }

  onBeforeUnmount(() => {
    for (const context of activeContexts.values()) context.revert()
    activeContexts.clear()
  })

  return { cancel, enterPage, leavePage, enterAssistant, leaveAssistant }
}
