import axios, { type AxiosInstance } from 'axios'
import type { BackendConnection } from '@/types/electron'

let connection: BackendConnection = {
  baseUrl: import.meta.env.VITE_API_BASE_URL || 'http://127.0.0.1:8000/api/v1',
  token: import.meta.env.VITE_API_TOKEN || 'development-only-token',
  status: 'starting',
}

export const api: AxiosInstance = axios.create({ timeout: 12_000 })

api.interceptors.request.use((config) => {
  config.baseURL = connection.baseUrl
  config.headers['x-session-token'] = connection.token
  config.headers['x-correlation-id'] = crypto.randomUUID()
  return config
})

export function setBackendConnection(value: BackendConnection): void {
  connection = value
}

export function getBackendConnection(): BackendConnection {
  return { ...connection }
}

