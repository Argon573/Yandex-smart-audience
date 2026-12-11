import { RotateCcw, Trash2 } from 'lucide-react'
import { useMemo, useState } from 'react'

import { Button } from '@/components/ui/button'
import { Slider } from '@/components/ui/slider'
import { Spinner } from '@/components/ui/spinner'
import { Switch } from '@/components/ui/switch'
import {
  useFaults,
  useInjectFault,
  useRemoveFault,
  useResetSimulator,
  useSetOccupancy,
} from '@/hooks/use-operator'
import { useRoomPlan } from '@/hooks/use-room'
import { useSessionUser } from '@/hooks/use-session'
import { CLASSROOM_ID } from '@/lib/constants'
import { deviceLabel } from '@/lib/device-display'
import type { FaultKind } from '@/types/api'

export function OperatorPanel() {
  const session = useSessionUser()
  const classroomId = session?.classroom_ids[0] || CLASSROOM_ID
  const room = useRoomPlan(classroomId)
  const faults = useFaults()
  const inject = useInjectFault()
  const remove = useRemoveFault()
  const occupancy = useSetOccupancy()
  const reset = useResetSimulator()

  const devices = useMemo(
    () => room.data?.zones.flatMap((z) => z.devices) ?? [],
    [room.data],
  )

  const occupancyDevice = devices.find((d) => d.id === 'D11')
  const motionDetected = String(occupancyDevice?.state?.motion ?? '') === 'detected'

  const [latencyByDevice, setLatencyByDevice] = useState<Record<string, number>>({})
  const [presenceMinutes, setPresenceMinutes] = useState(0)

  const activeFaults = faults.data?.items.filter((f) => f.active) ?? []

  const setDeviceKind = (deviceId: string, kind: FaultKind | 'online') => {
    if (kind === 'online') {
      activeFaults.filter((f) => f.device_id === deviceId).forEach((f) => remove.mutate(f.id))
      return
    }
    inject.mutate({
      device_id: deviceId,
      kind,
      value_ms: kind === 'latency' ? latencyByDevice[deviceId] ?? 1500 : null,
      error_code: kind === 'error' ? 'invalid_value' : null,
      comment: `UI injection: ${kind}`,
      ttl_seconds: 600,
    })
  }

  return (
    <div className="space-y-4">
      <div className="rounded-3xl bg-white p-4 shadow-sm">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold">Инъекция помех</h2>
            <p className="text-sm text-app-muted">
              Без помех устройства включаются и выключаются штатно
            </p>
          </div>
          <Button variant="secondary" size="sm" onClick={() => reset.mutate()} disabled={reset.isPending}>
            {reset.isPending ? <Spinner /> : <RotateCcw className="h-4 w-4" />}
            Reset
          </Button>
        </div>
        <p className="mt-3 text-xs text-app-muted">
          broken: {faults.data?.broken_devices.length ?? 0} · faults: {activeFaults.length}
        </p>
      </div>

      <div className="rounded-3xl bg-white p-4 shadow-sm">
        <h3 className="font-semibold">Датчик занятости D11</h3>
        <div className="mt-3 space-y-3">
          <Switch
            id="occupancy-toggle"
            checked={motionDetected}
            disabled={occupancy.isPending}
            label={motionDetected ? 'движение detected' : 'тихо not_detected'}
            onCheckedChange={(detected) =>
              occupancy.mutate({ detected, presence_minutes: presenceMinutes })
            }
          />
          <div>
            <div className="mb-1 flex justify-between text-xs text-app-muted">
              <span>presence_minutes</span>
              <span>{presenceMinutes} мин</span>
            </div>
            <Slider
              value={presenceMinutes}
              min={0}
              max={30}
              onValueChange={(value) => {
                setPresenceMinutes(value)
                occupancy.mutate({ detected: motionDetected, presence_minutes: value })
              }}
            />
          </div>
        </div>
      </div>

      <div className="grid gap-3 md:grid-cols-2">
        {devices
          .filter((d) => d.managability === 'controllable')
          .map((device) => {
            const deviceFaults = activeFaults.filter((f) => f.device_id === device.id)
            const currentKind: FaultKind | 'online' =
              deviceFaults.find((f) => f.kind === 'unavailable')
                ? 'unavailable'
                : deviceFaults.find((f) => f.kind === 'error')
                  ? 'error'
                  : deviceFaults.find((f) => f.kind === 'latency')
                    ? 'latency'
                    : 'online'
            const latency =
              latencyByDevice[device.id] ??
              deviceFaults.find((f) => f.kind === 'latency')?.value_ms ??
              1000

            return (
              <div key={device.id} className="rounded-3xl bg-white p-4 shadow-sm">
                <div className="mb-3 flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold">{deviceLabel(device)}</p>
                    <p className="text-xs text-app-muted">
                      {device.id} · {device.status}
                    </p>
                  </div>
                </div>
                <div className="mb-3 flex flex-wrap gap-2">
                  {(['online', 'unavailable', 'error'] as const).map((kind) => (
                    <Button
                      key={kind}
                      size="sm"
                      variant={currentKind === kind ? 'primary' : 'secondary'}
                      disabled={inject.isPending || remove.isPending}
                      onClick={() => setDeviceKind(device.id, kind)}
                    >
                      {kind === 'unavailable' ? 'offline' : kind}
                    </Button>
                  ))}
                </div>
                <div className="mb-1 flex justify-between text-xs text-app-muted">
                  <span>latency</span>
                  <span>{latency} мс</span>
                </div>
                <Slider
                  value={latency}
                  min={0}
                  max={5000}
                  step={100}
                  onValueChange={(value) =>
                    setLatencyByDevice((prev) => ({ ...prev, [device.id]: value }))
                  }
                />
                <Button
                  size="sm"
                  variant="secondary"
                  className="mt-3"
                  onClick={() =>
                    inject.mutate({
                      device_id: device.id,
                      kind: 'latency',
                      value_ms: latency,
                      comment: 'UI latency',
                      ttl_seconds: 600,
                    })
                  }
                >
                  Применить latency
                </Button>
                {deviceFaults.length > 0 ? (
                  <div className="mt-3 flex flex-wrap gap-2">
                    {deviceFaults.map((fault) => (
                      <button
                        key={fault.id}
                        type="button"
                        className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-1 text-xs text-amber-700"
                        onClick={() => remove.mutate(fault.id)}
                      >
                        {fault.kind}
                        <Trash2 className="h-3 w-3" />
                      </button>
                    ))}
                  </div>
                ) : null}
              </div>
            )
          })}
      </div>
    </div>
  )
}
