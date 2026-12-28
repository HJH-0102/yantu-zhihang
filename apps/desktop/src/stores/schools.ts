import { ref } from 'vue'
import { defineStore } from 'pinia'
import {
  addFavoriteProgram,
  loadFavoritePrograms,
  recommendSchoolPrograms,
  removeFavoriteProgram,
  setTargetSchool,
} from '@/services/domains/schoolService'

export interface SchoolProgram {
  id: number; school_id: number; school_name: string; province: string; city: string; level: string
  demo_data: boolean; tags: string[]; college: string; region_group?: string; program_code: string; program_name: string
  degree_type: string; study_mode: string
  latest: { year: number; score_line: number; planned_enrollment: number; tuition: number; duration_years: number; interview_weight: number; machine_test_required: boolean; completeness_score: number; exam_subjects: string[]; source_id: number }
  yearly_records: Array<{ year: number; score_line: number; planned_enrollment: number; actual_enrollment: number; recommendation_exemption_count: number; tuition: number; source_id: number }>
  fit_score?: number; risk_score?: number; category?: string; suggested_score?: number
  fit_components?: Record<string, number>; risk_components?: Record<string, number>; advantages?: string[]; risks?: string[]; disclaimer?: string
}

export const useSchoolsStore = defineStore('schools', () => {
  const recommendations = ref<SchoolProgram[]>([])
  const selected = ref<number[]>([])
  const favorites = ref<number[]>([])
  const loading = ref(false)
  const error = ref('')

  async function recommend(filters: Record<string, unknown>): Promise<void> {
    loading.value = true; error.value = ''
    try { recommendations.value = await recommendSchoolPrograms<SchoolProgram>(filters) }
    catch (caught) { error.value = caught instanceof Error ? caught.message : '推荐生成失败' }
    finally { loading.value = false }
  }
  function toggleCompare(id: number): void {
    if (selected.value.includes(id)) selected.value = selected.value.filter((item) => item !== id)
    else if (selected.value.length < 4) selected.value.push(id)
  }
  async function setTarget(id: number): Promise<{ changed_tasks: number }> {
    return setTargetSchool(id)
  }
  async function loadFavorites(): Promise<void> {
    favorites.value = await loadFavoritePrograms()
  }
  async function toggleFavorite(id: number): Promise<void> {
    if (favorites.value.includes(id)) {
      favorites.value = await removeFavoriteProgram(id)
    } else {
      favorites.value = await addFavoriteProgram(id)
    }
  }
  return { recommendations, selected, favorites, loading, error, recommend, toggleCompare, loadFavorites, toggleFavorite, setTarget }
})
