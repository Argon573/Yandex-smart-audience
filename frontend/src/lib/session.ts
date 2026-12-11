export type AppRole = 'teacher' | 'operator' | 'admin'

export interface SessionUser {
  id: string
  email: string
  display_name: string
  role: AppRole | string
  classroom_ids: string[]
  scopes?: string[]
}

const USER_KEY = 'smart-classroom-user'

export function storeSessionUser(user: SessionUser, notify = true): void {
  sessionStorage.setItem(
    USER_KEY,
    JSON.stringify({
      ...user,
      classroom_ids: Array.isArray(user.classroom_ids) ? user.classroom_ids : [],
    }),
  )
  if (notify) window.dispatchEvent(new Event('smart-classroom-auth-changed'))
}

export function clearSessionUser(): void {
  sessionStorage.removeItem(USER_KEY)
}

export function getSessionUser(): SessionUser | null {
  const raw = sessionStorage.getItem(USER_KEY)
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as SessionUser
    if (!parsed?.email || !parsed.role) return null
    return {
      ...parsed,
      classroom_ids: Array.isArray(parsed.classroom_ids) ? parsed.classroom_ids : [],
    }
  } catch {
    return null
  }
}

/** Куда возвращаться в пульт. У администратора список мест на /places. */
export function consolePath(role: string | undefined): string {
  return role === 'admin' ? '/places' : '/'
}

/** После входа всегда на корень: админ видит доступы, преподаватель — свои аудитории. */
export function loginHomePath(_role?: string): string {
  return '/'
}

export function roleLabel(role: string | undefined): string {
  if (role === 'admin') return 'Администратор'
  if (role === 'operator') return 'Оператор'
  if (role === 'teacher') return 'Преподаватель'
  return 'Пользователь'
}
