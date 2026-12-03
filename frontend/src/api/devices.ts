import { CLASSROOM_ID } from '@/lib/constants'
import { apiRequest } from '@/lib/api-client'

export interface DeviceCommandResult {
  device_id: string
  state: Record<string, unknown>
  state_version: number
  updated_at: string
  source: string
}

export function sendDeviceCommands(
  deviceId: string,
  commands: Array<{ type: string; instance: string; value: unknown }>,
  classroomId = CLASSROOM_ID,
): Promise<DeviceCommandResult> {
  return apiRequest<DeviceCommandResult>(
    `/api/v1/classrooms/${classroomId}/devices/${deviceId}/commands`,
    {
      method: 'POST',
      body: { commands },
    },
  )
}

/** Удобные хелперы для типовых команд. */
export function commandsFromStatePatch(
  patch: Record<string, unknown>,
): Array<{ type: string; instance: string; value: unknown }> {
  return Object.entries(patch).map(([instance, value]) => {
    if (instance === 'on') {
      return { type: 'devices.capabilities.on_off', instance: 'on', value }
    }
    if (instance === 'thermostat_mode') {
      return { type: 'devices.capabilities.mode', instance: 'thermostat', value }
    }
    if (instance === 'fan_speed') {
      return { type: 'devices.capabilities.mode', instance: 'fan_speed', value }
    }
    if (instance === 'mute') {
      return { type: 'devices.capabilities.toggle', instance: 'mute', value }
    }
    return { type: 'devices.capabilities.range', instance, value }
  })
}
