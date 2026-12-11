export const CLASSROOM_ID =
  import.meta.env.VITE_CLASSROOM_ID ?? '9f1b6a2e-0000-4000-8000-000000000001'

export const SECOND_CLASSROOM_ID = '9f1b6a2e-0000-4000-8000-000000000002'

/** Каталог аудиторий стенда — совпадает с backend/app/classroom_core/catalog.py */
export const CATALOG_CLASSROOMS = [
  { id: CLASSROOM_ID, code: '301', title: 'Аудитория 301' },
  { id: SECOND_CLASSROOM_ID, code: '302', title: 'Аудитория 302' },
] as const

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

export const TELEMETRY_STALE_SECONDS = 10
export const ROOM_POLL_INTERVAL_MS = 3000
export const RUN_POLL_INTERVAL_MS = 1000

export const MODE_META: Record<
  string,
  { hint: string; icon: 'sunrise' | 'book' | 'presentation' | 'coffee' | 'power' }
> = {
  arrival: { hint: 'Свет и климат к началу занятия', icon: 'sunrise' },
  lecture: { hint: 'Доска и комфортное освещение', icon: 'book' },
  hybrid: { hint: 'Проектор, экран и звук', icon: 'presentation' },
  break: { hint: 'Пауза и безопасный свет', icon: 'coffee' },
  finish: { hint: 'Выключить свет и экраны', icon: 'power' },
}

export const LONG_RUNNING_DEVICES: Record<string, { label: string; expectedSec: [number, number] }> =
  {
    D02: { label: 'Прогрев проектора', expectedSec: [20, 30] },
    D03: { label: 'Спуск/подъём экрана', expectedSec: [10, 15] },
  }

export function classroomCode(id: string, name?: string): string {
  const known = CATALOG_CLASSROOMS.find((item) => item.id === id)
  if (known) return known.code
  const match = name?.match(/(\d{3,})/)
  return match?.[1] ?? id.slice(0, 8)
}
