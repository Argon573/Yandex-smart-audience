import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'

import {
  createClassroom,
  createUser,
  deleteUser,
  listAudit,
  listUsers,
  resetUserPassword,
  updateUser,
} from '@/api/admin'
import type { CreateClassroomBody, CreateUserBody, UpdateUserBody } from '@/types/admin'

export function useAdminUsers() {
  return useQuery({
    queryKey: ['admin-users'],
    queryFn: () => listUsers(100, 0),
  })
}

export function useAdminAudit() {
  return useQuery({
    queryKey: ['admin-audit'],
    queryFn: () => listAudit(40, 0),
  })
}

export function useCreateUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: CreateUserBody) => createUser(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      void queryClient.invalidateQueries({ queryKey: ['admin-audit'] })
    },
  })
}

export function useCreateClassroom() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (body: CreateClassroomBody) => createClassroom(body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['classrooms'] })
      void queryClient.invalidateQueries({ queryKey: ['admin-audit'] })
    },
  })
}

export function useUpdateUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: ({ userId, body }: { userId: string; body: UpdateUserBody }) =>
      updateUser(userId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      void queryClient.invalidateQueries({ queryKey: ['admin-audit'] })
    },
  })
}

export function useDeleteUser() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (userId: string) => deleteUser(userId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin-users'] })
      void queryClient.invalidateQueries({ queryKey: ['admin-audit'] })
    },
  })
}

export function useResetPassword() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (userId: string) => resetUserPassword(userId),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ['admin-audit'] })
    },
  })
}
