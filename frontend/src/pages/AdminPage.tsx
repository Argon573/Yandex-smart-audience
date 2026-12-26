import { Check, Copy } from 'lucide-react'
import { useMemo, useState, type FormEvent } from 'react'
import { Navigate } from 'react-router-dom'

import { PhoneChrome } from '@/components/layout/PhoneChrome'
import { SegmentedTabs } from '@/components/layout/SegmentedTabs'
import { Button } from '@/components/ui/button'
import { Spinner } from '@/components/ui/spinner'
import {
  useAdminAudit,
  useAdminUsers,
  useCreateClassroom,
  useCreateUser,
  useDeleteUser,
  useResetPassword,
  useUpdateUser,
} from '@/hooks/use-admin'
import { useClassrooms } from '@/hooks/use-classrooms'
import { useSessionUser } from '@/hooks/use-session'
import { CATALOG_CLASSROOMS, classroomCode } from '@/lib/constants'
import { roleLabel } from '@/lib/session'
import { cn } from '@/lib/utils'
import type { AdminUser, PanelRole } from '@/types/admin'
import { ApiError } from '@/types/api'

const ROLES: Array<{ id: PanelRole; label: string }> = [
  { id: 'teacher', label: 'Преподаватель' },
  { id: 'operator', label: 'Оператор' },
  { id: 'admin', label: 'Администратор' },
]

export function AdminPage() {
  const session = useSessionUser()
  const usersQuery = useAdminUsers()
  const auditQuery = useAdminAudit()
  const classroomsQuery = useClassrooms()
  const createClassroom = useCreateClassroom()
  const createUser = useCreateUser()
  const updateUser = useUpdateUser()
  const deleteUser = useDeleteUser()
  const resetPassword = useResetPassword()

  const [tab, setTab] = useState<'people' | 'rooms' | 'audit'>('people')
  const [editingId, setEditingId] = useState<string | null>(null)
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [role, setRole] = useState<PanelRole>('teacher')
  const [roomIds, setRoomIds] = useState<string[]>([])
  const [yandexEnabled, setYandexEnabled] = useState(false)
  const [active, setActive] = useState(true)
  const [error, setError] = useState('')
  const [tempPassword, setTempPassword] = useState<{ email: string; password: string } | null>(null)
  const [passwordCopied, setPasswordCopied] = useState(false)
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null)
  const [newRoomName, setNewRoomName] = useState('')
  const [roomError, setRoomError] = useState('')
  const [roomNotice, setRoomNotice] = useState('')

  const rooms = useMemo(() => {
    const fromApi = classroomsQuery.data?.items ?? []
    if (fromApi.length > 0) {
      return fromApi.map((item) => ({
        id: item.id,
        code: classroomCode(item.id, item.name),
        title: item.name,
      }))
    }
    return CATALOG_CLASSROOMS.map((item) => ({
      id: item.id,
      code: item.code,
      title: item.title,
    }))
  }, [classroomsQuery.data])

  const users = usersQuery.data?.items ?? []
  const editing = users.find((user) => user.id === editingId) ?? null
  const busy =
    createUser.isPending ||
    updateUser.isPending ||
    deleteUser.isPending ||
    resetPassword.isPending

  if (session?.role !== 'admin') {
    return <Navigate to="/" replace />
  }

  async function copyTempPassword() {
    if (!tempPassword) return
    try {
      await navigator.clipboard.writeText(tempPassword.password)
      setPasswordCopied(true)
      window.setTimeout(() => setPasswordCopied(false), 2000)
    } catch {
      const field = document.getElementById('temp-password-field') as HTMLInputElement | null
      field?.select()
    }
  }

  function resetForm() {
    setEditingId(null)
    setName('')
    setEmail('')
    setRole('teacher')
    setRoomIds([])
    setYandexEnabled(false)
    setActive(true)
    setError('')
    setConfirmDeleteId(null)
  }

  function fill(user: AdminUser) {
    setEditingId(user.id)
    setName(user.display_name)
    setEmail(user.email)
    setRole(user.panel_role)
    setRoomIds(user.classroom_ids)
    setYandexEnabled(user.yandex_enabled)
    setActive(user.active)
    setError('')
    setConfirmDeleteId(null)
    setTab('people')
  }

  function toggleRoom(id: string) {
    setRoomIds((current) =>
      current.includes(id) ? current.filter((item) => item !== id) : [...current, id],
    )
  }

  async function submit(event: FormEvent) {
    event.preventDefault()
    setError('')
    setTempPassword(null)

    if (name.trim().length < 2) {
      setError('Укажите имя')
      return
    }
    if (!editing && !email.trim().includes('@')) {
      setError('Нужен email для входа')
      return
    }
    if (roomIds.length === 0 && role !== 'admin') {
      setError('Выберите хотя бы одну аудиторию')
      return
    }

    try {
      if (editing) {
        await updateUser.mutateAsync({
          userId: editing.id,
          body: {
            display_name: name.trim(),
            panel_role: role,
            yandex_enabled: yandexEnabled,
            active,
            classroom_ids: roomIds,
          },
        })
        resetForm()
      } else {
        const created = await createUser.mutateAsync({
          email: email.trim().toLowerCase(),
          display_name: name.trim(),
          panel_role: role,
          yandex_enabled: yandexEnabled,
          classroom_ids: roomIds,
        })
        setPasswordCopied(false)
        setTempPassword({ email: created.email, password: created.temporary_password })
        resetForm()
      }
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось сохранить')
    }
  }

  async function submitRoom(event: FormEvent) {
    event.preventDefault()
    setRoomError('')
    setRoomNotice('')
    const trimmed = newRoomName.trim()
    if (trimmed.length < 2) {
      setRoomError('Укажите название аудитории (минимум 2 символа)')
      return
    }
    try {
      const created = await createClassroom.mutateAsync({ name: trimmed })
      setNewRoomName('')
      setRoomNotice(
        `Аудитория «${created.name}» создана. Доступы можно выдать во вкладке «Люди».`,
      )
    } catch (cause) {
      setRoomError(cause instanceof ApiError ? cause.message : 'Не удалось создать аудиторию')
    }
  }

  async function onResetPassword(user: AdminUser) {
    setError('')
    try {
      const result = await resetPassword.mutateAsync(user.id)
      setPasswordCopied(false)
      setTempPassword({ email: user.email, password: result.temporary_password })
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось сбросить пароль')
    }
  }

  async function onDelete(user: AdminUser) {
    setError('')
    try {
      await deleteUser.mutateAsync(user.id)
      if (editingId === user.id) resetForm()
      setConfirmDeleteId(null)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Не удалось удалить')
    }
  }

  return (
    <PhoneChrome title="Доступ к аудиториям">
      <div className="mb-4 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Кто может управлять</h2>
          <p className="mt-1 max-w-2xl text-sm text-app-muted">
            Учётки и аудитории хранятся на сервере. Временный пароль показывается один раз.
          </p>
        </div>
        <div className="w-full sm:w-96">
          <SegmentedTabs
            value={tab}
            onChange={setTab}
            items={[
              { id: 'people', label: 'Люди' },
              { id: 'rooms', label: 'Аудитории' },
              { id: 'audit', label: 'Журнал' },
            ]}
          />
        </div>
      </div>

      {tempPassword ? (
        <div className="mb-4 rounded-3xl bg-app-purple-soft px-4 py-4 text-sm text-app-purple">
          <p className="font-semibold">Временный пароль для {tempPassword.email}</p>
          <p className="mt-1 text-xs opacity-80">
            Скопируйте и передайте пользователю. Повторно пароль не покажем.
          </p>
          <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center">
            <input
              id="temp-password-field"
              readOnly
              value={tempPassword.password}
              onFocus={(event) => event.currentTarget.select()}
              onClick={(event) => event.currentTarget.select()}
              className="w-full flex-1 cursor-text select-all rounded-2xl border border-app-purple/20 bg-white px-3.5 py-3 font-mono text-base tracking-wider text-app-text outline-none"
              aria-label="Временный пароль"
            />
            <Button
              type="button"
              variant="secondary"
              className="shrink-0 gap-2"
              onClick={() => void copyTempPassword()}
            >
              {passwordCopied ? <Check className="h-4 w-4" /> : <Copy className="h-4 w-4" />}
              {passwordCopied ? 'Скопировано' : 'Копировать'}
            </Button>
          </div>
          <button
            type="button"
            className="mt-3 text-xs font-semibold underline"
            onClick={() => {
              setTempPassword(null)
              setPasswordCopied(false)
            }}
          >
            Скрыть
          </button>
        </div>
      ) : null}

      {usersQuery.isError ? (
        <div className="mb-4 rounded-3xl bg-red-50 px-4 py-3 text-sm text-app-danger">
          {usersQuery.error instanceof ApiError
            ? usersQuery.error.message
            : 'Не удалось загрузить пользователей'}
        </div>
      ) : null}

      {tab === 'rooms' ? (
        <div className="space-y-4">
          <form onSubmit={submitRoom} className="rounded-3xl bg-white p-4 shadow-sm">
            <h3 className="font-bold">Новая аудитория</h3>
            <p className="mt-1 text-sm text-app-muted">
              Создаётся отдельный симулятор с тем же набором приборов. Доступы пользователям
              выдаются во вкладке «Люди».
            </p>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row">
              <input
                className="w-full flex-1 rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple"
                value={newRoomName}
                onChange={(event) => setNewRoomName(event.target.value)}
                placeholder="Аудитория 303"
                maxLength={80}
                aria-label="Название новой аудитории"
              />
              <Button
                type="submit"
                size="lg"
                className="shrink-0"
                disabled={createClassroom.isPending}
              >
                {createClassroom.isPending ? <Spinner className="text-white" /> : null}
                Создать аудиторию
              </Button>
            </div>
            {roomNotice ? <p className="mt-3 text-sm text-emerald-700">{roomNotice}</p> : null}
            {roomError ? <p className="mt-3 text-sm text-app-danger">{roomError}</p> : null}
          </form>

          <div className="grid gap-3 lg:grid-cols-2">
          {rooms.map((room) => {
            const people = users.filter(
              (user) => user.active && user.classroom_ids.includes(room.id),
            )
            return (
              <article key={room.id} className="rounded-3xl bg-white p-4 shadow-sm">
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-lg font-bold">{room.code}</h3>
                    <p className="text-sm text-app-muted">{room.title}</p>
                  </div>
                  <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-xs font-semibold text-emerald-700">
                    В каталоге
                  </span>
                </div>
                <ul className="mt-3 space-y-2">
                  {people.length === 0 ? (
                    <li className="text-sm text-app-muted">Никому не выдана</li>
                  ) : (
                    people.map((person) => (
                      <li key={person.id}>
                        <button
                          type="button"
                          className="w-full rounded-2xl bg-app-bg px-3 py-2 text-left hover:bg-app-purple-soft"
                          onClick={() => fill(person)}
                        >
                          <span className="block font-semibold">{person.display_name || person.email}</span>
                          <span className="text-xs text-app-muted">
                            {person.email} · {roleLabel(person.panel_role)}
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
        </div>
      ) : null}

      {tab === 'audit' ? (
        <div className="space-y-2">
          {auditQuery.isLoading ? (
            <div className="flex justify-center py-10">
              <Spinner className="h-6 w-6 text-app-purple" />
            </div>
          ) : (auditQuery.data?.items.length ?? 0) === 0 ? (
            <div className="rounded-3xl bg-white px-5 py-8 text-sm text-app-muted shadow-sm">
              Пока нет событий аудита.
            </div>
          ) : (
            auditQuery.data?.items.map((event) => (
              <article key={event.id} className="rounded-3xl bg-white px-4 py-3 shadow-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="font-semibold">{event.action}</p>
                  <span
                    className={cn(
                      'rounded-full px-2.5 py-1 text-xs font-semibold',
                      event.outcome === 'success'
                        ? 'bg-emerald-50 text-emerald-700'
                        : 'bg-red-50 text-app-danger',
                    )}
                  >
                    {event.outcome}
                  </span>
                </div>
                <p className="mt-1 text-sm text-app-muted">
                  {event.actor_name || event.actor_id} · {event.target_type}/{event.target_id}
                </p>
                <p className="mt-1 text-xs text-app-muted">
                  {new Date(event.occurred_at).toLocaleString('ru-RU')}
                  {event.status_code ? ` · HTTP ${event.status_code}` : ''}
                </p>
              </article>
            ))
          )}
        </div>
      ) : null}

      {tab === 'people' ? (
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
                readOnly={Boolean(editing)}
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
              {rooms.map((room) => {
                const checked = roomIds.includes(room.id)
                return (
                  <label
                    key={room.id}
                    className={cn(
                      'flex cursor-pointer items-center gap-3 rounded-2xl px-3 py-2.5',
                      checked ? 'bg-app-purple-soft' : 'bg-app-bg',
                    )}
                  >
                    <input
                      type="checkbox"
                      className="h-4 w-4 accent-app-purple"
                      checked={checked}
                      onChange={() => toggleRoom(room.id)}
                    />
                    <span>
                      <span className="block text-sm font-semibold text-app-text">{room.code}</span>
                      <span className="text-xs text-app-muted">{room.title}</span>
                    </span>
                  </label>
                )
              })}
            </fieldset>
            <label className="flex items-center justify-between rounded-2xl bg-app-bg px-3 py-3 text-sm">
              <span>Доступ к Алисе (Yandex)</span>
              <input
                type="checkbox"
                className="h-4 w-4 accent-app-purple"
                checked={yandexEnabled}
                onChange={(event) => setYandexEnabled(event.target.checked)}
              />
            </label>
            {editing ? (
              <label className="flex items-center justify-between rounded-2xl bg-app-bg px-3 py-3 text-sm">
                <span>Учётка активна</span>
                <input
                  type="checkbox"
                  className="h-4 w-4 accent-app-purple"
                  checked={active}
                  onChange={(event) => setActive(event.target.checked)}
                />
              </label>
            ) : null}
            {error ? <p className="text-sm text-app-danger">{error}</p> : null}
            <Button type="submit" size="lg" className="w-full" disabled={busy}>
              {busy ? <Spinner className="text-white" /> : null}
              {editing ? 'Сохранить' : 'Выдать доступ'}
            </Button>
            {editing ? (
              <Button type="button" variant="ghost" className="w-full" onClick={resetForm}>
                Новый человек
              </Button>
            ) : null}
          </form>

          <div className="grid gap-3 sm:grid-cols-2">
            {usersQuery.isLoading ? (
              <div className="flex justify-center py-10 sm:col-span-2">
                <Spinner className="h-6 w-6 text-app-purple" />
              </div>
            ) : users.length === 0 ? (
              <div className="rounded-3xl bg-white px-5 py-8 text-sm text-app-muted shadow-sm sm:col-span-2">
                Пока никому не выдан доступ. Создайте преподавателя слева.
              </div>
            ) : (
              users.map((user) => (
                <article key={user.id} className="rounded-3xl bg-white p-4 shadow-sm">
                  <div className="flex items-start justify-between gap-3">
                    <div>
                      <h3 className="font-bold">{user.display_name || user.email}</h3>
                      <p className="text-sm text-app-muted">{user.email}</p>
                    </div>
                    <span className="rounded-full bg-app-purple-soft px-2.5 py-1 text-xs font-semibold text-app-purple">
                      {roleLabel(user.panel_role)}
                    </span>
                  </div>
                  <div className="mt-3 flex flex-wrap gap-1.5">
                    {user.classroom_ids.length === 0 ? (
                      <span className="text-sm text-app-muted">Аудитории не выбраны</span>
                    ) : (
                      user.classroom_ids.map((id) => (
                        <span key={id} className="rounded-full bg-app-bg px-2.5 py-1 text-xs font-semibold">
                          {classroomCode(id)}
                        </span>
                      ))
                    )}
                  </div>
                  <p className="mt-2 text-xs text-app-muted">
                    {user.active ? 'Активна' : 'Отключена'}
                    {user.yandex_enabled ? ' · Алиса' : ''}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button type="button" variant="soft" size="sm" onClick={() => fill(user)}>
                      Изменить
                    </Button>
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      disabled={busy}
                      onClick={() => void onResetPassword(user)}
                    >
                      Пароль
                    </Button>
                    {confirmDeleteId === user.id ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={busy || user.email === session.email}
                        onClick={() => void onDelete(user)}
                      >
                        Удалить
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={user.email === session.email}
                        onClick={() => setConfirmDeleteId(user.id)}
                      >
                        Удалить
                      </Button>
                    )}
                  </div>
                </article>
              ))
            )}
          </div>
        </div>
      ) : null}
    </PhoneChrome>
  )
}
