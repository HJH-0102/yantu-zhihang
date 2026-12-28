export interface BackendConnection {
  baseUrl: string
  token: string
  status: 'starting' | 'ready' | 'failed' | 'stopped'
  detail?: string
}

declare global {
  interface Window {
    yantu?: {
      getBackendInfo: () => Promise<BackendConnection>
      restartBackend: () => Promise<BackendConnection>
      restoreDemoData: () => Promise<BackendConnection>
      selectFiles: () => Promise<string[]>
      openExternal: (url: string) => Promise<void>
      getAppInfo: () => Promise<{ version: string; packaged: boolean }>
      getLoginItem: () => Promise<{ openAtLogin: boolean }>
      setLoginItem: (enabled: boolean) => Promise<{ openAtLogin: boolean }>
      showMainWindow: () => Promise<void>
      showAssistantPage: () => Promise<void>
      openFloatingAssistant: () => Promise<void>
      hideFloatingAssistant: () => Promise<void>
      getFloatingPosition: () => Promise<{ x: number; y: number } | null>
      moveFloating: (position: { x: number; y: number }) => Promise<void>
      moveFloatingBy: (offset: { x: number; y: number }) => Promise<void>
      setFloatingTimer: (active: boolean) => Promise<void>
      getFloatingTimerState: () => Promise<{ active: boolean }>
      onFloatingTimerState: (listener: (value: { active: boolean }) => void) => () => void
      onAssistantOpened: (listener: () => void) => () => void
      minimizeWindow: () => Promise<void>
      toggleMaximizeWindow: () => Promise<boolean>
      closeWindow: () => Promise<void>
      selectScreen: () => Promise<{ captureId: string; preview: string; summary: string }>
      getScreenContext: (captureId: string, retry?: boolean) => Promise<{ summary: string }>
      discardScreenContext: (captureId: string) => Promise<boolean>
      getScreenSelectionFrame: () => Promise<{ preview: string }>
      completeScreenSelection: (rect: { x: number; y: number; width: number; height: number }) => Promise<void>
      cancelScreenSelection: () => Promise<void>
      onScreenUnderstood: (listener: (value: { captureId: string; summary: string; error?: string }) => void) => () => void
      setSecret: (key: string, value: string) => Promise<{ stored: boolean; masked: string }>
      getSecret: (key: string) => Promise<string>
      describeSecret: (key: string) => Promise<{ configured: boolean; masked: string }>
      deleteSecret: (key: string) => Promise<{ deleted: boolean }>
      getSpeechCapabilities: () => Promise<{
        available: boolean
        recognizers: Array<{ culture: string; description: string }>
      }>
      recognizeSpeech: (options: { culture?: string; timeoutSeconds?: number }) => Promise<{
        text: string
        confidence: number
        reason: 'recognized' | 'no_speech'
      }>
      cancelSpeechRecognition: () => Promise<void>
      startRtasr: (culture: string) => Promise<{ started: boolean }>
      sendRtasrAudio: (data: ArrayBuffer) => void
      stopRtasr: () => Promise<{ text: string; confidence: number; reason: 'recognized' | 'no_speech' }>
      testRtasr: () => Promise<{ started: boolean; provider: string }>
      synthesizeTts: (options: { text: string; culture?: string; voice?: string; rate?: number; pitch?: number; volume?: number }) => Promise<{ audio: string; sampleRate: number; encoding?: 'pcm_s16le' | 'mp3' }>
      assessSpeech: (options: { audio: string; text: string; culture?: string }) => Promise<Record<string, unknown>>
      onRtasrTranscript: (listener: (value: { text: string; final: boolean; confidence: number }) => void) => () => void
    }
  }
}

export {}
