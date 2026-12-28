import { expect, test } from '@playwright/test'

const routes = [
  '/dashboard',
  '/profile',
  '/school-recommendation',
  '/schools',
  '/schools/1/programs/1',
  '/school-compare',
  '/data-center',
  '/plan',
  '/courses',
  '/courses/1/workspace',
  '/courses/1/knowledge-graph',
  '/resource-studio',
  '/formula-cards',
  '/questions',
  '/exams',
  '/wrong-book',
  '/code-lab',
  '/simulators',
  '/assistant',
  '/interview',
  '/watchlist',
  '/notifications',
  '/agent-trace',
  '/settings',
  '/diagnostics',
]

test('all primary pages remain reachable and fit the workspace', async ({ page }) => {
  const consoleErrors: string[] = []
  page.on('console', (message) => {
    if (message.type() === 'error' && !message.text().includes('favicon')) consoleErrors.push(message.text())
  })

  for (const viewport of [
    { name: 'normal', width: 1174, height: 826 },
    { name: 'fullscreen', width: 2560, height: 1400 },
  ]) {
    await page.setViewportSize({ width: viewport.width, height: viewport.height })
    for (const route of routes) {
      await test.step(`${viewport.name}: ${route}`, async () => {
        await page.goto(`/#${route}`)
        await expect(page.locator('.app-shell')).toBeVisible()
        await expect(page.locator('.content-area')).toBeVisible()
        await expect(page.getByText('启动失败', { exact: true })).toHaveCount(0)
        await expect.poll(async () => page.evaluate(() => document.body.scrollWidth <= window.innerWidth + 1)).toBe(true)
        const boundaryIssues = await page.evaluate(() => {
          const content = document.querySelector<HTMLElement>('.content-area')
          if (!content) return ['missing content area']
          const contentRect = content.getBoundingClientRect()
          const candidates = Array.from(content.querySelectorAll<HTMLElement>(
            'button, [role="button"], a.ant-btn, .ant-pagination',
          ))
          const issues: string[] = []
          const isScrollable = (element: HTMLElement): boolean => {
            const style = getComputedStyle(element)
            return /(auto|scroll)/.test(style.overflowY) && element.scrollHeight > element.clientHeight + 1
          }

          for (const candidate of candidates) {
            const style = getComputedStyle(candidate)
            const rect = candidate.getBoundingClientRect()
            if (style.display === 'none' || style.visibility === 'hidden' || rect.width < 1 || rect.height < 1) continue
            if (rect.bottom <= contentRect.bottom - 12 && rect.right <= contentRect.right + 1) continue

            let ancestor = candidate.parentElement
            let reachableByScroll = false
            while (ancestor) {
              if (isScrollable(ancestor)) {
                reachableByScroll = true
                break
              }
              if (ancestor === content) break
              ancestor = ancestor.parentElement
            }
            if (!reachableByScroll) {
              const name = candidate.getAttribute('aria-label')
                || candidate.getAttribute('title')
                || candidate.textContent?.trim().slice(0, 32)
                || candidate.className
              issues.push(`${name}: bottom=${Math.round(rect.bottom)}, workspace=${Math.round(contentRect.bottom)}`)
            }
          }
          return issues.slice(0, 10)
        })
        expect(boundaryIssues).toEqual([])

        const offCenterButtons = await page.evaluate(() => Array.from(
          document.querySelectorAll<HTMLElement>('.content-area .ant-btn > span'),
        ).flatMap((label) => {
          const button = label.closest<HTMLElement>('.ant-btn')
          if (!button) return []
          const buttonRect = button.getBoundingClientRect()
          const labelRect = label.getBoundingClientRect()
          if (buttonRect.width < 1 || buttonRect.height < 1 || labelRect.height < 1) return []
          const offset = Math.abs(
            (buttonRect.top + buttonRect.height / 2) - (labelRect.top + labelRect.height / 2),
          )
          return offset > 3 ? [`${label.textContent?.trim()}: ${offset.toFixed(1)}px`] : []
        }).slice(0, 10))
        expect(offCenterButtons).toEqual([])
      })
    }
  }

  expect(consoleErrors).toEqual([])
})
