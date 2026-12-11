import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'

import { AdminPage } from '@/pages/AdminPage'
import { ClassroomPage } from '@/pages/ClassroomPage'
import { ExecutionPage } from '@/pages/ExecutionPage'
import { HomePage } from '@/pages/HomePage'
import { LoginPage } from '@/pages/LoginPage'
import { OperatorPage } from '@/pages/OperatorPage'
import { PreviewPage } from '@/pages/PreviewPage'
import { useSessionUser } from '@/hooks/use-session'
import { apiRequest, hasAuthSession } from '@/lib/api-client'
import { storeSessionUser, type SessionUser } from '@/lib/session'

export default function App() {
  const [authenticated, setAuthenticated] = useState(hasAuthSession)
  const session = useSessionUser()

  useEffect(() => {
    const update = () => setAuthenticated(hasAuthSession())
    window.addEventListener('smart-classroom-auth-changed', update)
    return () => window.removeEventListener('smart-classroom-auth-changed', update)
  }, [])

  useEffect(() => {
    if (!authenticated) return
    void apiRequest<SessionUser>('/api/v1/auth/me')
      .then((user) =>
        storeSessionUser({
          id: user.id,
          email: user.email,
          display_name: user.display_name || user.email,
          role: user.role,
          classroom_ids: user.classroom_ids ?? [],
          scopes: user.scopes,
        }),
      )
      .catch(() => undefined)
  }, [authenticated])

  if (!authenticated) return <LoginPage />

  const isAdmin = session?.role === 'admin'
  const home = isAdmin ? <AdminPage /> : <HomePage />

  return (
    <Routes>
      <Route index element={home} />
      <Route path="places" element={<HomePage />} />
      <Route
        path="admin"
        element={isAdmin ? <AdminPage /> : <Navigate to="/" replace />}
      />
      <Route path="classroom/:classroomId" element={<ClassroomPage />} />
      <Route path="classroom/:classroomId/preview/:modeId" element={<PreviewPage />} />
      <Route path="preview/:modeId" element={<Navigate to="/" replace />} />
      <Route path="executions/:runId" element={<ExecutionPage />} />
      <Route path="operator" element={<OperatorPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
