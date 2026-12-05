import { ArrowLeft, LogOut, UserRound, Wrench } from 'lucide-react'
import type { ReactNode } from 'react'
import { Link, useLocation } from 'react-router-dom'

import { useSessionUser } from '@/hooks/use-session'
import { clearAuthTokens } from '@/lib/api-client'
import { consolePath } from '@/lib/session'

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
  const session = useSessionUser()
  const location = useLocation()
  const home = consolePath(session?.role)
  const onAdmin = location.pathname === '/admin' || (location.pathname === '/' && session?.role === 'admin')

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
              <div className="flex shrink-0 items-center gap-2">
                {session?.role === 'admin' && !onAdmin ? (
                  <Link
                    to="/admin"
                    className="hidden rounded-full bg-white px-3 py-2 text-xs font-semibold text-app-purple shadow-sm sm:inline"
                  >
                    Доступы
                  </Link>
                ) : null}
                {session?.role === 'operator' || session?.role === 'admin' ? (
                  <Link
                    to="/operator"
                    aria-label="Симулятор"
                    className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-app-muted shadow-sm md:h-10 md:w-10"
                  >
                    <Wrench className="h-4 w-4" />
                  </Link>
                ) : null}
                <Link
                  to={home}
                  aria-label="Профиль"
                  className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-app-muted shadow-sm md:h-10 md:w-10"
                >
                  <UserRound className="h-4 w-4" />
                </Link>
                <button
                  type="button"
                  aria-label="Выйти"
                  onClick={() => clearAuthTokens()}
                  className="flex h-9 w-9 items-center justify-center rounded-full bg-white text-app-muted shadow-sm md:h-10 md:w-10"
                >
                  <LogOut className="h-4 w-4" />
                </button>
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
