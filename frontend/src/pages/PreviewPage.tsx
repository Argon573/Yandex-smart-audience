import { useEffect } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'

import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useApplyMode, useModes, usePreviewMode } from '@/hooks/use-modes'
import { CLASSROOM_ID } from '@/lib/constants'
import { deviceLabel, formatBeforeAfter } from '@/lib/device-display'
import { humanizeBlockingReason } from '@/lib/utils'
import { useUiStore } from '@/stores/ui-store'
import { ApiError } from '@/types/api'

export function PreviewPage() {
  const { modeId = '' } = useParams()
  const navigate = useNavigate()
  const modes = useModes()
  const preview = usePreviewMode()
  const apply = useApplyMode()

  const ackWarnings = useUiStore((s) => s.ackWarnings)
  const setAckWarnings = useUiStore((s) => s.setAckWarnings)
  const toggleAckWarning = useUiStore((s) => s.toggleAckWarning)
  const setActiveRunId = useUiStore((s) => s.setActiveRunId)

  const modeTitle = modes.data?.items.find((m) => m.id === modeId)?.title ?? modeId

  useEffect(() => {
    if (!modeId) return
    setAckWarnings([])
    preview.mutate(modeId)
    // запускаем preview при смене режима
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [modeId])

  const data = preview.data
  const changing = data?.steps.filter((s) => s.status === 'will_change') ?? []
  const unacked = (data?.warnings ?? []).map((w) => w.code).filter((c) => !ackWarnings.includes(c))
  const canApply = Boolean(data?.can_apply) && unacked.length === 0 && !apply.isPending

  const primaryLabel =
    modeId === 'finish' ? 'Завершить занятие' : 'Запустить режим'

  const handleApply = () => {
    if (!data || !modeId) return
    apply.mutate(
      {
        mode_id: modeId,
        preview_hash: data.preview_hash,
        ack_warnings: ackWarnings,
      },
      {
        onSuccess: (run) => {
          setActiveRunId(run.id)
          void navigate(`/executions/${run.id}`)
        },
      },
    )
  }

  return (
    <PhoneChrome
      title="Что изменится"
      showBack
      backTo={`/classroom/${CLASSROOM_ID}`}
      footer={
        <div className="space-y-2 md:flex md:items-center md:gap-3 md:space-y-0">
          <Button size="lg" className="w-full md:order-2" disabled={!canApply} onClick={handleApply}>
            {apply.isPending ? <Spinner className="text-white" /> : null}
            {primaryLabel}
          </Button>
          <Link
            to={`/classroom/${CLASSROOM_ID}`}
            className="block text-center text-sm font-semibold text-app-muted md:order-1 md:whitespace-nowrap md:px-3"
          >
            Вернуться к режимам
          </Link>
        </div>
      }
    >
      {preview.isPending ? (
        <div className="flex justify-center py-16">
          <Spinner className="h-6 w-6 text-app-purple" />
        </div>
      ) : preview.isError ? (
        <div className="rounded-3xl bg-red-50 p-4 text-sm text-app-danger">
          {preview.error instanceof ApiError ? preview.error.message : 'Ошибка preview'}
        </div>
      ) : data ? (
        <div className="space-y-4 lg:grid lg:grid-cols-[280px_minmax(0,1fr)] lg:items-start lg:gap-6 lg:space-y-0">
          <div className="space-y-4">
            <div>
              <h2 className="text-xl font-bold md:text-2xl">Что изменится</h2>
              <p className="text-sm text-app-muted">
                {modeTitle} · {changing.length || data.steps.length} устройств
              </p>
            </div>

            <div className="rounded-3xl bg-app-purple-soft px-4 py-3 text-sm text-app-purple">
              Пока ничего не изменено — это только предпросмотр.
            </div>

            {data.blocking_reasons.length > 0 ? (
              <div className="rounded-3xl bg-red-50 px-4 py-3 text-sm text-app-danger">
                <p className="font-semibold">Нельзя применить</p>
                <ul className="mt-1 space-y-1">
                  {data.blocking_reasons.map((reason) => (
                    <li key={reason}>• {humanizeBlockingReason(reason)}</li>
                  ))}
                </ul>
              </div>
            ) : null}

            {data.warnings.map((warning) => (
              <label
                key={warning.code}
                className="flex items-start gap-3 rounded-3xl bg-amber-50 px-4 py-3 text-sm"
              >
                <input
                  type="checkbox"
                  className="mt-1 accent-app-blue"
                  checked={ackWarnings.includes(warning.code)}
                  onChange={() => toggleAckWarning(warning.code)}
                />
                <span>
                  <span className="font-semibold">{warning.code}</span>
                  <span className="mt-0.5 block text-app-muted">{warning.text}</span>
                </span>
              </label>
            ))}
          </div>

          <div className="grid gap-2 sm:grid-cols-2">
            {(changing.length ? changing : data.steps).map((step) => {
              const { before, after } = formatBeforeAfter(step)
              return (
                <div key={step.sequence} className="rounded-3xl bg-white px-4 py-3 shadow-sm">
                  <p className="font-semibold">{deviceLabel(step.device_id) || step.device_name}</p>
                  <p className="mt-1 text-sm text-app-muted">
                    {before}
                    <span className="mx-2 text-app-purple">→</span>
                    <span className="font-medium text-app-text">{after}</span>
                  </p>
                </div>
              )
            })}
          </div>

          {apply.error ? (
            <p className="text-sm text-app-danger lg:col-span-2">
              {apply.error instanceof ApiError ? apply.error.message : 'Ошибка запуска'}
            </p>
          ) : null}
        </div>
      ) : null}
    </PhoneChrome>
  )
}
