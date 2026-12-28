import { _electron as electron, expect, test } from '@playwright/test'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'

const desktopRoot = resolve(import.meta.dirname, '..')
const workspaceRoot = resolve(desktopRoot, '../..')
const python = resolve(workspaceRoot, 'apps/backend/.venv/Scripts/python.exe')
const testData = resolve('D:/CodexWorkplace/artifacts/yantu-demo-restore-e2e-fresh')
const portableExecutable = process.env.YANTU_E2E_EXECUTABLE

const launch = (restore = false) => portableExecutable ? electron.launch({
    executablePath: portableExecutable,
    args: ['--no-sandbox', ...(restore ? ['--restore-demo-data'] : [])],
    cwd: dirname(portableExecutable),
    env: {
      ...process.env,
      YANTU_USER_DATA_DIR: testData,
    },
  }) : electron.launch({
    args: ['.', '--no-sandbox', ...(restore ? ['--restore-demo-data'] : [])],
    cwd: desktopRoot,
    env: {
      ...process.env,
      VITE_DEV_SERVER_URL: 'http://127.0.0.1:5173',
      YANTU_PYTHON: python,
      YANTU_USER_DATA_DIR: testData,
    },
  })

test('restores the baseline before opening the relaunched desktop client', async () => {
  const app = await launch()
  try {
    const main = await app.firstWindow()
    await main.waitForLoadState('domcontentloaded')
    await expect.poll(() => main.evaluate(() => Boolean(window.yantu?.restoreDemoData))).toBe(true)
    const dirtyDir = resolve(testData, 'data', 'generated')
    mkdirSync(dirtyDir, { recursive: true })
    writeFileSync(resolve(dirtyDir, 'restore-test-artifact.txt'), 'remove me')
  } finally {
    await app.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
  }

  for (let attempt = 0; attempt < 2; attempt += 1) {
    const restored = await launch(true)
    try {
      const main = await restored.firstWindow()
      await main.waitForLoadState('domcontentloaded')
      await expect(main.locator('.app-shell')).toBeVisible()
      expect(existsSync(resolve(testData, 'data', 'yantu.db'))).toBe(true)
      expect(existsSync(resolve(testData, 'data', 'generated', 'restore-test-artifact.txt'))).toBe(false)
      const restoredCounts = await main.evaluate(async () => {
        const connection = await window.yantu!.getBackendInfo()
        const request = async (path: string) => {
          const response = await fetch(`${connection.baseUrl}${path}`, {
            headers: { 'x-session-token': connection.token },
          })
          if (!response.ok) throw new Error(`${path}: ${response.status}`)
          return response.json()
        }
        const [documents, questions, schools, runs] = await Promise.all([
          request('/documents?page_size=1'),
          request('/questions?page_size=1'),
          request('/schools?page_size=1'),
          request('/ai/runs'),
        ])
        return {
          documents: documents.total,
          questions: questions.total,
          schools: schools.total,
          runs: runs.length,
        }
      })
      expect(restoredCounts.documents).toBe(97)
      expect(restoredCounts.questions).toBe(322)
      expect(restoredCounts.schools).toBe(147)
      // The reviewed seed contains eleven Agent traces, including the local
      // knowledge-base rebuild. Startup deliberately
      // performs one live school-intelligence refresh, which may finish before
      // this assertion depending on local backend timing.
      expect(restoredCounts.runs).toBeGreaterThanOrEqual(11)
      expect(restoredCounts.runs).toBeLessThanOrEqual(12)
    } finally {
      await restored.evaluate(({ app: electronApp }) => electronApp.exit(0)).catch(() => undefined)
    }
  }
})
