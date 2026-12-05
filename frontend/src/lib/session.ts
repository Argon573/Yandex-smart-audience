export type AppRole = 'teacher' | 'operator' | 'admin'

export interface SessionUser {
  id: string
  email: string
  display_name: string
  role: AppRole | string
}

const USER_KEY = 'smart-classroom-user'

export function storeSessionUser(user: SessionUser, notify = true): void {
  sessionStorage.setItem(USER_KEY, JSON.stringify(user))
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
    return parsed
  } catch {
    return null
  }
}

/** Куда возвращаться в пульт преподавателя. У администратора он на отдельном маршруте. */
export function consolePath(role: string | undefined): string {
  return role === 'admin' ? '/places' : '/'
}

export function roleLabel(role: string | undefined): string {
  if (role === 'admin') return 'Администратор'
  if (role === 'operator') return 'Оператор'
  if (role === 'teacher') return 'Преподаватель'
  return 'Пользователь'
}
