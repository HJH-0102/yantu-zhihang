import { computed, ref } from 'vue'
import { defineStore } from 'pinia'
import {
  completeLearningTask,
  loadDashboardData,
  startStudyTimer,
  stopStudyTimer,
  updateExamTarget as saveExamTarget,
} from '@/services/domains/learningService'

export interface DashboardTask {
  id: number
  title: string
  course: string | null
  course_id: number | null
  knowledge_point_id: number | null
  task_type: string
  estimated_minutes: number
  actual_minutes: number
  priority: number
  status: string
  due_at: string | null
}

export interface DashboardData {
  nickname: string
  exam_year: number
  target_major: string
  target_school: string
  target_regions: string[]
  daily_goal_minutes: number
  today_minutes: number
  today_seconds: number
  exam_target: { stage: 'initial' | 'interview'; label: string; date: string; days_remaining: number; custom: boolean }
  exam_defaults: Record<'initial' | 'interview', string>
  active_timer: { session_id: number; task_id: number | null; task_title: string | null; started_at: string; elapsed_seconds: number } | null
  completion_rate: number
  correct_rate: number
  learning_effect: {
    study_minutes_7d: number
    practice_attempts_7d: number
    practice_correct_7d: number
    mastery_average: number
    profile_evidence_count: number
    completed_tasks_7d: number
  }
  tasks: DashboardTask[]
  mastery: Array<{ course_id: number; course: string; mastery: number }>
  study_trend: Array<{ date: string; minutes: number }>
  risks: string[]
  advice: {
    title: string
    summary: string
    knowledge_point_id: number
    knowledge_point_name: string
    mastery_percent: number
    wrong_count: number
    evidence: string[]
    task_title: string
    estimated_minutes: number
  }
}

export const useDashboardStore = defineStore('dashboard', () => {
  const data = ref<DashboardData | null>(null)
  const loading = ref(false)
  const error = ref<{ message: string; id: string } | null>(null)
  const completing = ref<number | null>(null)
  const timerBusy = ref(false)
  const loadedAt = ref(Date.now())
  const doneCount = computed(() => data.value?.tasks.filter((task) => task.status === 'done').length ?? 0)
  const timerChannel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('yantu-study-timer')

  function publishTimerState(): void {
    const active = Boolean(data.value?.active_timer)
    // Resize the native orb immediately in the window that started or stopped
    // the timer; do not make the user wait for the floating window's poll.
    void window.yantu?.setFloatingTimer(active)
    timerChannel?.postMessage({ type: 'timer-state' })
  }

  async function load(): Promise<void> {
    loading.value = true
    error.value = null
    try {
      data.value = await loadDashboardData<DashboardData>()
      loadedAt.value = Date.now()
    } catch (caught) {
      error.value = {
        message: caught instanceof Error ? caught.message : '总览数据加载失败',
        id: crypto.randomUUID(),
      }
    } finally {
      loading.value = false
    }
  }

  async function completeTask(taskId: number): Promise<void> {
    completing.value = taskId
    error.value = null
    try {
      await completeLearningTask(taskId)
      await load()
    } catch (caught) {
      error.value = {
        message: caught instanceof Error ? caught.message : '任务完成状态保存失败',
        id: crypto.randomUUID(),
      }
    } finally {
      completing.value = null
    }
  }

  async function startTimer(taskId: number | null = null): Promise<void> {
    timerBusy.value = true
    try {
      await startStudyTimer(taskId)
      await load()
      publishTimerState()
    } finally {
      timerBusy.value = false
    }
  }

  async function stopTimer(): Promise<void> {
    timerBusy.value = true
    try {
      await stopStudyTimer()
      await load()
      publishTimerState()
    } finally {
      timerBusy.value = false
    }
  }

  timerChannel?.addEventListener('message', (event: MessageEvent<{ type?: string }>) => {
    if (event.data?.type === 'timer-state') void load()
  })

  async function updateExamTarget(payload: { exam_year: number; stage: string; date: string }): Promise<void> {
    await saveExamTarget(payload)
    await load()
  }

  return { data, loading, error, completing, timerBusy, loadedAt, doneCount, load, completeTask, startTimer, stopTimer, updateExamTarget }
})
