import type { ReactNode } from 'react'

import { Button } from '@/components/ui/button'
import { cn } from '@/lib/utils'

interface DialogProps {
  open: boolean
  onClose: () => void
  title: string
  description?: string
  children: ReactNode
  footer?: ReactNode
  className?: string
}

export function Dialog({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  className,
}: DialogProps) {
  if (!open) return null

  return (
    <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/40 p-4 sm:items-center">
      <button type="button" aria-label="Закрыть" className="absolute inset-0" onClick={onClose} />
      <div
        role="dialog"
        aria-modal="true"
        className={cn(
          'relative z-10 w-full max-w-md rounded-3xl bg-white p-5 shadow-xl',
          className,
        )}
      >
        <h2 className="text-lg font-bold text-app-text">{title}</h2>
        {description ? <p className="mt-1 text-sm text-app-muted">{description}</p> : null}
        <div className="mt-4">{children}</div>
        {footer ? (
          <div className="mt-5 flex flex-col gap-2 sm:flex-row-reverse sm:justify-start">{footer}</div>
        ) : null}
        {!footer ? (
          <Button variant="ghost" className="mt-3 w-full" onClick={onClose}>
            Закрыть
          </Button>
        ) : null}
      </div>
    </div>
  )
}
