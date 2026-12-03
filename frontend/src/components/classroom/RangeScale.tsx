import { SCALE_GRADIENT, scalePercent, type ScaleKind } from '@/lib/device-scale'

interface RangeScaleProps {
  kind: ScaleKind
  label: string
  value: number
  unit: string
  min: number
  max: number
  step?: number
  onChange?: (value: number) => void
  compact?: boolean
}

export function RangeScale({
  kind,
  label,
  value,
  unit,
  min,
  max,
  step = 1,
  onChange,
  compact = false,
}: RangeScaleProps) {
  const percent = scalePercent(value, min, max)
  const interactive = Boolean(onChange)

  return (
    <div className={compact ? 'mt-2' : 'rounded-2xl bg-app-bg px-3 py-3'}>
      <div className="mb-2 flex items-center justify-between gap-3 text-sm">
        <span className="text-app-muted">{label}</span>
        <span className={compact ? 'font-semibold' : 'text-xl font-bold'}>
          {value}
          {unit}
        </span>
      </div>

      <div className="relative h-8">
        <div
          className="absolute inset-x-0 top-1/2 h-3 -translate-y-1/2 rounded-full shadow-inner"
          style={{ background: SCALE_GRADIENT[kind] }}
          aria-hidden
        />
        <div
          className="pointer-events-none absolute top-1/2 h-6 w-6 -translate-y-1/2 rounded-full border-2 border-white bg-white shadow-md"
          style={{ left: `calc(${percent}% - 12px)` }}
          aria-hidden
        />
        {interactive ? (
          <input
            type="range"
            min={min}
            max={max}
            step={step}
            value={value}
            aria-label={label}
            onChange={(event) => onChange?.(Number(event.target.value))}
            className="absolute inset-0 h-full w-full cursor-pointer opacity-0"
          />
        ) : null}
      </div>

      {!compact && interactive ? (
        <div className="mt-2 flex justify-between text-[11px] text-app-muted">
          <span>
            {kind === 'temperature' ? 'холоднее' : 'меньше'}
          </span>
          <span>
            {kind === 'temperature' ? 'теплее' : 'больше'}
          </span>
        </div>
      ) : null}
    </div>
  )
}
