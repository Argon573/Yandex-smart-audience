import { Home, Plus, Star, Wrench } from 'lucide-react'
import { useMemo, useState, useSyncExternalStore, type FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { Button } from '@/components/ui/button'
import { Dialog } from '@/components/ui/dialog'
import { Spinner } from '@/components/ui/spinner'
import { useSessionUser } from '@/hooks/use-session'
import { useRoomPlan } from '@/hooks/use-room'
import { getDirectory, subscribeDirectory } from '@/lib/admin-directory'
import { clearAuthTokens } from '@/lib/api-client'
import {
  addPlace,
  allPlaces,
  getCatalogState,
  subscribeCatalog,
  toggleFavorite,
  type ClassroomPlace,
} from '@/lib/classrooms'
import { CLASSROOM_ID } from '@/lib/constants'
import { cn } from '@/lib/utils'

export function HomePage() {
  const room = useRoomPlan()
  const session = useSessionUser()
  const catalog = useSyncExternalStore(subscribeCatalog, getCatalogState, getCatalogState)
  const directory = useSyncExternalStore(subscribeDirectory, getDirectory, getDirectory)
  const [nav, setNav] = useState<'all' | 'favorites'>('all')
  const [adding, setAdding] = useState(false)
  const [code, setCode] = useState('')
  const [title, setTitle] = useState('')

  const onlineCount =
    room.data?.zones.flatMap((zone) => zone.devices).filter((device) => device.status !== 'unavailable')
      .length ?? 0

  const places = useMemo(() => {
    const all = allPlaces(catalog)
    const email = session?.email.trim().toLowerCase()
    const record = email
      ? directory.find((user) => user.email === email && user.status === 'active')
      : undefined
    const allowed = record ? all.filter((place) => record.classroom_ids.includes(place.id)) : all
    if (nav === 'favorites') return allowed.filter((place) => catalog.favorites.includes(place.id))
    return allowed
  }, [catalog, directory, nav, session?.email])

  const restricted = Boolean(
    session?.email &&
      directory.some(
        (user) => user.email === session.email.trim().toLowerCase() && user.status === 'active',
      ),
  )

  function createPlace(event: FormEvent) {
    event.preventDefault()
    if (!code.trim()) return
    addPlace(code, title)
    setCode('')
    setTitle('')
    setAdding(false)
  }

  return (
    <div className="app-shell">
      <div className="app-frame">
        <div className="app-surface flex min-h-screen flex-col md:min-h-[calc(100vh-2.5rem)]">
          <header className="flex items-center justify-between gap-4 px-4 pt-5 md:px-6 md:pt-6">
            <div>
              <h1 className="text-xl font-bold md:text-2xl">Умная аудитория</h1>
              <p className="text-sm text-app-muted">
                {session?.display_name ? session.display_name : 'Цифровой контур занятия'}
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
                  {restricted ? 'Аудитории, которые выдал администратор' : 'Все добавленные аудитории'}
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

            {room.isLoading ? (
              <div className="flex justify-center py-10">
                <Spinner className="h-6 w-6 text-app-purple" />
              </div>
            ) : room.isError ? (
              <div className="rounded-2xl bg-red-50 p-4 text-sm text-app-danger">
                Не удалось загрузить аудиторию. Проверьте, что бэкенд запущен и вход выполнен.
              </div>
            ) : places.length === 0 ? (
              <div className="rounded-3xl bg-white px-5 py-8 text-sm text-app-muted shadow-sm">
                {nav === 'favorites'
                  ? 'В избранном пока пусто. Отметьте звёздочку на карточке аудитории.'
                  : 'Администратор ещё не выдал доступ ни к одной аудитории.'}
              </div>
            ) : (
              <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
                {places.map((place) => (
                  <PlaceCard
                    key={place.id}
                    place={place}
                    favorite={catalog.favorites.includes(place.id)}
                    onlineCount={onlineCount}
                    roomName={room.data?.name}
                  />
                ))}
              </div>
            )}

            <Button variant="secondary" className="mt-4 w-full sm:w-auto" onClick={() => setAdding(true)}>
              <Plus className="h-4 w-4" />
              Добавить аудиторию
            </Button>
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

      <Dialog
        open={adding}
        onClose={() => setAdding(false)}
        title="Добавить аудиторию"
        description="Новая карточка появится в списке. Управлять приборами можно только там, где подключён адаптер — сейчас это I 206."
        footer={
          <Button type="submit" form="add-place" size="lg" className="w-full">
            Добавить
          </Button>
        }
      >
        <form id="add-place" className="space-y-3" onSubmit={createPlace}>
          <label className="block space-y-1 text-sm text-app-muted">
            Код
            <input
              className="w-full rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple"
              value={code}
              onChange={(event) => setCode(event.target.value)}
              placeholder="L 401"
              required
            />
          </label>
          <label className="block space-y-1 text-sm text-app-muted">
            Название
            <input
              className="w-full rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple"
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              placeholder="Лекционная"
            />
          </label>
        </form>
      </Dialog>
    </div>
  )
}

function PlaceCard({
  place,
  favorite,
  onlineCount,
  roomName,
}: {
  place: ClassroomPlace
  favorite: boolean
  onlineCount: number
  roomName?: string
}) {
  const live = place.id === CLASSROOM_ID && place.online
  const body = (
    <div
      className={cn(
        'h-full rounded-3xl bg-white p-5 pr-14 shadow-sm transition',
        live && 'hover:shadow-md',
        !live && 'opacity-70',
      )}
    >
      <p className="text-lg font-bold md:text-xl">{place.code}</p>
      <p className="mt-1 text-sm text-app-muted">
        {live ? `На связи: ${onlineCount} устройств` : 'Нет связи'}
      </p>
      {live && roomName ? <p className="mt-2 text-xs text-app-purple">{roomName}</p> : null}
    </div>
  )

  return (
    <div className="relative h-full">
      {live ? (
        <Link to={`/classroom/${place.id}`} className="block h-full">
          {body}
        </Link>
      ) : (
        body
      )}
      <button
        type="button"
        aria-label={favorite ? 'Убрать из избранного' : 'В избранное'}
        className="absolute right-4 top-4 rounded-full p-1"
        onClick={() => toggleFavorite(place.id)}
      >
        <Star className={cn('h-5 w-5', favorite ? 'fill-app-purple text-app-purple' : 'text-app-muted')} />
      </button>
    </div>
  )
}
