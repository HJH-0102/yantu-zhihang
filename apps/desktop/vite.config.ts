import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'
import vue from '@vitejs/plugin-vue'
import electron from 'vite-plugin-electron/simple'

const devPort = Number(process.env.YANTU_WEB_PORT || 5173)

export default defineConfig({
  plugins: [
    vue({ template: { compilerOptions: { isCustomElement: (tag) => tag === 'webview' } } }),
    ...(process.env.YANTU_WEB_ONLY === '1' ? [] : [electron({
      main: { entry: 'electron/main.ts', vite: { build: { rollupOptions: { external: ['ws'] } } } },
      preload: { input: 'electron/preload.ts' },
      renderer: {},
    })]),
  ],
  resolve: {
    alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
  },
  server: { host: '127.0.0.1', port: devPort, strictPort: true },
  build: {
    sourcemap: true,
    // Keep ws as a Node/Electron dependency so its optional native helpers
    // are resolved at runtime instead of being bundled as dynamic requires.
    rollupOptions: {
      external: ['ws'],
      output: {
        manualChunks(id) {
          // Heavy learning tools stay with their lazy route chunks. Forcing them
          // into global vendor chunks makes Vite preload Monaco/graphs/Markmap
          // before the dashboard can render.
          if (id.includes('ant-design-vue')) return 'vendor-ui'
          if (id.includes('/vue/') || id.includes('vue-router') || id.includes('pinia')) return 'vendor-vue'
          return undefined
        },
      },
    },
  },
  test: {
    include: ['tests/**/*.test.ts'],
    environment: 'jsdom',
    setupFiles: ['./tests/setup.ts'],
    clearMocks: true,
  },
})
