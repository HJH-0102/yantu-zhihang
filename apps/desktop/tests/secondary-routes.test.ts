import { describe, expect, it } from 'vitest'

import { router } from '@/router'

describe('secondary page navigation', () => {
  it('defines a deterministic first-level parent for every drill-down page', () => {
    const expectedParents: Record<string, string> = {
      'school-program': '/schools',
      'school-compare': '/school-recommendation',
      'course-workspace': '/courses',
      'knowledge-graph': '/courses',
      'formula-cards': '/courses',
      practice: '/questions',
      exams: '/questions',
      simulators: '/courses',
      assistant: '/dashboard',
      diagnostics: '/settings',
      browser: '/dashboard',
    }

    const routes = new Map(router.getRoutes().map((route) => [String(route.name), route]))
    for (const [name, parent] of Object.entries(expectedParents)) {
      expect(routes.get(name)?.meta.parent).toBe(parent)
    }
  })
})
