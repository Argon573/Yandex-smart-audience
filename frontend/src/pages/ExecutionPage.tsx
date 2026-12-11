import {
  AirVent,
  Blinds,
  CheckCircle2,
  Clock3,
  Lightbulb,
  Monitor,
  Projector,
  TriangleAlert,
  Volume2,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { commandsFromStatePatch, sendDeviceCommands } from '@/api/devices'
import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { useSessionUser } from '@/hooks/use-session'
import { useRun } from '@/hooks/use-run'
import { deviceLabel, formatDeviceState, formatStepAction } from '@/lib/device-display'
import { consolePath } from '@/lib/session'
import { cn } from '@/lib/utils'
import { ApiError, type RunStepPayload, type StepStatus } from '@/types/api'

export function ExecutionPage() {
  const { runId = null } = useParams()
  return <ExecutionScreen key={runId ?? 'none'} runId={runId} />
}

function ExecutionScreen({ runId }: { runId: string | null }) {
  const session = useSessionUser()
  const { run, isLoading, isError } = useRun(runId)
  const classroomId = run?.classroom_id
  const [overrides, setOverrides] = useState<Record<number, StepStatus>>({})
  const [retrying, setRetrying] = useState<number[]>([])
  const [dismissed, setDismissed] = useState<number[]>([])
  const [retryError, setRetryError] = useState('')

  const steps = useMemo(() => {
    if (!run) return []
    return run.steps.map((step) => ({
      ...step,
      status: overrides[step.sequence] ?? step.status,
    }))
  }, [overrides, run])

  const doneCount = steps.filter((step) => step.status === 'applied' || step.status === 'skipped').length
  const errorCount = steps.filter((step) => step.status === 'error').length
  const running = run?.status === 'running' && retrying.length === 0
  const retryingNow = retrying.length > 0
  const finishedOk = Boolean(run) && !running && !retryingNow && errorCount === 0
  const finishedPartial = Boolean(run) && !running && !retryingNow && errorCount > 0

  const errorStep = steps.find(
    (step) => step.status === 'error' && !dismissed.includes(step.sequence) && !retrying.includes(step.sequence),
  )

  const isFinish = run?.mode_id === 'finish'
  let title = 'Готовим аудиторию'
  if (retryingNow) title = 'Повторяем шаг'
  else if (running && isFinish) title = 'Завершаем занятие'
  else if (finishedOk && isFinish) title = 'Занятие завершено'
  else if (finishedOk && !isFinish) title = 'Можно начинать'
  else if (finishedPartial) title = 'Настроено частично'

  const progressLabel = run
    ? finishedOk
      ? `Все ${steps.length} устройств готовы`
      : `${doneCount} из ${steps.length} устройств готовы`
    : ''

  const locallyAdjusted = Object.keys(overrides).length > 0
  const hint = retryingNow
    ? 'Повторяем команду только для пропущенного устройства.'
    : running
      ? 'Применяем настройки. Это займёт немного времени.'
      : locallyAdjusted
        ? finishedOk
          ? 'Команды повторно отправлены на устройства. Журнал запуска на сервере при этом не переписывается.'
          : 'Часть устройств всё ещё не ответила.'
        : finishedOk && !isFinish
          ? 'Настройки применены. Можно начинать занятие.'
          : finishedOk && isFinish
            ? 'Свет и мультимедиа выключены. Можно уходить.'
            : run?.outcome_message

  const home = consolePath(session?.role)
  const roomPath = classroomId ? `/classroom/${classroomId}` : home
  const nextPath = isFinish && finishedOk ? home : roomPath
  const nextLabel = isFinish && finishedOk ? 'К списку аудиторий' : finishedPartial ? 'К режимам' : 'К аудитории'

  async function retrySteps(targets: RunStepPayload[]) {
    if (targets.length === 0 || !classroomId) return
    setRetryError('')
    setDismissed((current) => current.filter((sequence) => !targets.some((step) => step.sequence === sequence)))
    setRetrying(targets.map((step) => step.sequence))
    for (const step of targets) {
      try {
        await sendDeviceCommands(step.device_id, commandsFromStatePatch(step.target), classroomId)
        setOverrides((current) => ({ ...current, [step.sequence]: 'applied' }))
      } catch (cause) {
        setRetryError(cause instanceof ApiError ? cause.message : 'Не удалось повторить шаг')
        setRetrying([])
        return
      }
    }
    setRetrying([])
  }

  const failedSteps = steps.filter((step) => step.status === 'error')

  return (
    <PhoneChrome
      title={run?.mode_title || 'Аудитория'}
      showBack
      backTo={roomPath}
      footer={
        finishedOk || finishedPartial ? (
          <div className="space-y-2">
            {finishedPartial ? (
              <Button size="lg" className="w-full" onClick={() => void retrySteps(failedSteps)}>
                Повторить пропущенное
              </Button>
            ) : null}
            <Link
              to={nextPath}
              className="inline-flex h-12 w-full items-center justify-center rounded-2xl bg-app-purple text-base font-semibold text-white shadow-sm hover:bg-[#6d28d9]"
            >
              {nextLabel}
            </Link>
          </div>
        ) : (
          <p className="text-center text-xs text-app-muted">Состояние обновляется автоматически</p>
        )
      }
    >
      {isLoading && !run ? (
        <div className="flex justify-center py-16">
          <Spinner className="h-6 w-6" />
        </div>
      ) : null}

      {isError ? (
        <div className="rounded-3xl bg-red-50 p-4 text-sm text-app-danger">
          Не удалось загрузить журнал выполнения
        </div>
      ) : null}

      {run ? (
        <div className="space-y-4 lg:grid lg:grid-cols-[300px_minmax(0,1fr)] lg:items-start lg:gap-6 lg:space-y-0">
          <div className="space-y-4">
            <div>
              <h2 className="text-2xl font-bold md:text-3xl">{title}</h2>
              <p className="text-sm text-app-muted">{run.mode_title}</p>
            </div>
            <div className="rounded-3xl bg-app-purple-soft px-4 py-4">
              <p className="font-semibold text-app-purple">{progressLabel}</p>
              {hint ? <p className="mt-1 text-xs text-app-purple/80">{hint}</p> : null}
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-white/70">
                <div
                  className="h-full rounded-full bg-app-purple transition-all"
                  style={{ width: `${Math.round((doneCount / Math.max(steps.length, 1)) * 100)}%` }}
                />
              </div>
            </div>
          </div>

          <ol className="grid gap-2 sm:grid-cols-2">
            {steps.map((step) => (
              <StepRow
                key={step.sequence}
                step={step}
                isCurrent={
                  retrying.includes(step.sequence) || (Boolean(running) && step.status === 'pending' && step.sequence === steps.find((item) => item.status === 'pending')?.sequence)
                }
              />
            ))}
          </ol>
        </div>
      ) : null}

      <Dialog
        open={Boolean(errorStep) && (Boolean(running) || finishedPartial || Boolean(retryError))}
        onClose={() => errorStep && setDismissed((current) => [...current, errorStep.sequence])}
        title={
          errorStep
            ? `${deviceLabel(errorStep.device_id) || errorStep.device_name} не отвечает`
            : 'Ошибка'
        }
        description={
          retryError ||
          errorStep?.error_text ||
          errorStep?.manual_hint ||
          'Не удалось выполнить шаг. Повторите попытку или пропустите.'
        }
        footer={
          <>
            <Button
              size="lg"
              className="w-full"
              onClick={() => errorStep && void retrySteps([errorStep])}
            >
              Повторить
            </Button>
            <Button
              variant="secondary"
              size="lg"
              className="w-full"
              onClick={() => {
                if (!errorStep) return
                setOverrides((current) => ({ ...current, [errorStep.sequence]: 'skipped' }))
                setDismissed((current) => [...current, errorStep.sequence])
                setRetryError('')
              }}
            >
              Пропустить
            </Button>
          </>
        }
      >
        <p className="text-sm text-app-muted">
          Повтор отправляет команду только этому устройству и не перезапускает весь режим.
        </p>
      </Dialog>
    </PhoneChrome>
  )
}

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

function StepRow({ step, isCurrent }: { step: RunStepPayload; isCurrent: boolean }) {
  const Icon = DEVICE_ICONS[step.device_id] ?? Lightbulb
  let status = 'В очереди'
  let statusClass = 'text-app-muted'
  let mark = <Clock3 className="h-4 w-4" />

  if (step.status === 'applied') {
    status = 'Готово'
    statusClass = 'text-app-green'
    mark = <CheckCircle2 className="h-4 w-4" />
  } else if (step.status === 'skipped') {
    status = 'Пропущено'
    statusClass = 'text-app-muted'
    mark = <CheckCircle2 className="h-4 w-4" />
  } else if (step.status === 'error') {
    status = 'Ошибка'
    statusClass = 'text-amber-600'
    mark = <TriangleAlert className="h-4 w-4" />
  } else if (isCurrent) {
    status = 'В процессе'
    statusClass = 'text-app-purple'
    mark = <Spinner className="h-4 w-4" />
  }

  const subtitle = isCurrent
    ? formatStepAction(step.device_id, step.target)
    : step.status === 'error'
      ? step.error_text || 'Нет ответа'
      : formatDeviceState(step.after ?? step.target)

  return (
    <li
      className={cn(
        'flex items-center gap-3 rounded-3xl bg-white px-4 py-3 shadow-sm',
        isCurrent && 'bg-app-purple-soft',
        step.status === 'error' && 'bg-amber-50',
      )}
    >
      <div
        className={cn(
          'flex h-10 w-10 shrink-0 items-center justify-center rounded-2xl bg-app-bg text-app-muted',
          isCurrent && 'bg-white text-app-purple',
        )}
      >
        <Icon className="h-5 w-5" />
      </div>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{deviceLabel(step.device_id) || step.device_name}</p>
        <p className="truncate text-sm text-app-muted">{subtitle}</p>
      </div>
      <div className={cn('flex shrink-0 items-center gap-1 text-xs font-semibold', statusClass)}>
        {mark}
        <span>{status}</span>
      </div>
    </li>
  )
}
