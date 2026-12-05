import { CLASSROOM_ID } from '@/lib/constants'

export interface ClassroomPlace {
  id: string
  code: string
  title: string
  online: boolean
}

const EXTRA_KEY = 'smart-classroom-extra-places'
const FAV_KEY = 'smart-classroom-favorites'

export const BUILTIN_PLACES: ClassroomPlace[] = [
  { id: CLASSROOM_ID, code: 'I 206', title: 'Аудитория I 206', online: true },
  { id: 'demo-j308', code: 'J 308', title: 'Аудитория J 308', online: false },
  { id: 'demo-k104', code: 'K 104', title: 'Аудитория K 104', online: false },
]

interface CatalogState {
  extras: ClassroomPlace[]
  favorites: string[]
}

function readExtras(): ClassroomPlace[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(EXTRA_KEY) || '[]') as ClassroomPlace[]
    if (!Array.isArray(parsed)) return []
    return parsed.filter((place) => place?.id && place.code && !BUILTIN_PLACES.some((item) => item.id === place.id))
  } catch {
    return []
  }
}

function readFavorites(): string[] {
  const raw = localStorage.getItem(FAV_KEY)
  if (!raw) return [CLASSROOM_ID]
  try {
    const parsed = JSON.parse(raw) as unknown
    if (!Array.isArray(parsed)) return [CLASSROOM_ID]
    return parsed.filter((item): item is string => typeof item === 'string')
  } catch {
    return [CLASSROOM_ID]
  }
}

let catalogState: CatalogState = {
  extras: readExtras(),
  favorites: readFavorites(),
}

const listeners = new Set<() => void>()

function commit(next: CatalogState): void {
  catalogState = next
  localStorage.setItem(EXTRA_KEY, JSON.stringify(next.extras))
  localStorage.setItem(FAV_KEY, JSON.stringify(next.favorites))
  listeners.forEach((listener) => listener())
}

export function getCatalogState(): CatalogState {
  return catalogState
}

export function subscribeCatalog(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function allPlaces(state: CatalogState = catalogState): ClassroomPlace[] {
  return [...BUILTIN_PLACES, ...state.extras]
}

export function addPlace(code: string, title: string): ClassroomPlace {
  const trimmed = code.trim()
  const id = `extra-${trimmed.toLowerCase().replace(/[^a-z0-9а-яё]+/gi, '-') || 'room'}`
  const place: ClassroomPlace = {
    id,
    code: trimmed,
    title: title.trim() || `Аудитория ${trimmed}`,
    online: false,
  }
  commit({
    ...catalogState,
    extras: [...catalogState.extras.filter((item) => item.id !== id && item.code !== trimmed), place],
  })
  return place
}

export function toggleFavorite(id: string): void {
  const favorites = catalogState.favorites.includes(id)
    ? catalogState.favorites.filter((item) => item !== id)
    : [...catalogState.favorites, id]
  commit({ ...catalogState, favorites })
}
