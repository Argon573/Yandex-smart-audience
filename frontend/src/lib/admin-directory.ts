export type DirectoryRole = 'teacher' | 'operator' | 'admin'

export interface DirectoryUser {
  id: string
  email: string
  display_name: string
  role: DirectoryRole
  status: 'active' | 'blocked'
  classroom_ids: string[]
  source: 'server' | 'browser'
}

const KEY = 'smart-classroom-admin-directory'

function read(): DirectoryUser[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) || '[]') as DirectoryUser[]
    if (!Array.isArray(parsed)) return []
    return parsed.filter((user) => user?.email && user.display_name)
  } catch {
    return []
  }
}

let users: DirectoryUser[] = read()
const listeners = new Set<() => void>()

function commit(next: DirectoryUser[]): void {
  users = [...next].sort((a, b) => a.display_name.localeCompare(b.display_name, 'ru'))
  localStorage.setItem(KEY, JSON.stringify(users))
  listeners.forEach((listener) => listener())
}

export function getDirectory(): DirectoryUser[] {
  return users
}

export function subscribeDirectory(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function replaceDirectory(next: DirectoryUser[]): void {
  commit(next)
}

export function upsertDirectoryUser(user: DirectoryUser): void {
  commit([...users.filter((item) => item.email !== user.email), user])
}

export function removeDirectoryUser(email: string): void {
  commit(users.filter((item) => item.email !== email))
}

export function asDirectoryRole(value: string | undefined, fallback: DirectoryRole): DirectoryRole {
  if (value === 'teacher' || value === 'operator' || value === 'admin') return value
  return fallback
}
