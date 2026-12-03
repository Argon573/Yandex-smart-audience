import { RangeScale } from '@/components/classroom/RangeScale'
import { deviceLabel, formatDeviceState } from '@/lib/device-display'
import { deviceScale } from '@/lib/device-scale'
import type { DevicePayload, ZonePayload } from '@/types/api'

interface PlanTabProps {
  zones: ZonePayload[]
}

function zoneDevices(zones: ZonePayload[], zoneId: string): DevicePayload[] {
  return zones.find((z) => z.id === zoneId)?.devices ?? []
}

function Chip({ device }: { device?: DevicePayload }) {
  if (!device) return null
  const scale = deviceScale(device)
  return (
    <div className="rounded-xl bg-white/90 px-2.5 py-1.5 text-xs shadow-sm md:text-sm">
      <p className="font-semibold">{deviceLabel(device)}</p>
      <p className="text-app-muted">{formatDeviceState(device.state, device.status)}</p>
      {scale ? (
        <RangeScale
          compact
          kind={scale.kind}
          label={scale.label}
          value={scale.value}
          unit={scale.unit}
          min={scale.min}
          max={scale.max}
        />
      ) : null}
    </div>
  )
}

export function PlanTab({ zones }: PlanTabProps) {
  const z1 = zoneDevices(zones, 'Z1')
  const z2 = zoneDevices(zones, 'Z2')
  const z3 = zoneDevices(zones, 'Z3')
  const byId = Object.fromEntries([...z1, ...z2, ...z3].map((d) => [d.id, d]))

  return (
    <div className="space-y-3">
      <h2 className="text-xl font-bold md:text-2xl">План аудитории</h2>
      <p className="text-sm text-app-muted">3 световые зоны и ключевые устройства</p>

      <div className="overflow-hidden rounded-3xl border border-app-border bg-white shadow-sm lg:grid lg:grid-cols-3">
        <div className="space-y-2 bg-app-purple-soft p-3 md:p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-app-purple">
            Преподавательская · Z1
          </p>
          <div className="grid grid-cols-2 gap-2">
            <Chip device={byId.D01} />
            <Chip device={byId.D02} />
            <Chip device={byId.D03} />
            <Chip device={byId.D04} />
          </div>
        </div>

        <div className="space-y-2 bg-emerald-50 p-3 md:p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
            Студенческая · Z2
          </p>
          <div className="grid grid-cols-2 gap-2">
            <Chip device={byId.D05} />
            <Chip device={byId.D06} />
            <Chip device={byId.D07} />
            <Chip device={byId.D08} />
          </div>
        </div>

        <div className="space-y-2 bg-sky-50 p-3 md:p-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-sky-700">
            Сервисная · Z3
          </p>
          <div className="grid grid-cols-2 gap-2">
            <Chip device={byId.D11} />
            <Chip device={byId.D12} />
          </div>
        </div>
      </div>
    </div>
  )
}
