export type PanelRole = 'teacher' | 'operator' | 'admin'

export interface AdminUser {
  id: string
  email: string
  display_name: string
  panel_role: PanelRole
  yandex_enabled: boolean
  active: boolean
  classroom_ids: string[]
  created_at: string | null
}

export interface AdminUserList {
  items: AdminUser[]
  total: number
  limit: number
  offset: number
}

export interface CreateUserBody {
  email: string
  display_name: string
  panel_role: PanelRole
  yandex_enabled?: boolean
  classroom_ids: string[]
}

export interface UpdateUserBody {
  display_name?: string
  panel_role?: PanelRole
  yandex_enabled?: boolean
  active?: boolean
  classroom_ids?: string[]
}

export interface CreatedUser extends AdminUser {
  temporary_password: string
}

export interface PasswordResetResult {
  id: string
  temporary_password: string
}

export interface AuditEvent {
  id: string
  occurred_at: string
  actor_type: string
  actor_id: string
  actor_name: string
  actor_role: string
  action: string
  target_type: string
  target_id: string
  outcome: 'success' | 'failure' | string
  http_method: string
  path: string
  status_code: number | null
  request_id: string | null
  client_ip: string | null
  duration_ms: number | null
  details: Record<string, unknown> | null
}

export interface AuditList {
  items: AuditEvent[]
  total: number
  limit: number
  offset: number
}

export interface ClassroomSummary {
  id: string
  name: string
  state_version: number
}

export interface CreateClassroomBody {
  name: string
}

export interface ClassroomList {
  items: ClassroomSummary[]
  total: number
  limit: number
  offset: number
}
