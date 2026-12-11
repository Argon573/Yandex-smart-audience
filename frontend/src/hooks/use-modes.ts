import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import { fetchModes, previewMode } from '@/api/modes'
import { applyMode } from '@/api/runs'
import { createIdempotencyKey } from '@/lib/utils'
import type { RunCreateBody } from '@/types/api'

export function useModes(classroomId: string | undefined) {
  return useQuery({
    queryKey: ['modes', classroomId],
    queryFn: () => fetchModes(classroomId!),
    enabled: Boolean(classroomId),
  })
}

export function usePreviewMode(classroomId: string | undefined) {
  return useMutation({
    mutationFn: (modeId: string) => previewMode(modeId, classroomId!),
  })
}

export function useApplyMode(classroomId: string | undefined) {
  const queryClient = useQueryClient()

  return useMutation({
    mutationFn: (body: RunCreateBody) =>
      applyMode(body, createIdempotencyKey(`mode-${body.mode_id}`), classroomId!),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['room', classroomId] })
      void queryClient.invalidateQueries({ queryKey: ['faults'] })
    },
  })
}
