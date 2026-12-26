import type { DevicePayload, StepDiff } from '@/types/api'

/** Человекочитаемые подписи под макеты. */
export const DEVICE_LABELS: Record<string, string> = {
  D01: 'Подсветка доски',
  D02: 'Проектор',
  D03: 'Проекционный экран',
  D04: 'Аудиосистема',
  D05: 'Свет ряд 1',
  D06: 'Свет ряд 2',
  D07: 'Жалюзи',
  D08: 'Кондиционер',
  D09: 'Датчик климата',
  D10: 'Датчик освещённости',
  D11: 'Датчик присутствия',
  D12: 'Датчик двери',
}

export function deviceLabel(device: Pick<DevicePayload, 'id' | 'name'> | string): string {
  if (typeof device === 'string') return DEVICE_LABELS[device] ?? device
  return DEVICE_LABELS[device.id] ?? device.name
}

export function formatDeviceState(state: Record<string, unknown>, status?: string): string {
  if (status === 'unavailable') return 'Недоступно'
  if (typeof state.motion === 'string') {
    return state.motion === 'detected' ? 'Движение' : 'Тихо'
  }
  if (typeof state.open === 'string') {
    return state.open === 'opened' ? 'Открыта' : 'Закрыта'
  }
  if (typeof state.temperature === 'number' && typeof state.humidity === 'number') {
    return `${state.temperature}°C · ${state.humidity}%`
  }
  if (typeof state.brightness === 'number') {
    return state.on === false ? 'Выкл' : `Вкл · ${state.brightness}%`
  }
  if (typeof state.open === 'number') {
    if (state.on === false || state.open === 0) return 'Поднят · 0%'
    return `Опущен · ${state.open}%`
  }
  if (typeof state.volume === 'number') {
    return state.on === false ? 'Выкл' : `Вкл · громкость ${state.volume}`
  }
  if (typeof state.temperature === 'number') {
    const mode = typeof state.thermostat_mode === 'string' ? ` · ${state.thermostat_mode}` : ''
    return state.on === false ? 'Выключен' : `${state.temperature}°C${mode}`
  }
  if (typeof state.on === 'boolean') return state.on ? 'Включён' : 'Выключен'
  if (typeof state.illumination === 'number') return `${state.illumination} лк`
  if (typeof state.humidity === 'number') return `${state.humidity}%`
  return status ?? '—'
}

export function formatBeforeAfter(step: StepDiff): { before: string; after: string } {
  return {
    before: formatDeviceState(step.before),
    after: formatDeviceState(step.target),
  }
}

export function formatStepAction(deviceId: string, target: Record<string, unknown>): string {
  if (deviceId === 'D02') return target.on ? 'Включаем проектор' : 'Выключаем проектор'
  if (deviceId === 'D03') return (target.open as number) > 0 ? 'Опускаем экран' : 'Поднимаем экран'
  if (deviceId === 'D04') return target.on ? 'Включаем звук' : 'Выключаем звук'
  if (deviceId.startsWith('D0') && 'brightness' in target) {
    return target.on === false ? 'Выключаем свет' : `Ставим яркость ${String(target.brightness)}%`
  }
  if (deviceId === 'D07') return `Жалюзи ${String(target.open ?? 0)}%`
  if (deviceId === 'D08') return target.on === false ? 'Климат off' : 'Настраиваем климат'
  return 'Применяем команду'
}
