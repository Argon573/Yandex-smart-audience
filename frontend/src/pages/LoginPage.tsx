import { type FormEvent, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { Button } from '@/components/ui/button'
import { apiRequest, storeAuthTokens, type AuthTokens } from '@/lib/api-client'
import { loginHomePath, type SessionUser } from '@/lib/session'

type LoginResponse = AuthTokens & {
  user: { id: string; email?: string; display_name: string; role: string }
}

export function LoginPage() {
  const navigate = useNavigate()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const tokens = await apiRequest<LoginResponse>('/api/v1/auth/login', {
        method: 'POST',
        body: { email, password },
      })
      storeAuthTokens(tokens)
      const me = await apiRequest<SessionUser>('/api/v1/auth/me')
      storeAuthTokens(tokens, {
        id: me.id,
        email: me.email,
        display_name: me.display_name || me.email,
        role: me.role,
        classroom_ids: me.classroom_ids ?? [],
        scopes: me.scopes,
      })
      navigate(loginHomePath(me.role), { replace: true })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Не удалось выполнить вход.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="app-shell flex min-h-screen items-center justify-center px-4 py-10">
      <div className="grid w-full max-w-5xl items-center gap-8 lg:grid-cols-[1.1fr_0.9fr]">
        <section className="hidden px-2 lg:block">
          <p className="text-sm font-semibold uppercase tracking-[0.18em] text-app-purple">
            Яндекс · Умная аудитория
          </p>
          <h1 className="mt-3 text-4xl font-bold leading-tight">
            Цифровой контур занятия для преподавателя и оператора
          </h1>
          <p className="mt-4 max-w-lg text-base text-app-muted">
            Режимы, предпросмотр изменений, управление устройствами и выдача доступа к аудиториям.
          </p>
        </section>

        <section className="w-full rounded-3xl bg-white p-6 shadow-sm md:p-8">
          <p className="text-sm font-medium text-app-purple">Панель управления</p>
          <h2 className="mt-1 text-2xl font-bold">Умная аудитория</h2>
          <p className="mt-2 text-sm text-app-muted">
            Войдите учётной записью с сервера. Администратор управляет доступами, преподаватель —
            аудиториями из своего списка.
          </p>

          <form className="mt-6 space-y-4" onSubmit={submit}>
            <label className="block space-y-1.5 text-sm text-app-muted">
              Email
              <input
                className="w-full rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple"
                type="email"
                autoComplete="username"
                placeholder="name@university.ru"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
              />
            </label>
            <label className="block space-y-1.5 text-sm text-app-muted">
              Пароль
              <input
                className="w-full rounded-2xl border border-app-border bg-app-bg px-3.5 py-3 text-app-text outline-none focus:border-app-purple"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                required
              />
            </label>
            {error ? <p className="rounded-2xl bg-red-50 p-3 text-sm text-app-danger">{error}</p> : null}
            <Button className="w-full" size="lg" type="submit" disabled={busy}>
              {busy ? 'Входим…' : 'Войти'}
            </Button>
          </form>
        </section>
      </div>
    </div>
  )
}
