import { apiRequest } from '@/lib/api-client'
import type { ClassroomList } from '@/types/admin'
import type { RoomPlan } from '@/types/api'

export function listClassrooms(limit = 50, offset = 0): Promise<ClassroomList> {
  return apiRequest(`/api/v1/classrooms?limit=${limit}&offset=${offset}`)
}

export function fetchClassroom(classroomId: string): Promise<RoomPlan> {
  return apiRequest(`/api/v1/classrooms/${encodeURIComponent(classroomId)}`)
}
