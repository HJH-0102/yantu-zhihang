import { defineConfig } from '@playwright/test'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'

const desktopRoot = dirname(fileURLToPath(import.meta.url))

export default defineConfig({
  testDir: './e2e-electron',
  fullyParallel: false,
  workers: 1,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: 'list',
  outputDir: '../../output/playwright/electron-results',
  use: { trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  webServer: {
    command: 'pnpm run dev:web',
    cwd: desktopRoot,
    url: 'http://127.0.0.1:5173',
    env: { YANTU_WEB_ONLY: '1', YANTU_WEB_PORT: '5173' },
    reuseExistingServer: false,
    timeout: 120_000,
  },
})
