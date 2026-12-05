import { useEffect, useState, useSyncExternalStore, type FormEvent } from 'react'
import { Link } from 'react-router-dom'

import { grantAccess, revokeAccess, syncUsersFromServer } from '@/api/admin'
import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { SegmentedTabs } from '@/components/layout/SegmentedTabs'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import { useSessionUser } from '@/hooks/use-session'
import {
  getDirectory,
  subscribeDirectory,
  type DirectoryRole,
  type DirectoryUser,
} from '@/lib/admin-directory'
import { allPlaces, getCatalogState, subscribeCatalog } from '@/lib/classrooms'
import { consolePath, roleLabel } from '@/lib/session'
import { cn } from '@/lib/utils'
import { ApiError } from '@/types/api'

const ROLES: Array<{ id: DirectoryRole; label: string }> = [
  { id: 'teacher', label: 'Преподаватель' },
  { id: 'operator', label: 'Оператор' },
  { id: 'admin', label: 'Администратор' },
]

export function AdminPage() {
  const session = useSessionUser()
  const users = useSyncExternalStore(subscribeDirectory, getDirectory, getDirectory)
  const catalog = useSyncExternalStore(subscribeCatalog, getCatalogState, getCatalogState)
  const places = allPlaces(catalog)

  const [tab, setTab] = useState<'people' | 'rooms'>('people')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [lockedEmail, setLockedEmail] = useState<string | null>(null)
  const [role, setRole] = useState<DirectoryRole>('teacher')
  const [roomIds, setRoomIds] = useState<string[]>([])
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [confirmEmail, setConfirmEmail] = useState<string | null>(null)
  const [syncError, setSyncError] = useState('')

  useEffect(() => {
    if (session?.role !== 'admin') return
    void syncUsersFromServer().catch((cause: unknown) => {
      setSyncError(cause instanceof ApiError ? cause.message : 'Не удалось запросить список пользователей')
    })
  }, [session?.role])

  if (session?.role !== 'admin') {
    return (
      <PhoneChrome title="Администрирование" showBack backTo={consolePath(session?.role)}>
        <div className="mx-auto max-w-lg rounded-3xl bg-white p-6 shadow-sm">
          <h2 className="text-xl font-bold">Нужна роль администратора</h2>
          <p className="mt-2 text-sm text-app-muted">
            Сейчас вы вошли как {roleLabel(session?.role)}. Сервер выдаёт одну демо-учётку, её роль
            задаётся переменной APP_DEMO_ROLE.
          </p>
          <Link
            to={consolePath(session?.role)}
            className="mt-5 inline-flex h-12 items-center justify-center rounded-2xl bg-app-purple px-5 font-semibold text-white"
          >
            В пульт
          </Link>
        </div>
      </PhoneChrome>
    )
  }

  const normalizedEmail = (lockedEmail ?? email).trim().toLowerCase()
  const editing = lockedEmail !== null
  const placesById = new Map(places.map((place) => [place.id, place]))

  function toggleRoom(id: string) {
    setRoomIds((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    )
  }

  function fill(user: DirectoryUser) {
    setName(user.display_name)
    setEmail(user.email)
    setLockedEmail(user.email)
    setRole(user.role)
    setRoomIds(user.classroom_ids)
    setError('')
    setTab('people')
  }

  function resetForm() {
    setName('')
    setEmail('')
    setLockedEmail(null)
    setRole('teacher')
    setRoomIds([])
    setError('')
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    if (name.trim().length < 2) {
      setError('Укажите имя преподавателя')
      return
    }
    if (!normalizedEmail.includes('@')) {
      setError('Нужен email, по нему преподаватель входит в пульт')
      return
    }
    if (roomIds.length === 0) {
      setError('Выберите хотя бы одну аудиторию')
      return
    }
    setBusy(true)
    setError('')
    try {
      await grantAccess({
        email: normalizedEmail,
        display_name: name.trim(),
        role,
        classroom_ids: roomIds,
      })
      resetForm()
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось сохранить доступ')
    } finally {
      setBusy(false)
    }
  }

  async function revoke(user: DirectoryUser) {
    setBusy(true)
    setError('')
    try {
      await revokeAccess(user)
      if (user.email === normalizedEmail) resetForm()
      setConfirmEmail(null)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось отозвать доступ')
    } finally {
      setBusy(false)
    }
  }

  return (
    <PhoneChrome
      title="Доступ к аудиториям"
    >
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Кто может управлять</h2>
          <p className="mt-1 max-w-2xl text-sm text-app-muted">
            Выдайте преподавателю аудитории. На экране «Мои места» он увидит только их.
          </p>
        </div>
        <div className="w-full sm:w-72">
          <SegmentedTabs
            value={tab}
            onChange={setTab}
            items={[
              { id: 'people', label: 'Люди' },
              { id: 'rooms', label: 'Аудитории' },
            ]}
          />
        </div>
      </div>

      <div className="mb-4 rounded-3xl bg-app-purple-soft px-4 py-3 text-sm text-app-purple">
        Серверные методы пользователей пока не сохраняют записи. Список и привязка к аудиториям
        остаются в этом браузере и сразу действуют на пульт с тем же email.
        {syncError ? <span className="mt-1 block text-app-danger">{syncError}</span> : null}
      </div>

      {tab === 'rooms' ? (
        <div className="grid gap-3 lg:grid-cols-3">
          {places.map((place) => {
            const people = users.filter(
              (user) => user.status === 'active' && user.classroom_ids.includes(place.id),
            )
            return (
              <article key={place.id} className="rounded-3xl bg-white p-4 shadow-sm">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-lg font-bold">{place.code}</h3>
                    <p className="text-sm text-app-muted">{place.title}</p>
                  </div>
                  <span
                    className={cn(
                      'rounded-full px-2.5 py-1 text-xs font-semibold',
                      place.online ? 'bg-emerald-50 text-emerald-700' : 'bg-gray-100 text-app-muted',
                    )}
                  >
                    {place.online ? 'На связи' : 'Нет адаптера'}
                  </span>
                </div>
                <ul className="mt-3 space-y-2">
                  {people.length === 0 ? (
                    <li className="text-sm text-app-muted">Никому не выдана</li>
                  ) : (
                    people.map((person) => (
                      <li key={person.email}>
                        <button
                          type="button"
                          className="w-full rounded-2xl bg-app-bg px-3 py-2 text-left hover:bg-app-purple-soft"
                          onClick={() => fill(person)}
                        >
                          <span className="block font-semibold">{person.display_name}</span>
                          <span className="text-xs text-app-muted">
                            {person.email} · {roleLabel(person.role)}
                          </span>
                        </button>
                      </li>
                    ))
                  )}
                </ul>
              </article>
            )
          })}
        </div>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[340px_minmax(0,1fr)]">
          <form onSubmit={submit} className="space-y-3 rounded-3xl bg-white p-4 shadow-sm lg:sticky lg:top-24">
            <h3 className="font-bold">{editing ? 'Изменить доступ' : 'Выдать доступ'}</h3>
            <label className="block space-y-1 text-sm text-app-muted">
              Имя
              <input
                className="w-full rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple"
                value={name}
                onChange={(event) => setName(event.target.value)}
                placeholder="Иванова М.С."
                autoComplete="name"
              />
            </label>
            <label className="block space-y-1 text-sm text-app-muted">
              Email для входа
              <input
                className="w-full rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple read-only:opacity-70"
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="teacher@university.ru"
                autoComplete="off"
                readOnly={editing}
              />
            </label>
            <div className="space-y-1">
              <p className="text-sm text-app-muted">Роль</p>
              <div className="grid grid-cols-3 gap-1 rounded-2xl bg-app-bg p-1">
                {ROLES.map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setRole(item.id)}
                    className={cn(
                      'rounded-xl px-1 py-2 text-xs font-semibold',
                      role === item.id ? 'bg-white text-app-purple shadow-sm' : 'text-app-muted',
                    )}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>
            <fieldset className="space-y-2">
              <legend className="text-sm text-app-muted">Аудитории</legend>
              {places.map((place) => {
                const checked = roomIds.includes(place.id)
                return (
                  <label
                    key={place.id}
                    className={cn(
                      'flex cursor-pointer items-center gap-3 rounded-2xl px-3 py-2.5',
                      checked ? 'bg-app-purple-soft' : 'bg-app-bg',
                    )}
                  >
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-app-purple"
                      checked={checked}
                      onChange={() => toggleRoom(place.id)}
                    />
                    <span>
                      <span className="block text-sm font-semibold text-app-text">{place.code}</span>
                      <span className="text-xs text-app-muted">
                        {place.online ? 'Можно управлять сейчас' : 'Пока без адаптера'}
                      </span>
                    </span>
                  </label>
                )
              })}
            </fieldset>
            {error ? <p className="text-sm text-app-danger">{error}</p> : null}
            <Button type="submit" size="lg" className="w-full" disabled={busy}>
              {busy ? <Spinner className="text-white" /> : null}
              {editing ? 'Сохранить доступ' : 'Выдать доступ'}
            </Button>
            {editing ? (
              <Button type="button" variant="ghost" className="w-full" onClick={resetForm}>
                Новый человек
              </Button>
            ) : null}
          </form>

          <div className="grid gap-3 sm:grid-cols-2">
            {users.length === 0 ? (
              <div className="rounded-3xl bg-white px-5 py-8 text-sm text-app-muted shadow-sm sm:col-span-2">
                Пока никому не выдан доступ. Добавьте преподавателя слева.
              </div>
            ) : (
              users.map((user) => (
                <article key={user.email} className="rounded-3xl bg-white p-4 shadow-sm">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h3 className="font-bold">{user.display_name}</h3>
                      <p className="text-sm text-app-muted">{user.email}</p>
                    </div>
                    <span className="rounded-full bg-app-purple-soft px-2.5 py-1 text-xs font-semibold text-app-purple">
                      {roleLabel(user.role)}
                    </span>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {user.classroom_ids.length === 0 ? (
                      <span className="text-sm text-app-muted">Аудитории не выбраны</span>
                    ) : (
                      user.classroom_ids.map((id) => (
                        <span key={id} className="rounded-full bg-app-bg px-2.5 py-1 text-xs font-semibold">
                          {placesById.get(id)?.code ?? id}
                        </span>
                      ))
                    )}
                  </div>
                  <p className="mt-2 text-xs text-app-muted">
                    {user.source === 'server' ? 'Есть запись на сервере' : 'Хранится в этом браузере'}
                    {user.status === 'blocked' ? ' · заблокирован' : ''}
                  </p>
                  <div className="mt-3 flex gap-2">
                    <Button type="button" variant="soft" size="sm" onClick={() => fill(user)}>
                      Изменить
                    </Button>
                    {confirmEmail === user.email ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={busy}
                        onClick={() => void revoke(user)}
                      >
                        Отозвать
                      </Button>
                    ) : (
                      <Button type="button" variant="ghost" size="sm" onClick={() => setConfirmEmail(user.email)}>
                        Отозвать
                      </Button>
                    )}
                  </div>
                </article>
              ))
            )}
          </div>
        </div>
      )}
    </PhoneChrome>
  )
}
