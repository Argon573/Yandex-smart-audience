import { Home, Plus, Star, Wrench } from 'lucide-react'
import { Link } from 'react-router-dom'

import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useRoomPlan } from '@/hooks/use-room'
import { clearAuthTokens } from '@/lib/api-client'
import { CLASSROOM_ID, DEMO_PLACES } from '@/lib/constants'
import { cn } from '@/lib/utils'

export function HomePage() {
  const room = useRoomPlan()
  const onlineCount =
    room.data?.zones.flatMap((z) => z.devices).filter((d) => d.status !== 'unavailable')
      .length ?? 0

  return (
    <div className="app-shell">
      <div className="app-frame">
        <div className="app-surface flex min-h-screen flex-col md:min-h-[calc(100vh-2.5rem)]">
          <header className="flex items-center justify-between gap-4 px-4 pt-5 md:px-6 md:pt-6">
            <div>
              <h1 className="text-xl font-bold md:text-2xl">Умная аудитория</h1>
              <p className="text-sm text-app-muted">Цифровой контур занятия</p>
            </div>
            <div className="flex items-center gap-2">
              <Link
                to="/operator"
                className="flex h-10 items-center gap-2 rounded-full bg-white px-3 text-sm font-semibold text-app-muted shadow-sm hover:text-app-text"
              >
                <Wrench className="h-4 w-4" />
                <span className="hidden sm:inline">Симулятор</span>
              </Link>
              <button
                type="button"
                onClick={() => clearAuthTokens()}
                className="rounded-full bg-white px-3 py-2 text-xs font-semibold text-app-muted shadow-sm hover:text-app-text"
              >
                Выйти
              </button>
            </div>
          </header>

          <main className="flex-1 px-4 pb-24 pt-6 md:px-6 md:pb-10 md:pt-8">
            <div className="mb-4 flex items-end justify-between gap-3">
              <h2 className="text-lg font-bold md:text-xl">Мои места</h2>
              <p className="hidden text-sm text-app-muted md:block">
                Выберите аудиторию для подготовки занятия
              </p>
            </div>

            {room.isLoading ? (
              <div className="flex justify-center py-10">
                <Spinner className="h-6 w-6 text-app-purple" />
              </div>
            ) : room.isError ? (
              <div className="rounded-2xl bg-red-50 p-4 text-sm text-app-danger">
                Не удалось загрузить аудиторию. Проверьте бэкенд.
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {DEMO_PLACES.map((place) => {
                  const active = place.id === CLASSROOM_ID
                  const content = (
                    <div
                      className={cn(
                        'h-full rounded-3xl bg-white p-5 shadow-sm transition hover:shadow-md',
                        active && 'ring-2 ring-app-purple/30',
                        place.offline && 'opacity-60',
                      )}
                    >
                      <div className="flex items-start justify-between gap-3">
                        <div>
                          <p className="text-lg font-bold md:text-xl">{place.code}</p>
                          <p className="mt-1 text-sm text-app-muted">
                            {active
                              ? `На связи: ${onlineCount} устройств`
                              : 'Нет связи (демо)'}
                          </p>
                          {active && room.data ? (
                            <p className="mt-2 text-xs text-app-purple">{room.data.name}</p>
                          ) : null}
                        </div>
                        {place.favorite ? (
                          <Star className="h-5 w-5 fill-app-purple text-app-purple" />
                        ) : null}
                      </div>
                    </div>
                  )

                  return active ? (
                    <Link key={place.id} to={`/classroom/${place.id}`} className="block h-full">
                      {content}
                    </Link>
                  ) : (
                    <div key={place.id}>{content}</div>
                  )
                })}
              </div>
            )}

            <Button variant="secondary" className="mt-4 w-full sm:w-auto" disabled>
              <Plus className="h-4 w-4" />
              Добавить аудиторию
            </Button>
          </main>

          <nav className="sticky bottom-0 flex justify-around border-t border-app-border bg-white px-6 py-3 md:hidden">
            <button type="button" className="flex flex-col items-center gap-1 text-app-muted">
              <Star className="h-5 w-5" />
              <span className="text-xs">Избранное</span>
            </button>
            <button type="button" className="flex flex-col items-center gap-1 text-app-purple">
              <Home className="h-5 w-5" />
              <span className="text-xs font-semibold">Главная</span>
            </button>
          </nav>
        </div>
      </div>
    </div>
  )
}
