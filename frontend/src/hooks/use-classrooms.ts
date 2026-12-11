import { useQuery } from '@tanstack/react-query'

import { listClassrooms } from '@/api/classrooms'

export function useClassrooms() {
  return useQuery({
    queryKey: ['classrooms'],
    queryFn: () => listClassrooms(50, 0),
  })
}
