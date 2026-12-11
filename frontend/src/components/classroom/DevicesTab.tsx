import {
  AirVent,
  Blinds,
  Lightbulb,
  Monitor,
  Pencil,
  Projector,
  Volume2,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import { deviceLabel, formatDeviceState } from '@/lib/device-display'
import type { DevicePayload } from '@/types/api'

const DEVICE_ICONS: Record<string, LucideIcon> = {
  D01: Lightbulb,
  D02: Projector,
  D03: Monitor,
  D04: Volume2,
  D05: Lightbulb,
  D06: Lightbulb,
  D07: Blinds,
  D08: AirVent,
}

interface DevicesTabProps {
  devices: DevicePayload[]
  onEdit: (deviceId: string) => void
}

export function DevicesTab({ devices, onEdit }: DevicesTabProps) {
  const controllable = devices.filter((device) => device.managability === 'controllable')

  return (
    <div className="space-y-2">
      <h2 className="text-xl font-bold md:text-2xl">Устройства</h2>
      <p className="mb-3 text-sm text-app-muted">Ручная настройка без запуска режима</p>

      <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
        {controllable.map((device) => {
          const Icon = DEVICE_ICONS[device.id] ?? Lightbulb
          return (
            <div key={device.id} className="flex items-center gap-3 rounded-3xl bg-white px-4 py-3.5 shadow-sm">
              <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-app-bg text-app-muted">
                <Icon className="h-5 w-5" />
              </div>
              <div className="min-w-0 flex-1">
                <p className="font-semibold">{deviceLabel(device)}</p>
                <p className="truncate text-sm text-app-muted">
                  {formatDeviceState(device.state, device.status)}
                </p>
              </div>
              <button
                type="button"
                aria-label={`Изменить ${deviceLabel(device)}`}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-app-purple-soft text-app-purple disabled:opacity-40"
                onClick={() => onEdit(device.id)}
                disabled={device.status === 'unavailable'}
              >
                <Pencil className="h-4 w-4" />
              </button>
            </div>
          )
        })}
      </div>
    </div>
  )
}
