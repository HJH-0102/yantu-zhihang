import { contextBridge, ipcRenderer } from 'electron'

contextBridge.exposeInMainWorld('yantu', {
  getBackendInfo: () => ipcRenderer.invoke('backend:info'),
  restartBackend: () => ipcRenderer.invoke('backend:restart'),
  restoreDemoData: () => ipcRenderer.invoke('backend:restore-demo-data'),
  selectFiles: () => ipcRenderer.invoke('dialog:select-files'),
  openExternal: (url: string) => ipcRenderer.invoke('shell:open-external', url),
  getAppInfo: () => ipcRenderer.invoke('app:info'),
  getLoginItem: () => ipcRenderer.invoke('app:login-item'),
  setLoginItem: (enabled: boolean) => ipcRenderer.invoke('app:set-login-item', enabled),
  showMainWindow: () => ipcRenderer.invoke('desktop:show-main'),
  showAssistantPage: () => ipcRenderer.invoke('desktop:show-assistant-page'),
  openFloatingAssistant: () => ipcRenderer.invoke('desktop:open-assistant'),
  hideFloatingAssistant: () => ipcRenderer.invoke('desktop:hide-assistant'),
  getFloatingPosition: () => ipcRenderer.invoke('desktop:get-floating-position'),
  moveFloating: (position: { x: number; y: number }) => ipcRenderer.invoke('desktop:move-floating', position),
  moveFloatingBy: (offset: { x: number; y: number }) => ipcRenderer.invoke('desktop:move-floating-by', offset),
  setFloatingTimer: (active: boolean) => ipcRenderer.invoke('desktop:set-floating-timer', active),
  getFloatingTimerState: () => ipcRenderer.invoke('desktop:get-floating-timer-state'),
  onFloatingTimerState: (listener: (value: { active: boolean }) => void) => {
    const handler = (_event: Electron.IpcRendererEvent, value: { active: boolean }) => listener(value)
    ipcRenderer.on('desktop:floating-timer-state', handler)
    return () => ipcRenderer.removeListener('desktop:floating-timer-state', handler)
  },
  onAssistantOpened: (listener: () => void) => {
    const handler = () => listener()
    ipcRenderer.on('desktop:assistant-opened', handler)
    return () => ipcRenderer.removeListener('desktop:assistant-opened', handler)
  },
  minimizeWindow: () => ipcRenderer.invoke('window:minimize'),
  toggleMaximizeWindow: () => ipcRenderer.invoke('window:toggle-maximize'),
  closeWindow: () => ipcRenderer.invoke('window:close'),
  selectScreen: () => ipcRenderer.invoke('desktop:select-screen'),
  getScreenContext: (captureId: string, retry = false) => ipcRenderer.invoke('desktop:screen-context', captureId, retry),
  discardScreenContext: (captureId: string) => ipcRenderer.invoke('desktop:discard-screen-context', captureId),
  getScreenSelectionFrame: () => ipcRenderer.invoke('desktop:selection-frame'),
  completeScreenSelection: (rect: { x: number; y: number; width: number; height: number }) => ipcRenderer.invoke('desktop:selection-complete', rect),
  cancelScreenSelection: () => ipcRenderer.invoke('desktop:selection-cancel'),
  onScreenUnderstood: (listener: (value: { captureId: string; summary: string; error?: string }) => void) => {
    const handler = (_event: Electron.IpcRendererEvent, value: { captureId: string; summary: string; error?: string }) => listener(value)
    ipcRenderer.on('desktop:screen-understood', handler)
    return () => ipcRenderer.removeListener('desktop:screen-understood', handler)
  },
  setSecret: (key: string, value: string) => ipcRenderer.invoke('secrets:set', key, value),
  getSecret: (key: string) => ipcRenderer.invoke('secrets:get', key),
  describeSecret: (key: string) => ipcRenderer.invoke('secrets:describe', key),
  deleteSecret: (key: string) => ipcRenderer.invoke('secrets:delete', key),
  getSpeechCapabilities: () => ipcRenderer.invoke('speech:capabilities'),
  recognizeSpeech: (options: { culture?: string; timeoutSeconds?: number }) => ipcRenderer.invoke('speech:recognize', options),
  cancelSpeechRecognition: () => ipcRenderer.invoke('speech:cancel'),
  startRtasr: (culture: string) => ipcRenderer.invoke('speech:rtasr-start', culture),
  sendRtasrAudio: (data: ArrayBuffer) => ipcRenderer.send('speech:rtasr-audio', data),
  stopRtasr: () => ipcRenderer.invoke('speech:rtasr-stop'),
  testRtasr: () => ipcRenderer.invoke('speech:rtasr-test'),
  synthesizeTts: (options: { text: string; culture?: string; voice?: string; rate?: number; pitch?: number; volume?: number }) => ipcRenderer.invoke('speech:tts-synthesize', options),
  assessSpeech: (options: { audio: string; text: string; culture?: string }) => ipcRenderer.invoke('speech:ise-assess', options),
  onRtasrTranscript: (listener: (value: { text: string; final: boolean; confidence: number }) => void) => {
    const handler = (_event: Electron.IpcRendererEvent, value: { text: string; final: boolean; confidence: number }) => listener(value)
    ipcRenderer.on('speech:transcript', handler)
    return () => ipcRenderer.removeListener('speech:transcript', handler)
  },
})
