import { apiRequest } from '@/lib/api-client'
import { ApiError } from '@/types/api'
import {
  asDirectoryRole,
  getDirectory,
  removeDirectoryUser,
  replaceDirectory,
  upsertDirectoryUser,
  type DirectoryRole,
  type DirectoryUser,
} from '@/lib/admin-directory'

interface ServerUser {
  id?: string
  email?: string
  display_name?: string
  role?: string
  status?: string
}

export interface GrantInput {
  email: string
  display_name: string
  role: DirectoryRole
  classroom_ids: string[]
}

/**
 * Серверные /api/v1/admin/users сейчас заглушки: список пустой, POST не принимает
 * тело и возвращает пустой id. Выдача аудиторий живёт в браузере и ограничивает
 * «Мои места», а вызовы API остаются, чтобы заработать, когда бэкенд начнёт хранить записи.
 */
export async function syncUsersFromServer(): Promise<void> {
  const remote = await apiRequest<{ items?: ServerUser[] }>('/api/v1/admin/users?limit=100&offset=0')
  const merged = new Map(getDirectory().map((user) => [user.email, user]))

  for (const item of remote.items ?? []) {
    const email = item.email?.trim().toLowerCase() ?? ''
    const id = item.id?.trim() ?? ''
    if (!email || !id) continue
    const previous = merged.get(email)
    merged.set(email, {
      id,
      email,
      display_name: item.display_name?.trim() || previous?.display_name || email,
      role: asDirectoryRole(item.role, previous?.role ?? 'teacher'),
      status: item.status === 'blocked' ? 'blocked' : 'active',
      classroom_ids: previous?.classroom_ids ?? [],
      source: 'server',
    })
  }

  replaceDirectory([...merged.values()])
}

export async function grantAccess(input: GrantInput): Promise<DirectoryUser> {
  const email = input.email.trim().toLowerCase()
  const existing = getDirectory().find((user) => user.email === email)
  let id = existing && !existing.id.startsWith('local-') ? existing.id : ''
  let source: DirectoryUser['source'] = id ? 'server' : 'browser'

  if (!existing) {
    const created = await apiRequest<ServerUser>('/api/v1/admin/users', {
      method: 'POST',
      body: {
        email,
        display_name: input.display_name,
        role: input.role,
      },
    })
    if (created.id?.trim()) {
      id = created.id.trim()
      source = 'server'
    }
  }

  if (id) {
    const patched = await apiRequest<ServerUser>(`/api/v1/admin/users/${id}/role`, {
      method: 'PATCH',
      body: { role: input.role },
    })
    if (patched.role && patched.role !== input.role) source = 'browser'
  }

  const user: DirectoryUser = {
    id: id || existing?.id || `local-${crypto.randomUUID()}`,
    email,
    display_name: input.display_name.trim(),
    role: input.role,
    status: 'active',
    classroom_ids: input.classroom_ids,
    source: id ? source : 'browser',
  }
  upsertDirectoryUser(user)
  return user
}

export async function revokeAccess(user: DirectoryUser): Promise<void> {
  try {
    await apiRequest<void>(`/api/v1/admin/users/${encodeURIComponent(user.id)}`, { method: 'DELETE' })
  } catch (error) {
    const missing = error instanceof ApiError && (error.status === 404 || user.id.startsWith('local-'))
    if (!missing) throw error
  }
  removeDirectoryUser(user.email)
}
