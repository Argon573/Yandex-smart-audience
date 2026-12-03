import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { OperatorPanel } from '@/components/operator/OperatorPanel'
import { useClockTick } from '@/hooks/use-clock-tick'

export function OperatorPage() {
  useClockTick()
  return (
    <PhoneChrome title="Симулятор" showBack backTo="/">
      <OperatorPanel />
    </PhoneChrome>
  )
}
