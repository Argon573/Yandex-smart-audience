import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'

import { commandsFromStatePatch, sendDeviceCommands } from '@/api/devices'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { deviceLabel } from '@/lib/device-display'
import { ApiError, type DevicePayload } from '@/types/api'

interface DeviceEditDialogProps {
  device: DevicePayload | null
  classroomId: string
  open: boolean
  onClose: () => void
}

export function DeviceEditDialog({ device, classroomId, open, onClose }: DeviceEditDialogProps) {
  if (!device || !open) return null
  return (
    <DeviceEditForm
      key={device.id}
      device={device}
      classroomId={classroomId}
      onClose={onClose}
    />
  )
}

function DeviceEditForm({
  device,
  classroomId,
  onClose,
}: {
  device: DevicePayload
  classroomId: string
  onClose: () => void
}) {
  const queryClient = useQueryClient()
  const [brightness, setBrightness] = useState(Number(device.state.brightness ?? 50))
  const [openPct, setOpenPct] = useState(Number(device.state.open ?? 0))
  const [volume, setVolume] = useState(Number(device.state.volume ?? 40))
  const [temperature, setTemperature] = useState(Number(device.state.temperature ?? 22))
  const [powered, setPowered] = useState(device.state.on !== false && device.status !== 'off')
  const [error, setError] = useState('')

  const hasBrightness = 'brightness' in device.state
  const hasOpen = 'open' in device.state
  const hasVolume = 'volume' in device.state
  const hasTemp = 'temperature' in device.state
  const hasOnlyPower = !hasBrightness && !hasOpen && !hasVolume && !hasTemp

  const mutation = useMutation({
    mutationFn: async () => {
      const patch: Record<string, unknown> = {}
      if ('on' in device.state || device.ya_type.includes('light') || device.ya_type.includes('media')) {
        patch.on = powered
      }
      if (hasBrightness) patch.brightness = brightness
      if (hasOpen) {
        patch.open = openPct
        patch.on = openPct > 0
      }
      if (hasVolume) {
        patch.volume = volume
        patch.on = powered
      }
      if (hasTemp) {
        patch.temperature = temperature
        patch.on = powered
        if (typeof device.state.thermostat_mode === 'string') {
          patch.thermostat_mode = device.state.thermostat_mode
        }
      }
      if (Object.keys(patch).length === 0) patch.on = powered
      return sendDeviceCommands(device.id, commandsFromStatePatch(patch), classroomId)
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['room', classroomId] })
      onClose()
    },
    onError: (cause) => {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось сохранить')
    },
  })

  return (
    <Dialog
      open
      onClose={onClose}
      title={deviceLabel(device)}
      description="Изменится только это устройство. Режим занятия не запускается."
      footer={
        <>
          <Button size="lg" className="w-full" disabled={mutation.isPending} onClick={() => mutation.mutate()}>
            {mutation.isPending ? <Spinner className="text-white" /> : null}
            Сохранить
          </Button>
          <Button variant="ghost" className="w-full" onClick={onClose}>
            Отмена
          </Button>
        </>
      }
    >
      <div className="space-y-5">
        {hasOnlyPower || (!hasOpen && (hasBrightness || hasVolume || hasTemp)) ? (
          <button
            type="button"
            onClick={() => setPowered((value) => !value)}
            className="flex w-full items-center justify-between rounded-2xl bg-app-bg px-4 py-3 text-sm font-medium"
          >
            <span>Питание</span>
            <span className={powered ? 'font-semibold text-app-purple' : 'text-app-muted'}>
              {powered ? 'Вкл' : 'Выкл'}
            </span>
          </button>
        ) : null}

        {hasBrightness ? (
          <ValueStepper label="Яркость" value={brightness} unit="%" min={1} max={100} step={5} onChange={setBrightness} />
        ) : null}
        {hasOpen ? (
          <ValueStepper label="Положение" value={openPct} unit="%" min={0} max={100} step={5} onChange={setOpenPct} />
        ) : null}
        {hasVolume ? (
          <ValueStepper label="Громкость" value={volume} unit="" min={1} max={100} step={5} onChange={setVolume} />
        ) : null}
        {hasTemp ? (
          <ValueStepper
            label="Температура"
            value={temperature}
            unit="°C"
            min={16}
            max={30}
            step={1}
            onChange={setTemperature}
          />
        ) : null}

        {error ? <p className="text-sm text-app-danger">{error}</p> : null}
      </div>
    </Dialog>
  )
}

/** Как в макете: крупное значение и кнопки − / +, без цветных ползунков. */
function ValueStepper({
  label,
  value,
  unit,
  min,
  max,
  step,
  onChange,
}: {
  label: string
  value: number
  unit: string
  min: number
  max: number
  step: number
  onChange: (value: number) => void
}) {
  return (
    <div className="text-center">
      <p className="text-sm text-app-muted">{label}</p>
      <div className="mt-3 flex items-center justify-center gap-4">
        <button
          type="button"
          className="flex h-12 w-12 items-center justify-center rounded-full bg-app-bg text-2xl font-semibold text-app-text"
          aria-label={`Уменьшить: ${label}`}
          onClick={() => onChange(Math.max(min, value - step))}
        >
          −
        </button>
        <p className="min-w-24 text-4xl font-bold tracking-tight">
          {value}
          {unit ? <span className="text-2xl text-app-muted">{unit}</span> : null}
        </p>
        <button
          type="button"
          className="flex h-12 w-12 items-center justify-center rounded-full bg-app-bg text-2xl font-semibold text-app-text"
          aria-label={`Увеличить: ${label}`}
          onClick={() => onChange(Math.min(max, value + step))}
        >
          +
        </button>
      </div>
    </div>
  )
}
