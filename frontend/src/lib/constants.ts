export const CLASSROOM_ID =
  import.meta.env.VITE_CLASSROOM_ID ?? '9f1b6a2e-0000-4000-8000-000000000001'

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? ''

export const TELEMETRY_STALE_SECONDS = 10
export const ROOM_POLL_INTERVAL_MS = 3000
export const RUN_POLL_INTERVAL_MS = 1000

export const MODE_META: Record<
  string,
  { hint: string; icon: 'sunrise' | 'book' | 'presentation' | 'coffee' | 'power' }
> = {
  arrival: { hint: 'Свет и климат', icon: 'sunrise' },
  lecture: { hint: 'Доска и комфортный свет', icon: 'book' },
  hybrid: { hint: 'Проектор, экран и звук', icon: 'presentation' },
  break: { hint: 'Пауза без проекции', icon: 'coffee' },
  finish: { hint: 'Энергосбережение', icon: 'power' },
}

export const LONG_RUNNING_DEVICES: Record<string, { label: string; expectedSec: [number, number] }> =
  {
    D02: { label: 'Прогрев проектора', expectedSec: [20, 30] },
    D03: { label: 'Спуск/подъём экрана', expectedSec: [10, 15] },
  }

/** Демо-аудитории для экрана «Мои места» (активная — из API). */
export const DEMO_PLACES = [
  { id: CLASSROOM_ID, code: 'I 206', title: 'Аудитория I 206', favorite: true },
  { id: 'demo-j308', code: 'J 308', title: 'Аудитория J 308', favorite: false, offline: true },
  { id: 'demo-k104', code: 'K 104', title: 'Аудитория K 104', favorite: false, offline: true },
]
