import { useEffect, useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'

import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { RangeScale } from '@/components/classroom/RangeScale'
import { commandsFromStatePatch, sendDeviceCommands } from '@/api/devices'
import { deviceLabel } from '@/lib/device-display'
import type { ScaleKind } from '@/lib/device-scale'
import type { DevicePayload } from '@/types/api'
import { ApiError } from '@/types/api'

interface DeviceEditDialogProps {
  device: DevicePayload | null
  open: boolean
  onClose: () => void
}

export function DeviceEditDialog({ device, open, onClose }: DeviceEditDialogProps) {
  const queryClient = useQueryClient()
  const [brightness, setBrightness] = useState(50)
  const [openPct, setOpenPct] = useState(50)
  const [volume, setVolume] = useState(40)
  const [temperature, setTemperature] = useState(22)
  const [powered, setPowered] = useState(true)
  const [error, setError] = useState('')

  const deviceId = device?.id
  const deviceState = device?.state
  const deviceStatus = device?.status

  useEffect(() => {
    if (!open || !deviceState) return
    setBrightness(Number(deviceState.brightness ?? 50))
    setOpenPct(Number(deviceState.open ?? 0))
    setVolume(Number(deviceState.volume ?? 40))
    setTemperature(Number(deviceState.temperature ?? 22))
    setPowered(deviceState.on !== false && deviceStatus !== 'off')
    setError('')
    // Сбрасываем черновик только при открытии другого прибора, не на каждом опросе комнаты.
  }, [open, deviceId])

  const mutation = useMutation({
    mutationFn: async () => {
      if (!device) throw new Error('no device')
      const patch: Record<string, unknown> = {}
      if ('on' in device.state || device.ya_type.includes('light') || device.ya_type.includes('media')) {
        patch.on = powered
      }
      if ('brightness' in device.state) patch.brightness = brightness
      if ('open' in device.state) {
        patch.open = openPct
        patch.on = openPct > 0
      }
      if ('volume' in device.state) {
        patch.volume = volume
        patch.on = powered
      }
      if ('temperature' in device.state) {
        patch.temperature = temperature
        patch.on = powered
        if (typeof device.state.thermostat_mode === 'string') {
          patch.thermostat_mode = device.state.thermostat_mode
        }
      }
      if (Object.keys(patch).length === 0) patch.on = powered
      return sendDeviceCommands(device.id, commandsFromStatePatch(patch))
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['room'] })
      onClose()
    },
    onError: (cause) => {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось сохранить')
    },
  })

  if (!device) return null

  const hasBrightness = 'brightness' in device.state
  const hasOpen = 'open' in device.state
  const hasVolume = 'volume' in device.state
  const hasTemp = 'temperature' in device.state

  return (
    <Dialog
      open={open}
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
      <div className="space-y-4">
        {!hasOpen ? (
          <label className="flex items-center justify-between rounded-2xl bg-app-bg px-3 py-3 text-sm">
            <span>Питание</span>
            <input
              type="checkbox"
              className="h-5 w-5 accent-app-blue"
              checked={powered}
              onChange={(e) => setPowered(e.target.checked)}
            />
          </label>
        ) : null}

        {hasBrightness ? (
          <AdjustableScale
            kind="brightness"
            label="Яркость"
            value={brightness}
            unit="%"
            min={1}
            max={100}
            onChange={setBrightness}
          />
        ) : null}
        {hasOpen ? (
          <AdjustableScale
            kind="open"
            label="Положение"
            value={openPct}
            unit="%"
            min={0}
            max={100}
            step={5}
            onChange={setOpenPct}
          />
        ) : null}
        {hasVolume ? (
          <AdjustableScale
            kind="volume"
            label="Громкость"
            value={volume}
            unit=""
            min={1}
            max={100}
            onChange={setVolume}
          />
        ) : null}
        {hasTemp ? (
          <AdjustableScale
            kind="temperature"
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

function AdjustableScale({
  kind,
  label,
  value,
  unit,
  onChange,
  min,
  max,
  step = 5,
}: {
  kind: ScaleKind
  label: string
  value: number
  unit: string
  onChange: (value: number) => void
  min: number
  max: number
  step?: number
}) {
  return (
    <div className="space-y-2">
      <RangeScale
        kind={kind}
        label={label}
        value={value}
        unit={unit}
        min={min}
        max={max}
        step={step}
        onChange={onChange}
      />
      <div className="flex justify-end gap-2">
        <button
          type="button"
          className="h-9 w-9 rounded-full bg-white text-lg font-bold shadow-sm"
          onClick={() => onChange(Math.max(min, value - (step ?? 1)))}
          aria-label={`Уменьшить: ${label}`}
        >
          −
        </button>
        <button
          type="button"
          className="h-9 w-9 rounded-full bg-white text-lg font-bold shadow-sm"
          onClick={() => onChange(Math.min(max, value + (step ?? 1)))}
          aria-label={`Увеличить: ${label}`}
        >
          +
        </button>
      </div>
    </div>
  )
}
