import { defineConfig, devices } from '@playwright/test'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const python = process.env.YANTU_PYTHON || 'python'
const webPort = Number(process.env.YANTU_E2E_WEB_PORT || 5173)
const e2eData = resolve(here, `.e2e-data-${process.pid}`)

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 12_000 },
  outputDir: '../../output/playwright/test-results',
  reporter: [['list'], ['html', { outputFolder: '../../output/playwright/report', open: 'never' }]],
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    video: 'retain-on-failure',
  },
  projects: [{ name: 'chromium-desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } } }],
  webServer: [
    {
      command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port 8000`,
      cwd: resolve(here, '../backend'),
      url: 'http://127.0.0.1:8000/api/v1/health',
      env: {
        YANTU_DATA_DIR: e2eData,
        YANTU_API_TOKEN: 'development-only-token',
        YANTU_ENVIRONMENT: 'test',
      },
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: 'pnpm run dev:web',
      cwd: here,
      url: `http://127.0.0.1:${webPort}`,
      env: { YANTU_WEB_ONLY: '1', YANTU_WEB_PORT: String(webPort) },
      reuseExistingServer: false,
      timeout: 120_000,
    },
  ],
})
