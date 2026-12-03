import { CheckCircle2, Clock3, TriangleAlert } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link, useParams } from 'react-router-dom'

import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { useRun } from '@/hooks/use-run'
import { CLASSROOM_ID, LONG_RUNNING_DEVICES } from '@/lib/constants'
import { deviceLabel, formatDeviceState, formatStepAction } from '@/lib/device-display'
import { cn } from '@/lib/utils'
import type { RunStepPayload } from '@/types/api'

export function ExecutionPage() {
  const { runId = null } = useParams()
  const { run, isLoading, isError } = useRun(runId)
  const [dismissedErrorSeq, setDismissedErrorSeq] = useState<number | null>(null)

  const doneCount = useMemo(() => {
    if (!run) return 0
    return run.steps.filter((s) => s.status === 'applied' || s.status === 'skipped').length
  }, [run])

  const firstPendingSeq = useMemo(() => {
    if (!run) return null
    return run.steps.find((s) => s.status === 'pending')?.sequence ?? null
  }, [run])

  const errorStep = run?.steps.find(
    (s) => s.status === 'error' && s.sequence !== dismissedErrorSeq,
  )

  const isFinish = run?.mode_id === 'finish'
  const finishedOk = run?.status === 'applied'
  const finishedPartial = run?.status === 'failed' && (run.counters.applied ?? 0) > 0
  const running = run?.status === 'running'

  let title = 'Готовим аудиторию'
  if (running && isFinish) title = 'Завершаем занятие'
  if (finishedOk && isFinish) title = 'Занятие завершено'
  if (finishedOk && !isFinish) title = 'Можно начинать'
  if (finishedPartial) title = 'Настроено частично'

  const progressLabel = run
    ? finishedOk
      ? `Все ${run.steps.length} устройств готовы`
      : `${doneCount} из ${run.steps.length} устройств готовы`
    : ''

  const nextPath = isFinish && finishedOk ? '/' : `/classroom/${CLASSROOM_ID}`
  const nextLabel =
    isFinish && finishedOk
      ? 'К списку аудиторий'
      : finishedPartial
        ? 'К режимам'
        : 'К аудитории'

  return (
    <PhoneChrome
      title="Аудитория"
      showBack
      backTo={`/classroom/${CLASSROOM_ID}`}
      footer={
        finishedOk || finishedPartial ? (
          <div className="space-y-2">
            {finishedPartial ? (
              <Button size="lg" className="w-full" disabled>
                Повторить пропущенное
              </Button>
            ) : null}
            <Link
              to={nextPath}
              className="inline-flex h-12 w-full items-center justify-center rounded-2xl bg-app-blue text-base font-semibold text-white shadow-sm hover:bg-app-blue-dark"
            >
              {nextLabel}
            </Link>
          </div>
        ) : (
          <p className="text-center text-xs text-app-muted">
            Состояние обновляется автоматически
          </p>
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
            <h2 className="text-2xl font-bold md:text-3xl">{title}</h2>
            <div className="rounded-3xl bg-app-purple-soft px-4 py-4">
              <p className="font-semibold text-app-purple">{progressLabel}</p>
              {finishedPartial && run.outcome_message ? (
                <p className="mt-1 text-xs text-app-purple/80">{run.outcome_message}</p>
              ) : null}
              <div className="mt-3 h-2 overflow-hidden rounded-full bg-white/70">
                <div
                  className="h-full rounded-full bg-app-purple transition-all"
                  style={{
                    width: `${Math.round((doneCount / Math.max(run.steps.length, 1)) * 100)}%`,
                  }}
                />
              </div>
            </div>
          </div>

          <ol className="grid gap-2 sm:grid-cols-2">
            {run.steps.map((step) => (
              <StepRow
                key={step.sequence}
                step={step}
                isCurrent={running && step.sequence === firstPendingSeq}
              />
            ))}
          </ol>
        </div>
      ) : null}

      <Dialog
        open={Boolean(errorStep) && Boolean(running || finishedPartial)}
        onClose={() => errorStep && setDismissedErrorSeq(errorStep.sequence)}
        title={
          errorStep
            ? `${deviceLabel(errorStep.device_id) || errorStep.device_name} не отвечает`
            : 'Ошибка'
        }
        description={
          errorStep?.error_text ||
          errorStep?.manual_hint ||
          'Не удалось выполнить шаг. Повторите попытку или пропустите.'
        }
        footer={
          <>
            <Button
              size="lg"
              className="w-full"
              onClick={() => errorStep && setDismissedErrorSeq(errorStep.sequence)}
            >
              Повторить
            </Button>
            <Button
              variant="secondary"
              size="lg"
              className="w-full"
              onClick={() => errorStep && setDismissedErrorSeq(errorStep.sequence)}
            >
              Пропустить
            </Button>
          </>
        }
      >
        <p className="text-sm text-app-muted">
          Без инъекции помех устройства отвечают штатно.
        </p>
      </Dialog>
    </PhoneChrome>
  )
}

function StepRow({ step, isCurrent }: { step: RunStepPayload; isCurrent: boolean }) {
  const longOp = LONG_RUNNING_DEVICES[step.device_id]

  let icon = <Clock3 className="h-5 w-5 text-app-muted" />
  if (step.status === 'applied' || step.status === 'skipped') {
    icon = <CheckCircle2 className="h-5 w-5 text-app-green" />
  } else if (step.status === 'error') {
    icon = <TriangleAlert className="h-5 w-5 text-app-amber" />
  } else if (isCurrent) {
    icon = <Spinner className="h-5 w-5" />
  }

  const subtitle = isCurrent
    ? longOp
      ? `${formatStepAction(step.device_id, step.target)}…`
      : formatStepAction(step.device_id, step.target)
    : step.status === 'error'
      ? step.error_text || 'Ошибка'
      : formatDeviceState(step.after ?? step.target)

  return (
    <li
      className={cn(
        'flex items-center gap-3 rounded-3xl bg-white px-4 py-3 shadow-sm',
        isCurrent && 'bg-app-purple-soft',
        step.status === 'error' && 'bg-amber-50',
      )}
    >
      <div className="shrink-0">{icon}</div>
      <div className="min-w-0 flex-1">
        <p className="font-semibold">{deviceLabel(step.device_id) || step.device_name}</p>
        <p className="truncate text-sm text-app-muted">{subtitle}</p>
      </div>
    </li>
  )
}
