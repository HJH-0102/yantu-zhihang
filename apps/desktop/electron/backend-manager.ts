import { app } from 'electron'
import { createServer } from 'node:net'
import { cpSync, existsSync, mkdirSync } from 'node:fs'
import { cp, mkdir, readFile, readdir, rename, rm, stat } from 'node:fs/promises'
import { dirname, join, resolve } from 'node:path'
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { fileURLToPath } from 'node:url'

export interface BackendConnection {
  baseUrl: string
  token: string
  status: 'starting' | 'ready' | 'failed' | 'stopped'
  detail?: string
}

const here = dirname(fileURLToPath(import.meta.url))

async function replaceDirectoryContents(source: string, destination: string): Promise<void> {
  await mkdir(destination, { recursive: true })
  for (const name of await readdir(destination)) {
    await rm(join(destination, name), { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
  }
  for (const name of await readdir(source)) {
    await cp(join(source, name), join(destination, name), { recursive: true, force: true })
  }
}

export class BackendManager {
  private child: ChildProcessWithoutNullStreams | null = null
  private connection: BackendConnection = {
    baseUrl: 'http://127.0.0.1:8000/api/v1',
    token: '',
    status: 'stopped',
  }
  private deepseekApiKey = ''
  private xfyunSparkApiKey = ''
  private backendErrorOutput = ''

  get info(): BackendConnection {
    return { ...this.connection }
  }

  private async freePort(): Promise<number> {
    return await new Promise((resolvePort, reject) => {
      const server = createServer()
      server.unref()
      server.on('error', reject)
      server.listen(0, '127.0.0.1', () => {
        const address = server.address()
        if (!address || typeof address === 'string') return reject(new Error('无法分配端口'))
        server.close(() => resolvePort(address.port))
      })
    })
  }

  async start(options?: { deepseekApiKey?: string; xfyunSparkApiKey?: string }): Promise<BackendConnection> {
    if (options?.deepseekApiKey) this.deepseekApiKey = options.deepseekApiKey
    if (options?.xfyunSparkApiKey) this.xfyunSparkApiKey = options.xfyunSparkApiKey
    if (this.child && this.connection.status === 'ready') return this.info
    const port = await this.freePort()
    const token = randomBytes(32).toString('hex')
    const isDev = !app.isPackaged
    const dataDir = process.env.YANTU_DATA_DIR || join(app.getPath('userData'), 'data')
    const seedData = join(process.resourcesPath, 'seed-data')
    if (app.isPackaged && !existsSync(join(dataDir, 'yantu.db')) && existsSync(join(seedData, 'yantu.db'))) {
      mkdirSync(dataDir, { recursive: true })
      cpSync(seedData, dataDir, { recursive: true, force: false, errorOnExist: false })
    }
    const backendRoot = resolve(here, '../../backend')
    const bundled = join(process.resourcesPath, 'backend', 'yantu-backend.exe')
    const bundledDevelopmentPython = join(backendRoot, '.venv', 'Scripts', 'python.exe')
    const python = process.env.YANTU_PYTHON || (isDev && existsSync(bundledDevelopmentPython) ? bundledDevelopmentPython : 'python')
    const command = isDev ? python : bundled
    const args = isDev
      ? ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)]
      : []
    const pythonRunner = isDev ? python : join(process.resourcesPath, 'backend', 'python-runtime', 'python.exe')

    if (!isDev && !existsSync(bundled)) throw new Error(`找不到后端可执行文件：${bundled}`)
    this.connection = {
      baseUrl: `http://127.0.0.1:${port}/api/v1`,
      token,
      status: 'starting',
    }
    this.backendErrorOutput = ''
    this.child = spawn(command, args, {
      cwd: isDev ? backendRoot : process.resourcesPath,
      windowsHide: true,
      env: {
        ...process.env,
        YANTU_PORT: String(port),
        YANTU_API_TOKEN: token,
        YANTU_DATA_DIR: dataDir,
        YANTU_PYTHON_RUNNER: pythonRunner,
        YANTU_TOOLCHAIN_DIR: process.env.YANTU_TOOLCHAIN_DIR || (isDev
          ? join(backendRoot, 'toolchain', 'bin')
          : join(process.resourcesPath, 'backend', 'toolchain', 'bin')),
        YANTU_DEEPSEEK_API_KEY: this.deepseekApiKey,
        YANTU_DEEPSEEK_MODEL: 'deepseek-chat',
        YANTU_XFYUN_SPARK_API_KEY: this.xfyunSparkApiKey,
      },
    })
    // Retain a small local diagnostic tail so a failed restart can be acted on.
    this.child.stdout.resume()
    this.child.stderr.on('data', (chunk: Buffer) => {
      this.backendErrorOutput = `${this.backendErrorOutput}${chunk.toString()}`.slice(-2_000)
    })
    this.child.stderr.resume()
    this.child.once('exit', (code) => {
      if (this.connection.status !== 'stopped') {
        this.connection.status = 'failed'
        const diagnostic = this.backendErrorOutput.trim()
        this.connection.detail = `后端进程退出，代码 ${code ?? 'unknown'}${diagnostic ? `：${diagnostic}` : ''}`
      }
      this.child = null
    })
    return await this.waitUntilReady()
  }

  private async waitUntilReady(): Promise<BackendConnection> {
    const startedAt = Date.now()
    while (Date.now() - startedAt < 180_000) {
      if (!this.child) throw new Error(this.connection.detail || '后端进程已停止')
      try {
        const response = await fetch(`${this.connection.baseUrl}/health`)
        if (response.ok) {
          this.connection.status = 'ready'
          return this.info
        }
      } catch {
        // Service is still starting.
      }
      await new Promise((resolveWait) => setTimeout(resolveWait, 250))
    }
    await this.stop()
    throw new Error('后端在 180 秒内未完成启动，请查看诊断日志')
  }

  async restart(options?: { deepseekApiKey?: string; xfyunSparkApiKey?: string; xfyunTtiAppId?: string; xfyunTtiApiKey?: string; xfyunTtiApiSecret?: string }): Promise<BackendConnection> {
    await this.stop()
    return await this.start(options)
  }

  async restoreDemoData(options?: { deepseekApiKey?: string; xfyunSparkApiKey?: string }): Promise<BackendConnection> {
    await this.stop()
    const dataDir = process.env.YANTU_DATA_DIR || join(app.getPath('userData'), 'data')
    const seedData = app.isPackaged
      ? join(process.resourcesPath, 'seed-data')
      : resolve(here, '../build/seed-data')
    const seedDatabase = join(seedData, 'yantu.db')
    if (!existsSync(seedDatabase)) throw new Error('演示数据快照不可用，无法恢复。')

    const restoreId = randomBytes(8).toString('hex')
    const stagingDir = `${dataDir}.restore-staging-${restoreId}`
    const rollbackDir = `${dataDir}.restore-rollback-${restoreId}`
    const liveDatabase = join(dataDir, 'yantu.db')
    const lockProbeDatabase = join(dataDir, `.yantu.restore-lock-probe-${restoreId}.db`)
    let backupAvailable = false

    try {
      await mkdir(dirname(dataDir), { recursive: true })
      if (existsSync(liveDatabase)) {
        try {
          await rename(liveDatabase, lockProbeDatabase)
          await rename(lockProbeDatabase, liveDatabase)
        } catch {
          if (existsSync(lockProbeDatabase) && !existsSync(liveDatabase)) {
            await rename(lockProbeDatabase, liveDatabase).catch(() => undefined)
          }
          throw new Error('本地数据库正被另一套后端占用，请关闭重复启动的开发进程后重试。')
        }
      }
      await cp(seedData, stagingDir, { recursive: true, force: true })

      const stagedDatabase = join(stagingDir, 'yantu.db')
      const sqliteHeader = (await readFile(stagedDatabase)).subarray(0, 16).toString('binary')
      if ((await stat(stagedDatabase)).size < 4096 || sqliteHeader !== 'SQLite format 3\u0000') {
        throw new Error('演示数据快照校验失败。')
      }

      if (existsSync(dataDir)) {
        await cp(dataDir, rollbackDir, { recursive: true, force: true })
        backupAvailable = true
      }
      await replaceDirectoryContents(stagingDir, dataDir)

      const connection = await this.start(options)
      await rm(stagingDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
      if (backupAvailable) await rm(rollbackDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
      return connection
    } catch (error) {
      await this.stop().catch(() => undefined)
      if (backupAvailable && existsSync(rollbackDir)) await replaceDirectoryContents(rollbackDir, dataDir)
      await rm(stagingDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })

      // A failed switch can happen before the live directory is moved. In
      // that case the data is still intact, but the backend was stopped at
      // the start of this operation and must be brought back online.
      const restoredOriginal = await this.start(options).then(() => true).catch(() => false)
      if (restoredOriginal && backupAvailable) {
        await rm(rollbackDir, { recursive: true, force: true, maxRetries: 20, retryDelay: 100 })
      }
      const detail = error instanceof Error ? error.message : String(error)
      throw new Error(restoredOriginal
        ? `演示数据恢复失败，原有数据已自动恢复：${detail}`
        : `演示数据恢复失败：${detail}`)
    }
  }

  async stop(): Promise<void> {
    this.connection.status = 'stopped'
    const child = this.child
    this.child = null
    if (!child || child.exitCode !== null) return

    await new Promise<void>((resolveStop) => {
      let settled = false
      const finish = () => {
        if (settled) return
        settled = true
        clearTimeout(timeout)
        resolveStop()
      }
      child.once('exit', finish)
      const timeout = setTimeout(() => {
        if (process.platform !== 'win32' && child.exitCode === null) child.kill('SIGKILL')
        finish()
      }, 5_000)

      if (process.platform === 'win32' && child.pid) {
        const killer = spawn('taskkill', ['/PID', String(child.pid), '/T', '/F'], { windowsHide: true, stdio: 'ignore' })
        killer.once('error', finish)
        killer.once('exit', () => {
          // taskkill /T may return before Node observes the process exit.
          // Wait briefly so SQLite releases its Windows file handles.
          setTimeout(finish, 250)
        })
      } else {
        child.kill('SIGTERM')
      }
    })
  }
}
