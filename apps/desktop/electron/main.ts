import { app, BrowserWindow, desktopCapturer, dialog, ipcMain, Menu, nativeImage, safeStorage, screen, session, shell, Tray } from 'electron'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { readFile, writeFile } from 'node:fs/promises'
import { createHash, createHmac } from 'node:crypto'
import { randomUUID } from 'node:crypto'
import type { WebContents } from 'electron'
import WebSocket from 'ws'
import { BackendManager } from './backend-manager.js'
import { cancelSpeechRecognition, getSpeechCapabilities, recognizeSpeech } from './speech-recognizer.js'

// Keep the public build separate from earlier local and competition profiles.
app.setPath(
  'userData',
  process.env.YANTU_USER_DATA_DIR || join(app.getPath('appData'), 'yantu-desktop-public'),
)

// The desktop app owns one local SQLite database and one local API process.
// A second launch must activate the existing workspace rather than competing
// for either resource.
const hasSingleInstanceLock = app.requestSingleInstanceLock()
if (!hasSingleInstanceLock) {
  app.quit()
}

const here = dirname(fileURLToPath(import.meta.url))
const backend = new BackendManager()
let window: BrowserWindow | null = null
let floatingWindow: BrowserWindow | null = null
let assistantWindow: BrowserWindow | null = null
let selectionWindow: BrowserWindow | null = null
let floatingTimerActive = false
type ScreenCaptureResult = { captureId: string; preview: string; summary: string }
type ScreenUnderstandingEvent = { captureId: string; summary: string; error?: string }
type StoredScreenCapture = { image: string; understanding: Promise<string>; createdAt: number; bytes: number }
type SelectionSession = {
  captureId: string
  displayId: number
  frozenImage: string
  frozenPreview: string
  overlayWebContentsId: number
  requester: WebContents
  requesterWindow: BrowserWindow | null
  requesterWasVisible: boolean
  resolve: (value: ScreenCaptureResult) => void
  reject: (reason: Error) => void
}
let activeSelection: SelectionSession | null = null
const storedScreenCaptures = new Map<string, StoredScreenCapture>()
const MAX_SCREEN_CAPTURE_BYTES = 24 * 1024 * 1024
const SCREEN_CAPTURE_TTL_MS = 10 * 60_000
let tray: Tray | null = null
let isQuitting = false
let backendShutdownComplete = false
let closePromptOpen = false
let restoreScheduled = false
const restoreOnLaunch = process.argv.includes('--restore-demo-data')

function assertTrustedRenderer(event: Electron.IpcMainInvokeEvent): void {
  const trusted = [window, floatingWindow, assistantWindow, selectionWindow]
    .some((candidate) => candidate && !candidate.isDestroyed() && candidate.webContents.id === event.sender.id)
  if (!trusted) throw new Error('IPC 调用来源无效')
}

function finiteCoordinate(value: unknown): number {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) throw new Error('窗口坐标无效')
  return Math.round(parsed)
}

function floatingSize(): { width: number; height: number } {
  return floatingTimerActive ? { width: 190, height: 76 } : { width: 68, height: 68 }
}

function normalizeFloatingSize(): void {
  if (!floatingWindow || floatingWindow.isDestroyed()) return
  const [x, y] = floatingWindow.getPosition()
  const { width, height } = floatingSize()
  const [currentWidth, currentHeight] = floatingWindow.getSize()
  if (currentWidth !== width || currentHeight !== height) {
    floatingWindow.setBounds({ x, y, width, height })
  }
}

function sendFloatingTimerState(): void {
  if (!floatingWindow || floatingWindow.isDestroyed()) return
  floatingWindow.webContents.send('desktop:floating-timer-state', { active: floatingTimerActive })
}

function loadRenderer(target: BrowserWindow, mode?: 'floating' | 'assistant' | 'selection'): void {
  const query = mode ? { window: mode } : undefined
  // Keep a second, explicit marker for packaged file:// windows. Electron's
  // loadFile query serialization can be lost during a first navigation, which
  // makes the assistant window fall back to the floating-orb renderer and
  // stretches the orb across the 430x620 assistant window.
  const marker = mode ? `#__desktop_${mode}` : undefined
  if (process.env.VITE_DEV_SERVER_URL) {
    const url = new URL(process.env.VITE_DEV_SERVER_URL)
    if (mode) url.searchParams.set('window', mode)
    if (marker) url.hash = marker
    void target.loadURL(url.toString())
  } else {
    void target.loadFile(join(here, '../dist/index.html'), query ? { query, hash: marker?.slice(1) } : undefined)
  }
}

function showMainWindow(): void {
  floatingWindow?.hide()
  assistantWindow?.hide()
  if (!window) return
  if (window.isMinimized()) window.restore()
  window.show()
  window.focus()
}

app.on('second-instance', () => {
  showMainWindow()
})

function showAssistantPage(): void {
  showMainWindow()
  if (!window) return
  if (process.env.VITE_DEV_SERVER_URL) {
    const url = new URL(process.env.VITE_DEV_SERVER_URL)
    url.hash = '/assistant'
    void window.loadURL(url.toString())
  } else {
    void window.loadFile(join(here, '../dist/index.html'), { hash: '/assistant' })
  }
}

function createTray(): void {
  if (tray) return
  tray = new Tray(nativeImage.createFromPath(join(app.getAppPath(), 'build/icon.ico')))
  tray.setToolTip('研途智航')
  tray.setContextMenu(Menu.buildFromTemplate([
    { label: '打开研途智航', click: showMainWindow },
    { label: '显示悬浮助手', click: () => showFloatingWindow() },
    { type: 'separator' },
    { label: '退出', click: () => { isQuitting = true; app.quit() } },
  ]))
  tray.on('click', showMainWindow)
}

function showFloatingWindow(): void {
  createTray()
  assistantWindow?.hide()
  if (!floatingWindow) {
    const workArea = screen.getPrimaryDisplay().workArea
    floatingWindow = new BrowserWindow({
      width: 68, height: 68,
      x: workArea.x + workArea.width - 84,
      y: workArea.y + Math.round(workArea.height * 0.52),
      frame: false, transparent: true, resizable: false, skipTaskbar: true,
      alwaysOnTop: true, hasShadow: false, backgroundColor: '#00000000',
      webPreferences: { preload: join(here, 'preload.mjs'), contextIsolation: true, nodeIntegration: false, sandbox: true },
    })
    floatingWindow.setAlwaysOnTop(true, 'floating')
    // Dynamic native window clipping is unreliable on Windows transparent
    // surfaces. The renderer owns all rounded pixels instead.
    floatingWindow.webContents.on('did-finish-load', sendFloatingTimerState)
    floatingWindow.on('closed', () => { floatingWindow = null })
    loadRenderer(floatingWindow, 'floating')
  }
  normalizeFloatingSize()
  floatingWindow.showInactive()
}

function openFloatingAssistant(): void {
  // The assistant is a separate desktop surface. Hide the workspace before
  // showing it so the two entry points are never visible at the same time.
  window?.hide()
  if (!floatingWindow) showFloatingWindow()
  const orbPosition = floatingWindow?.getPosition() || [0, 0]
  const workArea = screen.getDisplayNearestPoint({ x: orbPosition[0], y: orbPosition[1] }).workArea
  if (!assistantWindow) {
    assistantWindow = new BrowserWindow({
      width: 430, height: 620,
      show: false, frame: false, transparent: true, resizable: false,
      acceptFirstMouse: true,
      skipTaskbar: true, alwaysOnTop: true, hasShadow: false,
      backgroundColor: '#00000000', autoHideMenuBar: true,
      title: '研途助手', icon: join(app.getAppPath(), 'build/icon.ico'),
      webPreferences: { preload: join(here, 'preload.mjs'), contextIsolation: true, nodeIntegration: false, sandbox: true },
    })
    assistantWindow.setAlwaysOnTop(true, 'floating')
    assistantWindow.on('close', (event) => {
      if (isQuitting) return
      event.preventDefault()
      assistantWindow?.hide()
      showFloatingWindow()
    })
    assistantWindow.on('closed', () => { assistantWindow = null })
    loadRenderer(assistantWindow, 'assistant')
  }
  const x = Math.max(workArea.x, Math.min(orbPosition[0] - 354, workArea.x + workArea.width - 430))
  const y = Math.max(workArea.y, Math.min(orbPosition[1] - 272, workArea.y + workArea.height - 620))
  assistantWindow.setBounds({ x, y, width: 430, height: 620 })
  floatingWindow?.hide()
  assistantWindow.show()
  // Transparent frameless windows can otherwise keep the first click as a
  // window-activation click, making the textarea appear visually focused but
  // not editable in the packaged build.
  assistantWindow.setFocusable(true)
  assistantWindow.focus()
  assistantWindow.webContents.send('desktop:assistant-opened')
}

async function requestClose(): Promise<void> {
  if (!window || closePromptOpen) return
  closePromptOpen = true
  try {
    const result = await dialog.showMessageBox(window, {
      type: 'question',
      title: '关闭研途智航',
      message: '要如何处理研途智航？',
      detail: '最小化到后台会继续保留学习计时、悬浮球和托盘入口。',
      buttons: ['最小化到后台', '退出程序', '取消'],
      defaultId: 0,
      cancelId: 2,
      noLink: true,
    })
    if (result.response === 0) {
      window.hide()
      showFloatingWindow()
    } else if (result.response === 1) {
      isQuitting = true
      app.quit()
    }
  } finally {
    closePromptOpen = false
  }
}

for (const stream of [process.stdout, process.stderr]) {
  stream?.on('error', (error: NodeJS.ErrnoException) => {
    if (error.code !== 'EPIPE') throw error
  })
}

function createWindow(): void {
  const workArea = screen.getPrimaryDisplay().workAreaSize
  const availableWidth = Math.max(980, Math.min(1440, workArea.width - 80))
  const availableHeight = Math.max(620, Math.min(900, workArea.height - 80))
  const heightByWidth = Math.round(availableWidth / 1.6)
  const initialHeight = Math.min(availableHeight, heightByWidth)
  const initialWidth = Math.min(availableWidth, Math.round(initialHeight * 1.6))
  window = new BrowserWindow({
    width: initialWidth,
    height: initialHeight,
    minWidth: 980,
    minHeight: 620,
    show: false,
    frame: false,
    autoHideMenuBar: true,
    backgroundColor: '#f3f6f9',
    title: '研途智航',
    icon: join(app.getAppPath(), 'build/icon.ico'),
    webPreferences: {
      preload: join(here, 'preload.mjs'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true,
      webviewTag: true,
    },
  })
  const isBrowserUrl = (value: string): boolean => {
    try {
      const url = new URL(value)
      return url.protocol === 'https:' || url.protocol === 'http:'
    } catch { return false }
  }
  window.webContents.on('will-attach-webview', (event, webPreferences, params) => {
    delete webPreferences.preload
    webPreferences.nodeIntegration = false
    webPreferences.contextIsolation = true
    webPreferences.sandbox = true
    if (!isBrowserUrl(params.src)) event.preventDefault()
  })
  window.webContents.on('did-attach-webview', (_event, guest) => {
    guest.setWindowOpenHandler(({ url }) => {
      if (isBrowserUrl(url)) {
        setImmediate(() => {
          if (!guest.isDestroyed()) void guest.loadURL(url)
        })
      }
      return { action: 'deny' }
    })
    guest.on('will-navigate', (event, url) => { if (!isBrowserUrl(url)) event.preventDefault() })
    guest.on('will-redirect', (event, url) => { if (!isBrowserUrl(url)) event.preventDefault() })
  })
  // Start in the original 16:10 workspace ratio while leaving maximize and
  // free-form resizing under the user's control.
  window.center()
  // Always start at the browser's normal zoom level. Windows DPI scaling is
  // handled by Chromium itself; this prevents a previously persisted zoom
  // value from shrinking the entire workspace.
  window.webContents.setZoomFactor(1)
  window.once('ready-to-show', () => window?.show())
  window.on('minimize', () => showFloatingWindow())
  window.on('restore', () => { floatingWindow?.hide(); assistantWindow?.hide() })
  window.on('focus', () => { floatingWindow?.hide(); assistantWindow?.hide() })
  window.on('close', (event) => {
    if (isQuitting) return
    event.preventDefault()
    void requestClose()
  })
  window.webContents.setWindowOpenHandler(({ url }) => {
    if (url.startsWith('https://') || url.startsWith('http://')) void shell.openExternal(url)
    return { action: 'deny' }
  })
  loadRenderer(window)
}

ipcMain.handle('backend:info', (event) => { assertTrustedRenderer(event); return backend.info })
ipcMain.handle('backend:restart', async (event) => { assertTrustedRenderer(event); return backend.restart(await configuredSecrets()) })
ipcMain.handle('backend:restore-demo-data', async (event) => {
  assertTrustedRenderer(event)
  if (restoreScheduled) return backend.info
  restoreScheduled = true

  // Relaunching the Electron process also terminates vite-plugin-electron's
  // development session, leaving the new window pointed at a dead Vite URL.
  // In development, restart the owned backend and reload the renderer in the
  // current Electron process. Packaged builds can safely relaunch completely.
  if (!app.isPackaged) {
    try {
      const connection = await backend.restoreDemoData(await configuredSecrets())
      setTimeout(() => {
        if (window && !window.isDestroyed()) window.webContents.reloadIgnoringCache()
      }, 250)
      return connection
    } finally {
      restoreScheduled = false
    }
  }

  void (async () => {
    await backend.stop().catch(() => undefined)
    isQuitting = true
    const args = [...process.argv.slice(1).filter((arg) => arg !== '--restore-demo-data'), '--restore-demo-data']
    app.relaunch({ args })
    app.exit(0)
  })()
  return backend.info
})
ipcMain.handle('dialog:select-files', async (event) => {
  assertTrustedRenderer(event)
  const result = await dialog.showOpenDialog(window!, {
    properties: ['openFile', 'multiSelections'],
    filters: [{ name: '支持的资料', extensions: ['pdf', 'docx', 'txt', 'md', 'html', 'csv', 'xlsx'] }],
  })
  return result.canceled ? [] : result.filePaths
})
ipcMain.handle('shell:open-external', async (_event, url: string) => {
  assertTrustedRenderer(_event)
  if (!/^https?:\/\//.test(url)) throw new Error('只允许打开 HTTP(S) 链接')
  await shell.openExternal(url)
})
ipcMain.handle('app:info', (event) => { assertTrustedRenderer(event); return { version: app.getVersion(), packaged: app.isPackaged } })
ipcMain.handle('app:login-item', (event) => { assertTrustedRenderer(event); return { openAtLogin: app.getLoginItemSettings().openAtLogin } })
ipcMain.handle('app:set-login-item', (_event, enabled: boolean) => {
  assertTrustedRenderer(_event)
  app.setLoginItemSettings({
    openAtLogin: Boolean(enabled),
    path: process.execPath,
    args: app.isPackaged ? [] : [app.getAppPath()],
  })
  return { openAtLogin: app.getLoginItemSettings().openAtLogin }
})
ipcMain.handle('desktop:show-main', (event) => { assertTrustedRenderer(event); return showMainWindow() })
ipcMain.handle('desktop:show-assistant-page', (event) => { assertTrustedRenderer(event); return showAssistantPage() })
ipcMain.handle('desktop:open-assistant', (event) => { assertTrustedRenderer(event); return openFloatingAssistant() })
ipcMain.handle('desktop:hide-assistant', (event) => {
  assertTrustedRenderer(event)
  assistantWindow?.hide()
  showFloatingWindow()
})
ipcMain.handle('desktop:get-floating-position', (event) => {
  assertTrustedRenderer(event)
  if (!floatingWindow || floatingWindow.isDestroyed()) return null
  const [x, y] = floatingWindow.getPosition()
  return { x, y }
})
ipcMain.handle('desktop:move-floating', (_event, position: { x: number; y: number }) => {
  assertTrustedRenderer(_event)
  if (!floatingWindow) return
  // Dragging changes coordinates only. Restore the native bounds first so a
  // stale assistant size can never deform the orb during a move.
  normalizeFloatingSize()
  const next = { x: finiteCoordinate(position?.x), y: finiteCoordinate(position?.y) }
  const area = screen.getDisplayNearestPoint(next).workArea
  const [width, height] = floatingWindow.getSize()
  floatingWindow.setPosition(
    Math.max(area.x, Math.min(next.x, area.x + area.width - width)),
    Math.max(area.y, Math.min(next.y, area.y + area.height - height)),
  )
  normalizeFloatingSize()
})
ipcMain.handle('desktop:move-floating-by', (_event, offset: { x: number; y: number }) => {
  assertTrustedRenderer(_event)
  const target = assistantWindow?.isVisible() ? assistantWindow : floatingWindow
  if (!target) return
  const [x, y] = target.getPosition()
  const [width, height] = target.getSize()
  const next = { x: x + finiteCoordinate(offset?.x), y: y + finiteCoordinate(offset?.y) }
  const area = screen.getDisplayNearestPoint(next).workArea
  target.setPosition(
    Math.max(area.x, Math.min(next.x, area.x + area.width - width)),
    Math.max(area.y, Math.min(next.y, area.y + area.height - height)),
  )
})
ipcMain.handle('desktop:set-floating-timer', (_event, active: boolean) => {
  assertTrustedRenderer(_event)
  floatingTimerActive = Boolean(active)
  if (!floatingWindow) return
  const [x, y] = floatingWindow.getPosition()
  const { width, height } = floatingSize()
  floatingWindow.setBounds({ x, y, width, height })
  sendFloatingTimerState()
})
ipcMain.handle('desktop:get-floating-timer-state', (event) => { assertTrustedRenderer(event); return { active: floatingTimerActive } })
ipcMain.handle('window:minimize', (event) => { assertTrustedRenderer(event); return window?.minimize() })
ipcMain.handle('window:toggle-maximize', (event) => {
  assertTrustedRenderer(event)
  if (!window) return false
  if (window.isMaximized()) window.unmaximize()
  else window.maximize()
  return window.isMaximized()
})
ipcMain.handle('window:close', (event) => { assertTrustedRenderer(event); return void requestClose() })
ipcMain.handle('speech:capabilities', (event) => { assertTrustedRenderer(event); return getSpeechCapabilities() })
ipcMain.handle('speech:recognize', (_event, options: { culture?: string; timeoutSeconds?: number }) => { assertTrustedRenderer(_event); return recognizeSpeech(options) })
ipcMain.handle('speech:cancel', (event) => { assertTrustedRenderer(event); return cancelSpeechRecognition() })

const allowedSecrets = new Set([
  'deepseek.api_key',
  'xfyun_spark.api_key',
  'xfyun.rtasr.app_id',
  'xfyun.rtasr.api_key',
  'xfyun.tts.app_id',
  'xfyun.tts.api_password',
  'xfyun.hyper_tts.app_id',
  'xfyun.hyper_tts.api_key',
  'xfyun.hyper_tts.api_secret',
  'xfyun.ise.app_id',
  'xfyun.ise.api_key',
  'xfyun.ise.api_secret',
])
const secretsPath = () => join(app.getPath('userData'), 'secure-secrets.json')
async function readSecrets(): Promise<Record<string, string>> {
  try { return JSON.parse(await readFile(secretsPath(), 'utf8')) as Record<string, string> }
  catch { return {} }
}
async function pruneUnreadableSecrets(): Promise<void> {
  if (!safeStorage.isEncryptionAvailable()) return
  const values = await readSecrets()
  let changed = false
  // safeStorage ciphertext is tied to the Windows encryption context. A copied,
  // stale, or damaged profile must not prevent the local backend from starting.
  for (const [key, encrypted] of Object.entries(values)) {
    try {
      safeStorage.decryptString(Buffer.from(encrypted, 'base64'))
    } catch {
      delete values[key]
      changed = true
    }
  }
  if (!changed) return
  await writeFile(secretsPath(), JSON.stringify(values), { encoding: 'utf8', mode: 0o600 })
}
async function configuredSecrets(): Promise<{ deepseekApiKey: string; xfyunSparkApiKey: string }> {
  return {
    deepseekApiKey: await readSecretValue('deepseek.api_key'),
    xfyunSparkApiKey: await readSecretValue('xfyun_spark.api_key'),
  }
}
async function readSecretValue(key: string): Promise<string> {
  const values = await readSecrets()
  const encrypted = values[key]
  if (!encrypted || !safeStorage.isEncryptionAvailable()) return ''
  try { return safeStorage.decryptString(Buffer.from(encrypted, 'base64')) }
  catch { return '' }
}
ipcMain.handle('secrets:set', async (_event, key: string, value: string) => {
  assertTrustedRenderer(_event)
  if (!allowedSecrets.has(key)) throw new Error('不允许的密钥名称')
  if (!safeStorage.isEncryptionAvailable()) throw new Error('系统安全存储当前不可用，密钥未保存')
  const values = await readSecrets()
  values[key] = safeStorage.encryptString(value).toString('base64')
  await writeFile(secretsPath(), JSON.stringify(values), { encoding: 'utf8', mode: 0o600 })
  return { stored: true, masked: value ? `••••${value.slice(-4)}` : '' }
})
ipcMain.handle('secrets:get', async (_event, key: string) => {
  assertTrustedRenderer(_event)
  if (!allowedSecrets.has(key)) throw new Error('不允许的密钥名称')
  const values = await readSecrets(); const encrypted = values[key]
  if (!encrypted) return ''
  if (!safeStorage.isEncryptionAvailable()) throw new Error('系统安全存储当前不可用')
  return safeStorage.decryptString(Buffer.from(encrypted, 'base64'))
})
ipcMain.handle('secrets:describe', async (_event, key: string) => {
  assertTrustedRenderer(_event)
  if (!allowedSecrets.has(key)) throw new Error('不允许的密钥名称')
  const value = await readSecretValue(key)
  return { configured: Boolean(value), masked: value ? `••••••••${value.slice(-4)}` : '' }
})
ipcMain.handle('secrets:delete', async (_event, key: string) => {
  assertTrustedRenderer(_event)
  if (!allowedSecrets.has(key)) throw new Error('不允许的密钥名称')
  const values = await readSecrets(); delete values[key]
  await writeFile(secretsPath(), JSON.stringify(values), { encoding: 'utf8', mode: 0o600 })
  return { deleted: true }
})

type RtasrSession = {
  socket: WebSocket
  finalText: string
  closeTimer?: NodeJS.Timeout
}
let rtasrSession: RtasrSession | null = null

function parseRtasrText(payload: any): { text: string; final: boolean } {
  if (payload?.biz === 'trans') return { text: String(payload.src || payload.dst || ''), final: Boolean(payload.isEnd) }
  const words: string[] = []
  for (const rt of payload?.cn?.st?.rt || []) {
    for (const ws of rt.ws || []) for (const cw of ws.cw || []) if (cw.w) words.push(String(cw.w))
  }
  return { text: words.join(''), final: String(payload?.cn?.st?.type || '') === '0' }
}

async function startRtasr(culture: string): Promise<{ started: true }> {
  await stopRtasr()
  const appId = await readSecretValue('xfyun.rtasr.app_id')
  const apiKey = await readSecretValue('xfyun.rtasr.api_key')
  if (!appId || !apiKey) throw new Error('实时语音转写凭据未配置')
  const ts = Math.floor(Date.now() / 1000).toString()
  const digest = createHash('md5').update(appId + ts).digest('hex')
  const signa = createHmac('sha1', apiKey).update(digest).digest('base64')
  const query = new URLSearchParams({
    appid: appId,
    ts,
    signa,
    lang: culture === 'en-US' ? 'en' : 'cn',
    pd: 'edu',
    engLangType: culture === 'en-US' ? '1' : '2',
  })
  const socket = new WebSocket('wss://rtasr.xfyun.cn/v1/ws?' + query.toString())
  const session: RtasrSession = { socket, finalText: '' }
  rtasrSession = session
  await new Promise<void>((resolve, reject) => {
    socket.on('message', (raw) => {
      try {
        const message = JSON.parse(raw.toString())
        if (message.action === 'started' && String(message.code) === '0') { resolve(); return }
        if (message.action === 'error') { reject(new Error('实时语音转写连接失败：' + (message.desc || message.code))); return }
        if (message.action !== 'result') return
        const result = parseRtasrText(JSON.parse(message.data || '{}'))
        if (!result.text) return
        session.finalText = result.text
        window?.webContents.send('speech:transcript', { text: result.text, final: result.final, confidence: result.final ? .92 : .72 })
      } catch { /* Ignore malformed provider frames. */ }
    })
    socket.once('open', () => undefined)
    socket.once('error', (error) => reject(error instanceof Error ? error : new Error('实时语音转写网络错误')))
  }).catch(async (error) => {
    await stopRtasr()
    throw error
  })
  return { started: true }
}

function sendRtasrAudio(data: ArrayBuffer): void {
  if (rtasrSession?.socket.readyState === WebSocket.OPEN) rtasrSession.socket.send(Buffer.from(data))
}

async function stopRtasr(): Promise<{ text: string; confidence: number; reason: 'recognized' | 'no_speech' }> {
  const session = rtasrSession
  if (!session) return { text: '', confidence: 0, reason: 'no_speech' }
  if (session.socket.readyState === WebSocket.OPEN) session.socket.send(JSON.stringify({ end: true }))
  const result = await new Promise<{ text: string; confidence: number; reason: 'recognized' | 'no_speech' }>((resolve) => {
    session.closeTimer = setTimeout(() => resolve({ text: session.finalText, confidence: session.finalText ? .92 : 0, reason: session.finalText ? 'recognized' : 'no_speech' }), 1200)
    session.socket.once('close', () => resolve({ text: session.finalText, confidence: session.finalText ? .92 : 0, reason: session.finalText ? 'recognized' : 'no_speech' }))
  })
  if (session.closeTimer) clearTimeout(session.closeTimer)
  if (rtasrSession === session) rtasrSession = null
  return result
}

ipcMain.handle('speech:rtasr-start', (_event, culture?: string) => startRtasr(culture === 'en-US' ? 'en-US' : 'zh-CN'))
ipcMain.on('speech:rtasr-audio', (_event, data: ArrayBuffer) => sendRtasrAudio(data))
ipcMain.handle('speech:rtasr-stop', () => stopRtasr())
ipcMain.handle('speech:rtasr-test', async () => {
  const result = await startRtasr('zh-CN')
  await stopRtasr()
  return { ...result, provider: 'xfyun_rtasr' }
})

async function synthesizeTts(
  text: string,
  culture: string,
  voice = 'x5_lingyuzhao_flow',
  options?: { rate?: number; pitch?: number; volume?: number },
): Promise<{ audio: string; sampleRate: number; encoding?: 'pcm_s16le' | 'mp3' }> {
  if (culture !== 'en-US') {
    return synthesizeHyperTts(text, voice, options)
  }
  const appId = await readSecretValue('xfyun.tts.app_id')
  const password = await readSecretValue('xfyun.tts.api_password')
  if (!appId || !password) throw new Error('在线语音合成凭据未配置')
  // The streaming endpoint accepts the console-issued APIPassword via x-api-key.
  // It is intentionally kept in the Electron main process and never exposed to the renderer.
  const socket = new WebSocket('wss://tts-api.xfyun.cn/v2/tts', { headers: { 'x-api-key': password } })
  const audio: Buffer[] = []
  const bounded = (value: number | undefined, fallback: number): number =>
    Math.max(0, Math.min(100, Math.round(Number.isFinite(value) ? Number(value) : fallback)))
  const rate = bounded(options?.rate, 50)
  const pitch = bounded(options?.pitch, 50)
  const volume = bounded(options?.volume, 50)
  const payload = {
    common: { app_id: appId },
    business: {
      aue: 'raw',
      auf: 'audio/L16;rate=16000',
      vcn: voice || (culture === 'en-US' ? 'catherine' : 'xiaoyan'),
      tte: 'UTF8',
      speed: rate,
      pitch,
      volume,
    },
    data: { status: 2, text: Buffer.from(text, 'utf8').toString('base64') },
  }
  await new Promise<void>((resolve, reject) => {
    socket.on('message', (raw) => {
      try {
        const message = JSON.parse(raw.toString())
        if (Number(message.code) !== 0) { reject(new Error('在线语音合成失败：' + (message.message || message.code))); return }
        const chunk = message.data?.audio
        if (chunk) audio.push(Buffer.from(chunk, 'base64'))
        if (Number(message.data?.status) === 2) resolve()
      } catch (error) { reject(error instanceof Error ? error : new Error('在线语音合成响应解析失败')) }
    })
    socket.once('error', (error) => reject(error instanceof Error ? error : new Error('在线语音合成网络错误')))
    socket.once('open', () => socket.send(JSON.stringify(payload)))
  })
  socket.close()
  return { audio: Buffer.concat(audio).toString('base64'), sampleRate: 16000, encoding: 'pcm_s16le' }
}

ipcMain.handle('speech:tts-synthesize', (_event, options: { text: string; culture?: string; voice?: string; rate?: number; pitch?: number; volume?: number }) =>
  synthesizeTts(
    String(options?.text || '').slice(0, 4000),
    options?.culture === 'en-US' ? 'en-US' : 'zh-CN',
    options?.voice || 'x5_lingyuzhao_flow',
    { rate: options?.rate, pitch: options?.pitch, volume: options?.volume },
  ))

function buildIseUrl(apiKey: string, apiSecret: string): string {
  const host = 'ise-api.xfyun.cn'
  const path = '/v2/open-ise'
  const date = new Date().toUTCString()
  // ISE signs the literal request line, without a `request-line:` prefix.
  const origin = 'host: ' + host + '\ndate: ' + date + '\nGET ' + path + ' HTTP/1.1'
  const signature = createHmac('sha256', apiSecret).update(origin).digest('base64')
  const authorizationOrigin = 'api_key="' + apiKey + '",algorithm="hmac-sha256",headers="host date request-line",signature="' + signature + '"'
  const authorization = Buffer.from(authorizationOrigin).toString('base64')
  return 'wss://' + host + path + '?' + new URLSearchParams({ authorization, date, host }).toString()
}

function buildImageUnderstandingUrl(apiKey: string, apiSecret: string): string {
  const host = 'spark-api.cn-huabei-1.xf-yun.com'
  const path = '/v2.1/image'
  const date = new Date().toUTCString()
  const signature = createHmac('sha256', apiSecret).update(`host: ${host}\ndate: ${date}\nGET ${path} HTTP/1.1`).digest('base64')
  const authorization = Buffer.from(`api_key="${apiKey}", algorithm="hmac-sha256", headers="host date request-line", signature="${signature}"`).toString('base64')
  return `wss://${host}${path}?${new URLSearchParams({ authorization, date, host }).toString()}`
}

function buildHyperTtsUrl(apiKey: string, apiSecret: string): string {
  const host = 'cbm01.cn-huabei-1.xf-yun.com'
  const path = '/v1/private/mcd9m97e6'
  const date = new Date().toUTCString()
  const signature = createHmac('sha256', apiSecret).update(`host: ${host}\ndate: ${date}\nGET ${path} HTTP/1.1`).digest('base64')
  const authorization = Buffer.from(`api_key="${apiKey}", algorithm="hmac-sha256", headers="host date request-line", signature="${signature}"`).toString('base64')
  return `wss://${host}${path}?${new URLSearchParams({ authorization, date, host }).toString()}`
}

async function synthesizeHyperTts(text: string, voice: string, options?: { rate?: number; pitch?: number; volume?: number }): Promise<{ audio: string; sampleRate: number; encoding: 'mp3' }> {
  const appId = await readSecretValue('xfyun.hyper_tts.app_id')
  const apiKey = await readSecretValue('xfyun.hyper_tts.api_key')
  const apiSecret = await readSecretValue('xfyun.hyper_tts.api_secret')
  if (!appId || !apiKey || !apiSecret) throw new Error('超拟人语音合成凭据未配置')
  const bounded = (value: number | undefined, fallback: number): number => Math.max(0, Math.min(100, Math.round(Number.isFinite(value) ? Number(value) : fallback)))
  const socket = new WebSocket(buildHyperTtsUrl(apiKey, apiSecret))
  const audio: Buffer[] = []
  let sampleRate = 16000
  await new Promise<void>((resolve, reject) => {
    socket.on('message', (raw) => {
      try {
        const message = JSON.parse(raw.toString())
        const code = Number(message.code ?? message.header?.code)
        if (code !== 0) return reject(new Error(String(message.message ?? message.header?.message ?? code)))
        const chunk = message.data?.audio ?? message.payload?.audio?.audio
        if (chunk) audio.push(Buffer.from(chunk, 'base64'))
        if (Number(message.payload?.audio?.sample_rate)) sampleRate = Number(message.payload.audio.sample_rate)
        const status = Number(message.data?.status ?? message.header?.status)
        if (status === 2) resolve()
      } catch (error) { reject(error) }
    })
    socket.once('error', reject)
    socket.once('open', () => socket.send(JSON.stringify({
      header: { app_id: appId, status: 2 },
      parameter: {
        oral: { oral_level: 'mid' },
        tts: {
          vcn: voice || 'x5_lingyuzhao_flow',
          speed: bounded(options?.rate, 48),
          pitch: bounded(options?.pitch, 46),
          volume: bounded(options?.volume, 50),
          bgs: 0,
          reg: 0,
          rdn: 0,
          rhy: 0,
          audio: { encoding: 'lame', sample_rate: 24000, channels: 1, bit_depth: 16, frame_size: 0 },
        },
      },
      payload: { text: { encoding: 'utf8', compress: 'raw', format: 'plain', status: 2, seq: 0, text: Buffer.from(text, 'utf8').toString('base64') } },
    })))
  })
  socket.close()
  if (!audio.length) throw new Error('超拟人语音合成未返回音频')
  return { audio: Buffer.concat(audio).toString('base64'), sampleRate, encoding: 'mp3' }
}

async function captureScreenPreview(
  rect?: { x: number; y: number; width: number; height: number },
  displayId?: number,
  frozenImage?: string,
  preserveFullSize = false,
): Promise<{ preview: string; image: string }> {
  const display = screen.getAllDisplays().find((item) => item.id === displayId) || screen.getPrimaryDisplay()
  let sourceImage = frozenImage ? nativeImage.createFromBuffer(Buffer.from(frozenImage, 'base64')) : null
  if (!sourceImage || sourceImage.isEmpty()) {
    const sources = await desktopCapturer.getSources({
      types: ['screen'],
      thumbnailSize: {
        width: Math.round(display.bounds.width * display.scaleFactor),
        height: Math.round(display.bounds.height * display.scaleFactor),
      },
    })
    const source = sources.find((item) => item.display_id === String(display.id)) || sources[0]
    if (!source || source.thumbnail.isEmpty()) throw new Error('未能获取当前屏幕')
    sourceImage = source.thumbnail
  }
  const size = sourceImage.getSize()
  const ratioX = size.width / display.bounds.width
  const ratioY = size.height / display.bounds.height
  const crop = rect ? {
    x: Math.max(0, Math.round(rect.x * ratioX)),
    y: Math.max(0, Math.round(rect.y * ratioY)),
    width: Math.min(size.width, Math.max(1, Math.round(rect.width * ratioX))),
    height: Math.min(size.height, Math.max(1, Math.round(rect.height * ratioY))),
  } : null
  if (crop) {
    crop.width = Math.min(crop.width, size.width - crop.x)
    crop.height = Math.min(crop.height, size.height - crop.y)
  }
  const selected = crop ? sourceImage.crop(crop) : sourceImage
  const output = preserveFullSize ? selected : selected.resize({ width: Math.min(1280, selected.getSize().width) })
  const image = output.toPNG().toString('base64')
  const previewImage = selected.resize({ width: Math.min(720, selected.getSize().width) }).toJPEG(78).toString('base64')
  return { preview: `data:image/jpeg;base64,${previewImage}`, image }
}

async function understandScreenImage(image: string): Promise<string> {
  const appId = await readSecretValue('xfyun.ise.app_id')
  const apiKey = await readSecretValue('xfyun.ise.api_key')
  const apiSecret = await readSecretValue('xfyun.ise.api_secret')
  if (!appId || !apiKey || !apiSecret) throw new Error('图片理解服务凭据未配置')
  const socket = new WebSocket(buildImageUnderstandingUrl(apiKey, apiSecret))
  const summary = await new Promise<string>((resolve, reject) => {
    let settled = false
    let content = ''
    const finish = () => {
      if (settled) return
      const value = content.trim()
      if (!value) return fail(new Error('图片理解服务未返回有效内容'))
      settled = true
      resolve(value)
    }
    const fail = (error: unknown) => {
      if (settled) return
      settled = true
      reject(error instanceof Error ? error : new Error(String(error)))
    }
    socket.once('error', fail)
    socket.once('close', () => {
      if (!settled) {
        if (content.trim()) finish()
        else fail(new Error('图片理解服务连接已关闭'))
      }
    })
    socket.on('message', (raw) => {
      try {
        const message = JSON.parse(raw.toString())
        if (Number(message.header?.code) !== 0) throw new Error(String(message.header?.message || message.header?.code || '图片理解失败'))
        const text = (message.payload?.choices?.text || []).map((item: { content?: string }) => String(item.content || '')).join('')
        if (text) content += text
        const status = Number(message.payload?.choices?.status ?? message.header?.status)
        if (status === 2) finish()
      } catch (error) { fail(error) }
    })
    socket.once('open', () => socket.send(JSON.stringify({
      header: { app_id: appId, uid: 'yantu-desktop' },
      parameter: { chat: { domain: 'imagev3', temperature: 0.2, top_k: 4, max_tokens: 1024 } },
      payload: { message: { text: [
        { role: 'user', content: image, content_type: 'image' },
        { role: 'user', content: '你是学习截图转写器，只做忠实提取，不解题。按“题干、选项、公式或图表、界面上下文”输出，没有的字段省略。必须保留数字、符号、选项顺序和代码格式，不得添加截图中不存在的信息。', content_type: 'text' },
      ] } },
    })))
  })
  socket.close()
  return summary
}

function storeScreenCapture(captureId: string, image: string, requester: WebContents): void {
  const cutoff = Date.now() - SCREEN_CAPTURE_TTL_MS
  for (const [id, stored] of storedScreenCaptures) {
    if (stored.createdAt < cutoff) storedScreenCaptures.delete(id)
  }
  const bytes = Buffer.byteLength(image, 'base64')
  if (bytes > MAX_SCREEN_CAPTURE_BYTES) throw new Error('截图尺寸过大，请缩小框选范围后重试。')
  let totalBytes = [...storedScreenCaptures.values()].reduce((sum, stored) => sum + stored.bytes, 0)
  for (const [id, stored] of storedScreenCaptures) {
    if (totalBytes + bytes <= MAX_SCREEN_CAPTURE_BYTES && storedScreenCaptures.size < 8) break
    storedScreenCaptures.delete(id)
    totalBytes -= stored.bytes
  }
  const understanding = understandScreenImage(image)
  storedScreenCaptures.set(captureId, { image, understanding, createdAt: Date.now(), bytes })
  void understanding
    .then((summary) => {
      const event: ScreenUnderstandingEvent = { captureId, summary }
      if (!requester.isDestroyed()) requester.send('desktop:screen-understood', event)
    })
    .catch((error) => {
      const detail = error instanceof Error ? error.message : '图片内容识别失败'
      const event: ScreenUnderstandingEvent = { captureId, summary: '', error: detail }
      if (!requester.isDestroyed()) requester.send('desktop:screen-understood', event)
    })
}

async function getScreenCaptureContext(captureId: string, retry = false): Promise<{ summary: string }> {
  const stored = storedScreenCaptures.get(captureId)
  if (!stored) throw new Error('截图上下文已失效，请重新截图。')
  if (retry) {
    stored.understanding = understandScreenImage(stored.image)
    stored.createdAt = Date.now()
  }
  try {
    const summary = (await stored.understanding).trim()
    if (!summary) throw new Error('图片理解服务未返回有效内容')
    return { summary }
  } catch (error) {
    const detail = error instanceof Error ? error.message : '图片内容识别失败'
    throw new Error(`截图内容未能加入上下文：${detail}`)
  }
}

function createSelectionWindow(display: Electron.Display): BrowserWindow {
  if (selectionWindow && !selectionWindow.isDestroyed()) {
    selectionWindow.destroy()
    selectionWindow = null
  }
  selectionWindow = new BrowserWindow({
    ...display.bounds,
    show: false,
    frame: false,
    transparent: false,
    alwaysOnTop: true,
    skipTaskbar: true,
    resizable: false,
    focusable: true,
    icon: join(app.getAppPath(), 'build/icon.ico'),
    webPreferences: { preload: join(here, 'preload.mjs'), contextIsolation: true, nodeIntegration: false, sandbox: true },
  })
  const createdWindow = selectionWindow
  const createdWebContentsId = createdWindow.webContents.id
  createdWindow.setAlwaysOnTop(true, 'screen-saver')
  createdWindow.on('closed', () => {
    if (selectionWindow === createdWindow) selectionWindow = null
    if (activeSelection?.overlayWebContentsId === createdWebContentsId) {
      const session = activeSelection
      activeSelection = null
      restoreSelectionRequester(session)
      session.reject(new Error('截图窗口已关闭'))
    }
  })
  return createdWindow
}

function restoreSelectionRequester(session: SelectionSession): void {
  const target = session.requesterWindow
  if (!session.requesterWasVisible || !target || target.isDestroyed()) return
  target.show()
  target.focus()
}

async function selectScreenRegion(requester: WebContents): Promise<ScreenCaptureResult> {
  if (activeSelection) throw new Error('已有截图正在进行，请先完成或取消当前框选。')
  const display = screen.getDisplayNearestPoint(screen.getCursorScreenPoint())
  const requesterWindow = BrowserWindow.fromWebContents(requester)
  const requesterWasVisible = Boolean(requesterWindow?.isVisible())
  if (requesterWasVisible) requesterWindow?.hide()
  let frozen: { preview: string; image: string }
  try {
    await new Promise((resolve) => setTimeout(resolve, 120))
    frozen = await captureScreenPreview(undefined, display.id, undefined, true)
  } catch (error) {
    if (requesterWasVisible && requesterWindow && !requesterWindow.isDestroyed()) {
      requesterWindow.show()
      requesterWindow.focus()
    }
    throw error
  }
  const overlay = createSelectionWindow(display)
  const result = new Promise<ScreenCaptureResult>((resolve, reject) => {
    activeSelection = {
      captureId: randomUUID(),
      displayId: display.id,
      frozenImage: frozen.image,
      frozenPreview: frozen.preview,
      overlayWebContentsId: overlay.webContents.id,
      requester,
      requesterWindow,
      requesterWasVisible,
      resolve,
      reject,
    }
  })
  overlay.once('ready-to-show', () => {
    if (activeSelection?.overlayWebContentsId !== overlay.webContents.id) return
    overlay.show()
    overlay.focus()
  })
  overlay.webContents.once('did-fail-load', (_event, code, description) => {
    const session = activeSelection
    if (session?.overlayWebContentsId !== overlay.webContents.id) return
    activeSelection = null
    restoreSelectionRequester(session)
    session.reject(new Error(`截图界面加载失败（${code}）：${description}`))
    if (!overlay.isDestroyed()) overlay.destroy()
  })
  loadRenderer(overlay, 'selection')
  return result
}

function getScreenSelectionFrame(event: Electron.IpcMainInvokeEvent): { preview: string } {
  const session = activeSelection
  if (!session) throw new Error('当前没有可用的截图会话。')
  if (event.sender.id !== selectionWindow?.webContents.id) throw new Error('截图画面请求来源无效。')
  return { preview: session.frozenPreview }
}

async function completeScreenSelection(event: Electron.IpcMainInvokeEvent, rect: { x: number; y: number; width: number; height: number }): Promise<void> {
  const session = activeSelection
  if (!session) throw new Error('当前没有等待确认的截图。')
  if (event.sender.id !== session.overlayWebContentsId) throw new Error('截图确认来源无效。')
  activeSelection = null
  const completedOverlay = selectionWindow
  completedOverlay?.hide()
  try {
    await new Promise((resolve) => setTimeout(resolve, 140))
    const captured = await captureScreenPreview(rect, session.displayId, session.frozenImage)
    restoreSelectionRequester(session)
    session.resolve({ captureId: session.captureId, preview: captured.preview, summary: '' })
    setTimeout(() => {
      if (selectionWindow === completedOverlay) selectionWindow = null
      if (completedOverlay && !completedOverlay.isDestroyed()) completedOverlay.destroy()
    }, 50)
    storeScreenCapture(session.captureId, captured.image, session.requester)
  } catch (error) {
    restoreSelectionRequester(session)
    session.reject(error instanceof Error ? error : new Error('截图未能添加，请重新截图。'))
    setTimeout(() => {
      if (selectionWindow === completedOverlay) selectionWindow = null
      if (completedOverlay && !completedOverlay.isDestroyed()) completedOverlay.destroy()
    }, 50)
  }
}

function cancelScreenSelection(event: Electron.IpcMainInvokeEvent): void {
  const session = activeSelection
  if (!session) throw new Error('当前没有等待取消的截图。')
  if (event.sender.id !== session.overlayWebContentsId) throw new Error('截图取消来源无效。')
  activeSelection = null
  const cancelledOverlay = selectionWindow
  cancelledOverlay?.hide()
  restoreSelectionRequester(session)
  session.reject(new Error('已取消截图'))
  setTimeout(() => {
    if (selectionWindow === cancelledOverlay) selectionWindow = null
    if (cancelledOverlay && !cancelledOverlay.isDestroyed()) cancelledOverlay.destroy()
  }, 50)
}

function parseIseMetrics(raw: string): Record<string, unknown> {
  const decoded = raw ? Buffer.from(raw, 'base64').toString('utf8') : ''
  const read = (...names: string[]): number | null => {
    for (const name of names) {
      const attr = decoded.match(new RegExp(`<${name}\\b[^>]*\\bvalue=["']([^"']+)["']`, 'i'))
      const text = decoded.match(new RegExp(`<${name}\\b[^>]*>([^<]+)</${name}>`, 'i'))
      const value = Number(attr?.[1] ?? text?.[1])
      if (Number.isFinite(value)) return value
    }
    const value = NaN
    return Number.isFinite(value) ? value : null
  }
  return {
    score: read('overall', 'total_score', 'score'),
    accuracy: read('accuracy', 'accuracy_score', 'phone_score', 'standard_score'),
    fluency: read('fluency', 'fluency_score'),
    completeness: read('integrity', 'integrity_score', 'completeness'),
    raw: decoded.slice(0, 12000),
  }
}

async function assessSpeech(options: { audio: string; text: string; culture?: string }): Promise<Record<string, unknown>> {
  const appId = await readSecretValue('xfyun.ise.app_id')
  const apiKey = await readSecretValue('xfyun.ise.api_key')
  const apiSecret = await readSecretValue('xfyun.ise.api_secret')
  if (!appId || !apiKey || !apiSecret) throw new Error('语音测评凭据未配置')
  const socket = new WebSocket(buildIseUrl(apiKey, apiSecret))
  const business = {
    category: 'read_sentence',
    sub: 'ise',
    ent: options.culture === 'en-US' ? 'en_vip' : 'cn_vip',
    cmd: 'ssb',
    auf: 'audio/L16;rate=16000',
    aue: 'raw',
    rst: 'entirety',
    tte: 'utf-8',
    ttp_skip: true,
    ise_unite: '1',
    extra_ability: 'multi_dimension',
    text: Buffer.from('\uFEFF' + options.text.slice(0, 4000), 'utf8').toString('base64'),
  }
  const handshake = {
    common: { app_id: appId },
    business,
    data: { status: 0 },
  }
  const pcm = Buffer.from(options.audio, 'base64')
  if (!pcm.length) throw new Error('语音评测未收到有效音频')
  const result = await new Promise<Record<string, unknown>>((resolve, reject) => {
    let settled = false
    let finalData = ''
    const finish = (value: Record<string, unknown>) => {
      if (settled) return
      settled = true
      resolve(value)
    }
    socket.on('message', (raw) => {
      try {
        const message = JSON.parse(raw.toString())
        if (Number(message.code) !== 0) {
          if (!settled) reject(new Error('语音测评失败：' + (message.message || message.code)))
          return
        }
        if (message.data?.data) finalData = String(message.data.data)
        if (Number(message.data?.status) === 2) finish(finalData ? parseIseMetrics(finalData) : { score: null, raw: '' })
      } catch (error) { reject(error instanceof Error ? error : new Error('语音测评响应解析失败')) }
    })
    socket.once('error', (error) => reject(error instanceof Error ? error : new Error('语音测评网络错误')))
    socket.once('open', () => {
      socket.send(JSON.stringify(handshake))
      void (async () => {
        await new Promise((wait) => setTimeout(wait, 80))
        const frameSize = 1280
        for (let offset = 0; offset < pcm.length; offset += frameSize) {
          const end = Math.min(offset + frameSize, pcm.length)
          const last = end >= pcm.length
          socket.send(JSON.stringify({
            business: { cmd: 'auw', aus: last ? 4 : offset === 0 ? 1 : 2 },
            data: { status: last ? 2 : 1, data: pcm.subarray(offset, end).toString('base64') },
          }))
          if (!last) await new Promise((wait) => setTimeout(wait, 40))
        }
      })().catch(reject)
    })
  })
  socket.close()
  return result
}

ipcMain.handle('speech:ise-assess', (_event, options: { audio: string; text: string; culture?: string }) =>
  assessSpeech({ audio: String(options?.audio || ''), text: String(options?.text || ''), culture: options?.culture === 'en-US' ? 'en-US' : 'zh-CN' }))
ipcMain.handle('desktop:select-screen', (event) => {
  assertTrustedRenderer(event)
  return selectScreenRegion(event.sender)
})
ipcMain.handle('desktop:screen-context', (_event, captureId: string, retry?: boolean) => {
  assertTrustedRenderer(_event)
  return getScreenCaptureContext(String(captureId || ''), Boolean(retry))
})
ipcMain.handle('desktop:discard-screen-context', (_event, captureId: string) => {
  assertTrustedRenderer(_event)
  return storedScreenCaptures.delete(String(captureId || ''))
})
ipcMain.handle('desktop:selection-frame', (event) => getScreenSelectionFrame(event))
ipcMain.handle('desktop:selection-complete', (event, rect: { x: number; y: number; width: number; height: number }) => completeScreenSelection(event, rect))
ipcMain.handle('desktop:selection-cancel', (event) => cancelScreenSelection(event))

if (hasSingleInstanceLock) app.whenReady().then(async () => {
  // Create the tray icon at launch so background mode is always discoverable.
  createTray()
  await pruneUnreadableSecrets()
  session.defaultSession.setPermissionCheckHandler((_webContents, permission, _origin, details) =>
    permission === 'media' && details.mediaType === 'audio',
  )
  session.defaultSession.setPermissionRequestHandler((_webContents, permission, callback, details) => {
    const mediaTypes = ('mediaTypes' in details ? details.mediaTypes : []) ?? []
    callback(permission === 'media' && mediaTypes.includes('audio') && !mediaTypes.includes('video'))
  })
  if (restoreOnLaunch) {
    try {
      // The previous client has exited before this process touches SQLite.
      await backend.restoreDemoData(await configuredSecrets())
    } catch (error) {
      console.error('Demo data restore failed', error)
      dialog.showErrorBox('恢复演示数据失败', error instanceof Error ? error.message : String(error))
    }
  } else {
    try {
      await backend.start(await configuredSecrets())
    } catch (error) {
      console.error('Backend start failed', error)
    }
  }
  createWindow()
})
app.on('window-all-closed', () => app.quit())
app.on('before-quit', (event) => {
  storedScreenCaptures.clear()
  if (backendShutdownComplete) return
  // Electron does not wait for an async listener by default. Prevent the first
  // quit, stop the owned FastAPI child, then issue the final application quit.
  event.preventDefault()
  isQuitting = true
  void backend.stop()
    .catch(() => undefined)
    .finally(() => {
      backendShutdownComplete = true
      app.quit()
    })
})
