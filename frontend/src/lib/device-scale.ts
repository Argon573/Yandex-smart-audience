import type { DevicePayload } from '@/types/api'

export type ScaleKind = 'temperature' | 'brightness' | 'open' | 'volume'

export interface DeviceScale {
  kind: ScaleKind
  value: number
  min: number
  max: number
  unit: string
  label: string
}

/** Трек: холодный → тёплый, тусклый → яркий, закрыто → открыто, тихо → громко. */
export const SCALE_GRADIENT: Record<ScaleKind, string> = {
  temperature:
    'linear-gradient(90deg, #38bdf8 0%, #7dd3fc 28%, #fde68a 58%, #fb923c 80%, #ef4444 100%)',
  brightness:
    'linear-gradient(90deg, #1e293b 0%, #64748b 28%, #fbbf24 68%, #fff7ed 100%)',
  open: 'linear-gradient(90deg, #334155 0%, #94a3b8 42%, #bae6fd 100%)',
  volume: 'linear-gradient(90deg, #e5e7eb 0%, #c4b5fd 42%, #7c3aed 100%)',
}

export function scalePercent(value: number, min: number, max: number): number {
  if (max <= min) return 0
  return Math.min(100, Math.max(0, ((value - min) / (max - min)) * 100))
}

export function deviceScale(device: Pick<DevicePayload, 'state'>): DeviceScale | null {
  const state = device.state
  if (typeof state.temperature === 'number') {
    return {
      kind: 'temperature',
      value: state.temperature,
      min: 16,
      max: 30,
      unit: '°C',
      label: 'Температура',
    }
  }
  if (typeof state.brightness === 'number') {
    return {
      kind: 'brightness',
      value: state.brightness,
      min: 1,
      max: 100,
      unit: '%',
      label: 'Яркость',
    }
  }
  if (typeof state.open === 'number') {
    return {
      kind: 'open',
      value: state.open,
      min: 0,
      max: 100,
      unit: '%',
      label: 'Положение',
    }
  }
  if (typeof state.volume === 'number') {
    return {
      kind: 'volume',
      value: state.volume,
      min: 1,
      max: 100,
      unit: '',
      label: 'Громкость',
    }
  }
  return null
}

export function powerTint(on: boolean): string {
  return on ? 'rgba(124, 58, 237, 0.16)' : 'rgba(148, 163, 184, 0.35)'
}
