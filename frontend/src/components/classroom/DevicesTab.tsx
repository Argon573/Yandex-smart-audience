import { Pencil } from 'lucide-react'

import { RangeScale } from '@/components/classroom/RangeScale'
import { deviceLabel, formatDeviceState } from '@/lib/device-display'
import { deviceScale, powerTint } from '@/lib/device-scale'
import type { DevicePayload } from '@/types/api'

interface DevicesTabProps {
  devices: DevicePayload[]
  onEdit: (deviceId: string) => void
}

export function DevicesTab({ devices, onEdit }: DevicesTabProps) {
  const controllable = devices.filter((d) => d.managability === 'controllable')

  return (
    <div className="space-y-2">
      <h2 className="text-xl font-bold md:text-2xl">Устройства</h2>
      <p className="mb-3 text-sm text-app-muted">Ручная настройка без запуска режима</p>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {controllable.map((device) => {
          const scale = deviceScale(device)
          const powered = device.state.on !== false && device.status !== 'off'
          return (
            <div
              key={device.id}
              className="rounded-3xl bg-white px-4 py-3.5 shadow-sm"
              style={{ boxShadow: `inset 4px 0 0 ${powerTint(powered)}` }}
            >
              <div className="flex items-center gap-3">
                <div className="min-w-0 flex-1">
                  <p className="font-semibold">{deviceLabel(device)}</p>
                  <p className="text-sm text-app-muted">
                    {formatDeviceState(device.state, device.status)}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label={`Изменить ${deviceLabel(device)}`}
                  className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-app-bg text-app-muted hover:bg-app-purple-soft hover:text-app-purple"
                  onClick={() => onEdit(device.id)}
                  disabled={device.status === 'unavailable'}
                >
                  <Pencil className="h-4 w-4" />
                </button>
              </div>
              {scale ? (
                <RangeScale compact kind={scale.kind} label={scale.label} value={scale.value} unit={scale.unit} min={scale.min} max={scale.max} />
              ) : null}
            </div>
          )
        })}
      </div>
    </div>
  )
}
