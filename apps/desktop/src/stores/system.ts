import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import { api, getBackendConnection, setBackendConnection } from '@/services/api'
import type { BackendConnection } from '@/types/electron'

interface Health {
  status: string
  version: string
  database: string
  runtime: 'local_client'
  timestamp: string
}

interface SystemStatus {
  backend: string
  database: string
  ai_provider: string
  index: string
  data_dir: string
  demo_user: string
}

export const useSystemStore = defineStore('system', () => {
  const phase = ref('正在连接本地服务')
  const progress = ref(15)
  const connection = ref<BackendConnection>(getBackendConnection())
  const health = ref<Health | null>(null)
  const status = ref<SystemStatus | null>(null)
  const error = ref<string | null>(null)
  const ready = computed(() => health.value?.status === 'ok')

  async function initialize(): Promise<void> {
    error.value = null
    try {
      phase.value = '正在启动本地后端'
      progress.value = 30
      if (window.yantu) {
        connection.value = await window.yantu.getBackendInfo()
        if (connection.value.status === 'starting') {
          for (let attempt = 0; attempt < 60 && connection.value.status === 'starting'; attempt += 1) {
            await new Promise((resolve) => setTimeout(resolve, 250))
            connection.value = await window.yantu.getBackendInfo()
          }
        }
        if (connection.value.status !== 'ready') connection.value = await window.yantu.restartBackend()
        setBackendConnection(connection.value)
      }
      phase.value = '正在检查本地数据库与学习数据'
      progress.value = 65
      health.value = (await api.get<Health>('/health')).data
      status.value = (await api.get<SystemStatus>('/system/status')).data
      phase.value = '工作台已就绪'
      progress.value = 100
    } catch (caught) {
      error.value = caught instanceof Error ? caught.message : '本地服务初始化失败'
      phase.value = '启动失败'
    }
  }

  return { phase, progress, connection, health, status, error, ready, initialize }
})
