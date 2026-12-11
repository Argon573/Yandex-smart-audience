import { Home, Star, Wrench } from 'lucide-react'
import { useMemo, useState } from 'react'
import { Link } from 'react-router-dom'

import { Spinner } from '@/components/ui/spinner'
import { useClassrooms } from '@/hooks/use-classrooms'
import { useSessionUser } from '@/hooks/use-session'
import { clearAuthTokens } from '@/lib/api-client'
import { classroomCode } from '@/lib/constants'
import { cn } from '@/lib/utils'
import { ApiError } from '@/types/api'

const FAV_KEY = 'smart-classroom-favorites'

function readFavorites(): string[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(FAV_KEY) || '[]') as unknown
    return Array.isArray(parsed) ? parsed.filter((item): item is string => typeof item === 'string') : []
  } catch {
    return []
  }
}

export function HomePage() {
  const session = useSessionUser()
  const classrooms = useClassrooms()
  const [nav, setNav] = useState<'all' | 'favorites'>('all')
  const [favorites, setFavorites] = useState(readFavorites)

  const places = useMemo(() => {
    const items = classrooms.data?.items ?? []
    if (nav === 'favorites') return items.filter((item) => favorites.includes(item.id))
    return items
  }, [classrooms.data, favorites, nav])

  function toggleFavorite(id: string) {
    setFavorites((current) => {
      const next = current.includes(id)
        ? current.filter((item) => item !== id)
        : [...current, id]
      localStorage.setItem(FAV_KEY, JSON.stringify(next))
      return next
    })
  }

  return (
    <div className="app-shell">
      <div className="app-frame">
        <div className="app-surface flex min-h-screen flex-col md:min-h-[calc(100vh-2.5rem)]">
          <header className="flex items-center justify-between gap-4 px-4 pt-5 md:px-6 md:pt-6">
            <div>
              <h1 className="text-xl font-bold md:text-2xl">Умная аудитория</h1>
              <p className="text-sm text-app-muted">
                {session?.display_name || session?.email || 'Цифровой контур занятия'}
              </p>
            </div>
            <div className="flex items-center gap-2">
              {session?.role === 'admin' ? (
                <Link
                  to="/admin"
                  className="rounded-full bg-white px-3 py-2 text-xs font-semibold text-app-purple shadow-sm"
                >
                  Доступы
                </Link>
              ) : null}
              {session?.role !== 'teacher' ? (
                <Link
                  to="/operator"
                  className="flex h-10 items-center gap-2 rounded-full bg-white px-3 text-sm font-semibold text-app-muted shadow-sm hover:text-app-text"
                >
                  <Wrench className="h-4 w-4" />
                  <span className="hidden sm:inline">Симулятор</span>
                </Link>
              ) : null}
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
            <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
              <div>
                <h2 className="text-lg font-bold md:text-xl">Мои места</h2>
                <p className="text-sm text-app-muted">
                  Аудитории из вашего доступа на сервере
                  {session?.classroom_ids?.length
                    ? ` · ${session.classroom_ids.length}`
                    : ''}
                </p>
              </div>
              <div className="grid grid-cols-2 gap-1 rounded-2xl bg-white p-1 shadow-sm">
                <button
                  type="button"
                  className={cn(
                    'rounded-xl px-3 py-1.5 text-sm font-semibold',
                    nav === 'all' ? 'bg-app-purple-soft text-app-purple' : 'text-app-muted',
                  )}
                  onClick={() => setNav('all')}
                >
                  Все
                </button>
                <button
                  type="button"
                  className={cn(
                    'rounded-xl px-3 py-1.5 text-sm font-semibold',
                    nav === 'favorites' ? 'bg-app-purple-soft text-app-purple' : 'text-app-muted',
                  )}
                  onClick={() => setNav('favorites')}
                >
                  Избранное
                </button>
              </div>
            </div>

            {classrooms.isLoading ? (
              <div className="flex justify-center py-10">
                <Spinner className="h-6 w-6 text-app-purple" />
              </div>
            ) : classrooms.isError ? (
              <div className="rounded-2xl bg-red-50 p-4 text-sm text-app-danger">
                {classrooms.error instanceof ApiError
                  ? classrooms.error.message
                  : 'Не удалось загрузить аудитории. Проверьте бэкенд и вход.'}
              </div>
            ) : places.length === 0 ? (
              <div className="rounded-3xl bg-white px-5 py-8 text-sm text-app-muted shadow-sm">
                {nav === 'favorites'
                  ? 'В избранном пока пусто.'
                  : 'Вам ещё не выдали доступ ни к одной аудитории. Обратитесь к администратору.'}
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {places.map((place) => {
                  const favorite = favorites.includes(place.id)
                  const code = classroomCode(place.id, place.name)
                  return (
                    <div key={place.id} className="relative h-full">
                      <Link
                        to={`/classroom/${place.id}`}
                        className="block h-full rounded-3xl bg-white p-5 pr-14 shadow-sm transition hover:shadow-md"
                      >
                        <p className="text-lg font-bold md:text-xl">{code}</p>
                        <p className="mt-1 text-sm text-app-muted">{place.name}</p>
                        <p className="mt-2 text-xs text-app-purple">
                          Версия состояния {place.state_version}
                        </p>
                      </Link>
                      <button
                        type="button"
                        aria-label={favorite ? 'Убрать из избранного' : 'В избранное'}
                        className="absolute right-4 top-4 rounded-full p-1"
                        onClick={() => toggleFavorite(place.id)}
                      >
                        <Star
                          className={cn(
                            'h-5 w-5',
                            favorite ? 'fill-app-purple text-app-purple' : 'text-app-muted',
                          )}
                        />
                      </button>
                    </div>
                  )
                })}
              </div>
            )}
          </main>

          <nav className="sticky bottom-0 flex justify-around border-t border-app-border bg-white px-6 py-3 md:hidden">
            <button
              type="button"
              className={cn(
                'flex flex-col items-center gap-1',
                nav === 'favorites' ? 'text-app-purple' : 'text-app-muted',
              )}
              onClick={() => setNav('favorites')}
            >
              <Star className="h-5 w-5" />
              <span className="text-xs font-semibold">Избранное</span>
            </button>
            <button
              type="button"
              className={cn(
                'flex flex-col items-center gap-1',
                nav === 'all' ? 'text-app-purple' : 'text-app-muted',
              )}
              onClick={() => setNav('all')}
            >
              <Home className="h-5 w-5" />
              <span className="text-xs font-semibold">Главная</span>
            </button>
          </nav>
        </div>
      </div>
    </div>
  )
}
