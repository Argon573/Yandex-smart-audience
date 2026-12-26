import { useNavigate, useParams } from 'react-router-dom'

import { DeviceEditDialog } from '@/components/classroom/DeviceEditDialog'
import { DevicesTab } from '@/components/classroom/DevicesTab'
import { ModesTab } from '@/components/classroom/ModesTab'
import { PlanTab } from '@/components/classroom/PlanTab'
import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { SegmentedTabs } from '@/components/layout/SegmentedTabs'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useClockTick } from '@/hooks/use-clock-tick'
import { useModes } from '@/hooks/use-modes'
import { useRoomPlan } from '@/hooks/use-room'
import { useSessionUser } from '@/hooks/use-session'
import { consolePath } from '@/lib/session'
import { useUiStore } from '@/stores/ui-store'
import { ApiError } from '@/types/api'

export function ClassroomPage() {
  const { classroomId = '' } = useParams()
  const navigate = useNavigate()
  const session = useSessionUser()
  useClockTick()
  const room = useRoomPlan(classroomId)
  const modes = useModes(classroomId)

  const tab = useUiStore((s) => s.classroomTab)
  const setTab = useUiStore((s) => s.setClassroomTab)
  const selectedModeId = useUiStore((s) => s.selectedModeId)
  const setSelectedModeId = useUiStore((s) => s.setSelectedModeId)
  const editingDeviceId = useUiStore((s) => s.editingDeviceId)
  const setEditingDeviceId = useUiStore((s) => s.setEditingDeviceId)

  const devices = room.data?.zones.flatMap((z) => z.devices) ?? []
  const online = devices.filter((d) => d.status !== 'unavailable').length
  const editingDevice = devices.find((d) => d.id === editingDeviceId) ?? null

  const footer =
    tab === 'modes' ? (
      <Button
        size="lg"
        className="w-full"
        disabled={!selectedModeId}
        onClick={() =>
          selectedModeId && void navigate(`/classroom/${classroomId}/preview/${selectedModeId}`)
        }
      >
        Предпросмотр изменений
      </Button>
    ) : tab === 'devices' ? (
      <Button size="lg" className="w-full" variant="secondary" onClick={() => setTab('modes')}>
        К режимам
      </Button>
    ) : (
      <Button size="lg" className="w-full" onClick={() => setTab('devices')}>
        Открыть список устройств
      </Button>
    )

  return (
    <PhoneChrome
      title={room.data?.name ?? 'Аудитория'}
      showBack
      backTo={consolePath(session?.role)}
      footer={footer}
    >
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-app-muted">
          На связи: {room.isLoading ? '…' : `${online} устройств`}
        </p>
        <div className="hidden md:block md:w-80 lg:w-96">
          <SegmentedTabs
            value={tab}
            onChange={setTab}
            items={[
              { id: 'modes', label: 'Режимы' },
              { id: 'devices', label: 'Устройства' },
              { id: 'plan', label: 'План' },
            ]}
          />
        </div>
      </div>

      <div className="md:hidden">
        <SegmentedTabs
          value={tab}
          onChange={setTab}
          items={[
            { id: 'modes', label: 'Режимы' },
            { id: 'devices', label: 'Устройства' },
            { id: 'plan', label: 'План' },
          ]}
        />
      </div>

      {room.isLoading && !room.data ? (
        <div className="flex justify-center py-16">
          <Spinner className="h-6 w-6 text-app-purple" />
        </div>
      ) : room.isError ? (
        <div className="mt-6 rounded-3xl bg-red-50 p-4 text-sm text-app-danger">
          {room.error instanceof ApiError
            ? room.error.message
            : 'Не удалось открыть аудиторию. Возможно, доступ не выдан.'}
        </div>
      ) : (
        <div className="mt-4 xl:grid xl:grid-cols-[300px_minmax(0,1fr)] xl:gap-6">
          <aside className="hidden xl:block">
            <div className="sticky top-24 rounded-3xl bg-white/70 p-4 shadow-sm">
              <ModesTab
                compact
                modes={modes.data?.items}
                selectedModeId={selectedModeId}
                onSelect={(id) => {
                  setSelectedModeId(id)
                  setTab('modes')
                }}
              />
              <Button
                size="lg"
                className="mt-4 w-full"
                disabled={!selectedModeId}
                onClick={() =>
                  selectedModeId &&
                  void navigate(`/classroom/${classroomId}/preview/${selectedModeId}`)
                }
              >
                Предпросмотр
              </Button>
            </div>
          </aside>

          <div>
            <div className="xl:hidden">
              {tab === 'modes' ? (
                <ModesTab
                  modes={modes.data?.items}
                  selectedModeId={selectedModeId}
                  onSelect={setSelectedModeId}
                />
              ) : null}
            </div>

            {tab === 'modes' ? (
              <div className="mt-4 hidden xl:block">
                <h2 className="text-2xl font-bold">Готовим занятие</h2>
                <p className="mt-1 text-sm text-app-muted">
                  Выберите режим слева, затем откройте предпросмотр изменений.
                </p>
                {selectedModeId ? (
                  <div className="mt-4 rounded-3xl bg-app-purple-soft px-5 py-4 text-sm text-app-purple">
                    Выбран режим:{' '}
                    <span className="font-semibold">
                      {modes.data?.items.find((m) => m.id === selectedModeId)?.title}
                    </span>
                  </div>
                ) : (
                  <div className="mt-4 rounded-3xl bg-white px-5 py-8 text-center text-sm text-app-muted shadow-sm">
                    Режим ещё не выбран
                  </div>
                )}
                {room.data ? (
                  <div className="mt-6">
                    <PlanTab zones={room.data.zones} />
                  </div>
                ) : null}
              </div>
            ) : null}

            {tab === 'devices' ? (
              <DevicesTab devices={devices} onEdit={setEditingDeviceId} />
            ) : null}

            {tab === 'plan' && room.data ? <PlanTab zones={room.data.zones} /> : null}
          </div>
        </div>
      )}

      <DeviceEditDialog
        device={editingDevice}
        classroomId={classroomId}
        open={Boolean(editingDeviceId)}
        onClose={() => setEditingDeviceId(null)}
      />
    </PhoneChrome>
  )
}
