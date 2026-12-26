import { apiRequest } from '@/lib/api-client'
import type {
  AdminUser,
  AdminUserList,
  AuditList,
  ClassroomSummary,
  CreateClassroomBody,
  CreateUserBody,
  CreatedUser,
  PasswordResetResult,
  UpdateUserBody,
} from '@/types/admin'

export function listUsers(limit = 100, offset = 0): Promise<AdminUserList> {
  return apiRequest(`/api/v1/admin/users?limit=${limit}&offset=${offset}`)
}

export function createUser(body: CreateUserBody): Promise<CreatedUser> {
  return apiRequest('/api/v1/admin/users', { method: 'POST', body })
}

export function createClassroom(body: CreateClassroomBody): Promise<ClassroomSummary> {
  return apiRequest('/api/v1/admin/classrooms', { method: 'POST', body })
}

export function updateUser(userId: string, body: UpdateUserBody): Promise<AdminUser> {
  return apiRequest(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {
    method: 'PATCH',
    body,
  })
}

export function resetUserPassword(userId: string): Promise<PasswordResetResult> {
  return apiRequest(`/api/v1/admin/users/${encodeURIComponent(userId)}/password`, {
    method: 'POST',
  })
}

export function deleteUser(userId: string): Promise<void> {
  return apiRequest(`/api/v1/admin/users/${encodeURIComponent(userId)}`, {
    method: 'DELETE',
  })
}

export function listAudit(limit = 50, offset = 0): Promise<AuditList> {
  return apiRequest(`/api/v1/admin/audit?limit=${limit}&offset=${offset}`)
}
