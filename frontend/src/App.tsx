import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'

import { AdminPage } from '@/pages/AdminPage'
import { ClassroomPage } from '@/pages/ClassroomPage'
import { ExecutionPage } from '@/pages/ExecutionPage'
import { HomePage } from '@/pages/HomePage'
import { LoginPage } from '@/pages/LoginPage'
import { OperatorPage } from '@/pages/OperatorPage'
import { PreviewPage } from '@/pages/PreviewPage'
import { apiRequest, hasAuthSession } from '@/lib/api-client'
import { getSessionUser, storeSessionUser, type SessionUser } from '@/lib/session'
import { useSessionUser } from '@/hooks/use-session'

export default function App() {
  const [authenticated, setAuthenticated] = useState(hasAuthSession)
  const session = useSessionUser()

  useEffect(() => {
    const update = () => setAuthenticated(hasAuthSession())
    window.addEventListener('smart-classroom-auth-changed', update)
    return () => window.removeEventListener('smart-classroom-auth-changed', update)
  }, [])

  useEffect(() => {
    if (!authenticated || getSessionUser()) return
    void apiRequest<SessionUser>('/api/v1/auth/me')
      .then((user) => storeSessionUser(user))
      .catch(() => undefined)
  }, [authenticated])

  if (!authenticated) return <LoginPage />

  const home = session?.role === 'admin' ? <AdminPage /> : <HomePage />

  return (
    <Routes>
      <Route index element={home} />
      <Route path="places" element={<HomePage />} />
      <Route path="admin" element={<AdminPage />} />
      <Route path="classroom/:classroomId" element={<ClassroomPage />} />
      <Route path="preview/:modeId" element={<PreviewPage />} />
      <Route path="executions/:runId" element={<ExecutionPage />} />
      <Route path="operator" element={<OperatorPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
