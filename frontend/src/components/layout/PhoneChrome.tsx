import { ArrowLeft, UserRound } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'

interface PhoneChromeProps {
  title?: string
  showBack?: boolean
  backTo?: string
  right?: ReactNode
  children: ReactNode
  footer?: ReactNode
  /** Шире контент на desktop (для списков/планов). */
  wide?: boolean
}

export function PhoneChrome({
  title,
  showBack,
  backTo = '/',
  right,
  children,
  footer,
  wide = true,
}: PhoneChromeProps) {
  return (
    <div className="app-shell">
      <div className="app-frame">
        <div className="app-surface flex min-h-screen flex-col md:min-h-[calc(100vh-2.5rem)]">
          <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-app-border/70 bg-app-bg/95 px-4 py-3 backdrop-blur md:px-6 md:py-4">
            {showBack ? (
              <Link
                to={backTo}
                className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white text-app-text shadow-sm md:h-10 md:w-10"
                aria-label="Назад"
              >
                <ArrowLeft className="h-4 w-4" />
              </Link>
            ) : (
              <div className="h-9 w-9 shrink-0 md:h-10 md:w-10" />
            )}
            <h1 className="flex-1 truncate text-center text-base font-semibold md:text-left md:text-lg">
              {title}
            </h1>
            {right ?? (
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-white text-app-muted shadow-sm md:h-10 md:w-10">
                <UserRound className="h-4 w-4" />
              </div>
            )}
          </header>

          <div
            className={
              wide
                ? 'mx-auto w-full flex-1 px-4 pb-4 pt-3 md:px-6 md:pb-6 md:pt-5'
                : 'mx-auto w-full max-w-xl flex-1 px-4 pb-4 pt-3 md:px-6 md:pb-6 md:pt-5'
            }
          >
            {children}
          </div>

          {footer ? (
            <div className="sticky bottom-0 border-t border-app-border/70 bg-app-bg/95 px-4 py-3 backdrop-blur md:px-6 md:py-4">
              <div className="mx-auto w-full md:flex md:max-w-none md:items-center md:justify-end md:gap-3">
                <div className="w-full md:w-auto md:min-w-[280px] md:max-w-md">{footer}</div>
              </div>
            </div>
          ) : null}
        </div>
      </div>
    </div>
  )
}
