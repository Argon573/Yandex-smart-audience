import { formatRelativeSeconds } from '@/lib/utils'
import { useTelemetryStore } from '@/stores/telemetry-store'
import type { DevicePayload, ZonePayload } from '@/types/api'

interface PlanTabProps {
  zones: ZonePayload[]
}

function devicesById(zones: ZonePayload[]): Record<string, DevicePayload> {
  return Object.fromEntries(zones.flatMap((zone) => zone.devices).map((device) => [device.id, device]))
}

function lightText(device?: DevicePayload): string {
  if (!device || device.status === 'unavailable') return 'нет связи'
  if (device.state.on === false || device.status === 'off') return 'выкл'
  if (typeof device.state.brightness === 'number') return `${device.state.brightness}%`
  return 'вкл'
}

function blindsText(device?: DevicePayload): string {
  if (!device || device.status === 'unavailable') return 'нет связи'
  if (typeof device.state.open === 'number') return `${device.state.open}%`
  return '—'
}

function climateText(device?: DevicePayload): string {
  if (!device || device.status === 'unavailable') return 'нет связи'
  if (device.state.on === false || device.status === 'off') return 'выкл'
  if (typeof device.state.temperature === 'number') return `${device.state.temperature}°C`
  return '—'
}

function boardText(board?: DevicePayload, screen?: DevicePayload): string {
  const boardOn = board && board.state.on !== false && board.status !== 'off'
  const screenOpen = typeof screen?.state.open === 'number' ? screen.state.open > 0 : false
  if (boardOn && screenOpen) return 'Доска и экран'
  if (screenOpen) return 'Экран'
  if (boardOn) return 'Доска'
  return 'Доска / экран'
}

export function PlanTab({ zones }: PlanTabProps) {
  const nowTick = useTelemetryStore((state) => state.nowTick)
  const device = devicesById(zones)
  const allDevices = zones.flatMap((zone) => zone.devices)
  const sensors = allDevices.filter((item) => item.managability === 'readonly')
  const latestUpdatedAt = allDevices
    .map((item) => item.updated_at)
    .filter(Boolean)
    .sort()
    .at(-1)
  const freshness = formatRelativeSeconds(latestUpdatedAt, nowTick)
  const mainLight = lightText(device.D05)
  const rearLight = lightText(device.D06)
  const blinds = blindsText(device.D07)
  const climate = climateText(device.D08)
  const board = boardText(device.D01, device.D03)

  return (
    <div className="space-y-3">
      <div>
        <h2 className="text-xl font-bold md:text-2xl">План аудитории</h2>
        <p className="mt-1 text-sm text-app-muted">Схема комнаты и текущие настройки по зонам</p>
        <p className="mt-1 text-xs text-app-muted">
          Зон: {zones.length} · устройств: {allDevices.length} · датчиков: {sensors.length} · {freshness.label}
        </p>
      </div>

      <div className="mx-auto w-full max-w-xl overflow-hidden rounded-[28px] bg-white p-3 shadow-sm md:p-4">
        <div className="relative overflow-hidden rounded-[22px] border border-app-border bg-[#f7f7f8]">
          {/* Окно / жалюзи слева */}
          <div className="absolute inset-y-3 left-0 z-10 flex w-9 flex-col items-center justify-center gap-1 rounded-r-2xl bg-[#dbeafe] px-1 text-center md:w-11">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-sky-800 md:text-[11px]">
              Окно
            </span>
            <span className="text-[11px] font-bold leading-tight text-sky-900 md:text-xs">
              {blinds}
            </span>
          </div>

          <div className="ml-8 space-y-2 p-2 md:ml-10 md:space-y-3 md:p-3">
            {/* Зона преподавателя */}
            <section className="relative rounded-2xl bg-[#2f1f57] px-3 py-4 text-white md:px-4 md:py-5">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-white/70">
                Зона преподавателя
              </p>
              <div className="mt-3 flex items-end justify-between gap-3">
                <div className="h-3 flex-1 rounded-full bg-white/20" />
                <div className="h-10 w-16 rounded-md bg-white/25 shadow-inner md:w-20" />
                <div className="h-3 flex-1 rounded-full bg-white/20" />
              </div>
              <p className="mt-3 text-sm font-semibold">{board}</p>
              <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-xs text-white/75">
                <span>Проектор · {device.D02?.state.on === false ? 'выкл' : 'вкл'}</span>
                <span>
                  Звук ·{' '}
                  {typeof device.D04?.state.volume === 'number' && device.D04.state.on !== false
                    ? device.D04.state.volume
                    : 'выкл'}
                </span>
              </div>
            </section>

            {/* Основная зона со «столами» */}
            <section className="relative rounded-2xl bg-[#ede9fe] px-3 py-4 md:px-4 md:py-5">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-app-purple">
                Основная зона
              </p>
              <div className="mt-3 grid grid-cols-3 gap-2">
                {Array.from({ length: 6 }).map((_, index) => (
                  <div
                    key={index}
                    className="h-7 rounded-lg border border-violet-200/80 bg-white/70 md:h-9"
                  />
                ))}
              </div>
              <Chip className="absolute bottom-3 right-3" label={`Свет · ${mainLight}`} />
            </section>

            {/* Фоновая зона */}
            <section className="relative rounded-2xl bg-[#ecfdf5] px-3 py-4 md:px-4 md:py-5">
              <p className="text-[11px] font-semibold uppercase tracking-wide text-emerald-700">
                Фоновая зона
              </p>
              <div className="mt-3 grid grid-cols-3 gap-2">
                {Array.from({ length: 3 }).map((_, index) => (
                  <div
                    key={index}
                    className="h-7 rounded-lg border border-emerald-200/80 bg-white/70 md:h-9"
                  />
                ))}
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <Chip label={`Свет · ${rearLight}`} />
                <Chip label={`Климат · ${climate}`} />
              </div>
            </section>
          </div>

          {/* Дверь снизу */}
          <div className="mx-auto mb-2 flex w-24 flex-col items-center rounded-b-xl border border-t-0 border-app-border bg-white py-1.5">
            <span className="text-[10px] font-semibold uppercase tracking-wide text-app-muted">Дверь</span>
          </div>
        </div>

        <p className="mt-3 text-center text-xs text-app-muted">
          Нажмите «Открыть список устройств», чтобы поменять свет, жалюзи или климат.
        </p>
      </div>
    </div>
  )
}

function Chip({ label, className = '' }: { label: string; className?: string }) {
  return (
    <span
      className={`inline-flex rounded-full bg-white px-2.5 py-1 text-xs font-semibold text-app-text shadow-sm ${className}`}
    >
      {label}
    </span>
  )
}
