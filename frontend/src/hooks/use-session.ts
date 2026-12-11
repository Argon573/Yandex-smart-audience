import { useEffect, useState } from 'react'

import { getSessionUser, type SessionUser } from '@/lib/session'

export function useSessionUser(): SessionUser | null {
  const [user, setUser] = useState(getSessionUser)

  useEffect(() => {
    const update = () => setUser(getSessionUser())
    window.addEventListener('smart-classroom-auth-changed', update)
    return () => window.removeEventListener('smart-classroom-auth-changed', update)
  }, [])

  return user
}
