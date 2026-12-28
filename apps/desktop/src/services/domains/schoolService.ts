import { api } from "@/services/api";

export async function recommendSchoolPrograms<T>(filters: Record<string, unknown>): Promise<T[]> {
  return (await api.post<{ items: T[] }>("/school-recommendation", filters)).data.items;
}

export async function setTargetSchool(programId: number): Promise<{ changed_tasks: number }> {
  return (await api.post<{ plan_impact: { changed_tasks: number } }>("/target-school", {
    program_id: programId,
  })).data.plan_impact;
}

export async function loadFavoritePrograms(): Promise<number[]> {
  return (await api.get<{ program_ids: number[] }>("/school-favorites")).data.program_ids;
}

export async function addFavoriteProgram(programId: number): Promise<number[]> {
  return (await api.post<{ program_ids: number[] }>(`/school-favorites/${programId}`)).data.program_ids;
}

export async function removeFavoriteProgram(programId: number): Promise<number[]> {
  return (await api.delete<{ program_ids: number[] }>(`/school-favorites/${programId}`)).data.program_ids;
}
