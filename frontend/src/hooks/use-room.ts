import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'

import { fetchClassroom } from '@/api/classrooms'
import { ROOM_POLL_INTERVAL_MS } from '@/lib/constants'
import { useTelemetryStore } from '@/stores/telemetry-store'

export function useRoomPlan(classroomId: string | undefined) {
  const markFetched = useTelemetryStore((s) => s.markFetched)

  const query = useQuery({
    queryKey: ['room', classroomId],
    queryFn: () => fetchClassroom(classroomId!),
    enabled: Boolean(classroomId),
    refetchInterval: ROOM_POLL_INTERVAL_MS,
  })

  useEffect(() => {
    if (query.dataUpdatedAt) {
      markFetched(query.dataUpdatedAt)
    }
  }, [query.dataUpdatedAt, markFetched])

  return query
}
