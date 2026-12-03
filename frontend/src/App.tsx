import { useEffect, useState } from 'react'
import { Navigate, Route, Routes } from 'react-router-dom'

import { ClassroomPage } from '@/pages/ClassroomPage'
import { ExecutionPage } from '@/pages/ExecutionPage'
import { HomePage } from '@/pages/HomePage'
import { LoginPage } from '@/pages/LoginPage'
import { OperatorPage } from '@/pages/OperatorPage'
import { PreviewPage } from '@/pages/PreviewPage'
import { hasAuthSession } from '@/lib/api-client'

export default function App() {
  const [authenticated, setAuthenticated] = useState(hasAuthSession)

  useEffect(() => {
    const update = () => setAuthenticated(hasAuthSession())
    window.addEventListener('smart-classroom-auth-changed', update)
    return () => window.removeEventListener('smart-classroom-auth-changed', update)
  }, [])

  if (!authenticated) return <LoginPage />

  return (
    <Routes>
      <Route index element={<HomePage />} />
      <Route path="classroom/:classroomId" element={<ClassroomPage />} />
      <Route path="preview/:modeId" element={<PreviewPage />} />
      <Route path="executions/:runId" element={<ExecutionPage />} />
      <Route path="operator" element={<OperatorPage />} />
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  )
}
