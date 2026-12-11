import { fetchClassroom } from '@/api/classrooms'
import { CLASSROOM_ID } from '@/lib/constants'
import type { RoomPlan } from '@/types/api'

/** @deprecated предпочитайте fetchClassroom(classroomId) */
export function fetchRoomPlan(classroomId = CLASSROOM_ID): Promise<RoomPlan> {
  return fetchClassroom(classroomId)
}

export { fetchClassroom }
