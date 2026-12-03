import {
  BookOpen,
  Coffee,
  MonitorPlay,
  Power,
  Sunrise,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import { MODE_META } from '@/lib/constants'
import { cn } from '@/lib/utils'
import type { ModeSummary } from '@/types/api'

const ICONS: Record<string, LucideIcon> = {
  sunrise: Sunrise,
  book: BookOpen,
  presentation: MonitorPlay,
  coffee: Coffee,
  power: Power,
}

interface ModesTabProps {
  modes?: ModeSummary[]
  selectedModeId: string | null
  onSelect: (modeId: string) => void
  compact?: boolean
}

export function ModesTab({ modes, selectedModeId, onSelect, compact }: ModesTabProps) {
  return (
    <div className="space-y-2">
      {!compact ? (
        <>
          <h2 className="text-xl font-bold md:text-2xl">Готовим занятие</h2>
          <p className="mb-3 text-sm text-app-muted">Выберите режим аудитории</p>
        </>
      ) : (
        <h2 className="mb-3 text-lg font-bold">Режимы</h2>
      )}

      <div className={cn(compact ? 'space-y-2' : 'grid gap-2 sm:grid-cols-2 xl:grid-cols-1')}>
        {(modes ?? []).map((mode) => {
          const meta = MODE_META[mode.id]
          const Icon = ICONS[meta?.icon ?? 'book'] ?? BookOpen
          const active = selectedModeId === mode.id

          return (
            <button
              key={mode.id}
              type="button"
              disabled={!mode.enabled}
              onClick={() => onSelect(mode.id)}
              className={cn(
                'flex w-full items-center gap-3 rounded-3xl bg-white px-4 py-3.5 text-left shadow-sm transition hover:shadow-md',
                active && 'bg-app-purple-soft ring-2 ring-app-purple/25',
                !mode.enabled && 'opacity-50',
              )}
            >
              <div
                className={cn(
                  'flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl',
                  active ? 'bg-white text-app-purple' : 'bg-app-bg text-app-muted',
                )}
              >
                <Icon className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{mode.title}</p>
                <p className="truncate text-sm text-app-muted">
                  {meta?.hint || mode.description}
                </p>
              </div>
            </button>
          )
        })}
      </div>
    </div>
  )
}
