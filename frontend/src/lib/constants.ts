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

