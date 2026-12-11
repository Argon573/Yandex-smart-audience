import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { OperatorPanel } from '@/components/operator/OperatorPanel'
import { useClockTick } from '@/hooks/use-clock-tick'
import { useSessionUser } from '@/hooks/use-session'
import { consolePath } from '@/lib/session'

export function OperatorPage() {
  useClockTick()
  const session = useSessionUser()
  if (session?.role === 'teacher') {
    return (
      <PhoneChrome title="Симулятор" showBack backTo="/">
        <div className="rounded-3xl bg-white p-6 text-sm text-app-muted shadow-sm">
          Симулятор помех доступен оператору и администратору.
        </div>
      </PhoneChrome>
    )
  }
  return (
    <PhoneChrome title="Симулятор" showBack backTo={consolePath(session?.role)}>
      <OperatorPanel />
    </PhoneChrome>
  )
}
