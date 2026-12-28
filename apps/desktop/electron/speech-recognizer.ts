import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'

export interface SpeechRecognitionResult {
  text: string
  confidence: number
  reason: 'recognized' | 'no_speech'
}

export interface SpeechCapabilities {
  available: boolean
  recognizers: Array<{ culture: string; description: string }>
}

let recognitionProcess: ChildProcessWithoutNullStreams | null = null

function encodedCommand(script: string): string {
  return Buffer.from(script, 'utf16le').toString('base64')
}

function runPowerShell(script: string, timeoutMs: number): Promise<string> {
  return new Promise((resolve, reject) => {
    const child = spawn('powershell.exe', ['-NoProfile', '-NonInteractive', '-EncodedCommand', encodedCommand(script)], {
      windowsHide: true,
    })
    recognitionProcess = child
    const output: Buffer[] = []
    const errors: Buffer[] = []
    const timer = setTimeout(() => {
      child.kill()
      reject(new Error('语音识别等待超时'))
    }, timeoutMs)
    child.stdout.on('data', (chunk: Buffer) => output.push(chunk))
    child.stderr.on('data', (chunk: Buffer) => errors.push(chunk))
    child.once('error', reject)
    child.once('exit', (code) => {
      clearTimeout(timer)
      if (recognitionProcess === child) recognitionProcess = null
      if (code !== 0) {
        reject(new Error(Buffer.concat(errors).toString('utf8').trim() || `语音识别进程退出，代码 ${code ?? 'unknown'}`))
        return
      }
      resolve(Buffer.concat(output).toString('utf8').trim())
    })
  })
}

export async function getSpeechCapabilities(): Promise<SpeechCapabilities> {
  const script = `
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$items = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() | ForEach-Object {
  @{ culture = $_.Culture.Name; description = $_.Description }
}
@{ available = @($items).Count -gt 0; recognizers = @($items) } | ConvertTo-Json -Compress -Depth 4
`
  try {
    return JSON.parse(await runPowerShell(script, 8_000)) as SpeechCapabilities
  } catch {
    return { available: false, recognizers: [] }
  }
}

export async function recognizeSpeech(options: { culture?: string; timeoutSeconds?: number }): Promise<SpeechRecognitionResult> {
  if (recognitionProcess) throw new Error('麦克风正在识别中')
  const culture = options.culture === 'en-US' ? 'en-US' : 'zh-CN'
  const timeoutSeconds = Math.max(3, Math.min(60, Number(options.timeoutSeconds) || 20))
  const script = `
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Speech
$culture = [Globalization.CultureInfo]::GetCultureInfo('${culture}')
$recognizer = [System.Speech.Recognition.SpeechRecognitionEngine]::new($culture)
try {
  $recognizer.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
  $recognizer.SetInputToDefaultAudioDevice()
  $value = $recognizer.Recognize([TimeSpan]::FromSeconds(${timeoutSeconds}))
  if ($null -eq $value) {
    @{ text = ''; confidence = 0; reason = 'no_speech' } | ConvertTo-Json -Compress
  } else {
    @{ text = $value.Text; confidence = $value.Confidence; reason = 'recognized' } | ConvertTo-Json -Compress
  }
} finally {
  $recognizer.Dispose()
}
`
  return JSON.parse(await runPowerShell(script, (timeoutSeconds + 5) * 1000)) as SpeechRecognitionResult
}

export function cancelSpeechRecognition(): void {
  if (recognitionProcess && !recognitionProcess.killed) recognitionProcess.kill()
  recognitionProcess = null
}
