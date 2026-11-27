import { useCallback, useEffect, useMemo, useState } from 'react'
import { ApiError, getCurrentUser, login, logout } from './api'
import AuthContext from './authContext'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [status, setStatus] = useState('loading')
  const [error, setError] = useState('')
  const [sessionExpired, setSessionExpired] = useState(false)

  const loadUser = useCallback(async () => {
    try {
      const currentUser = await getCurrentUser()
      setUser(currentUser)
      setSessionExpired(false)
      setStatus('ready')
      return currentUser
    } catch (requestError) {
      setUser(null)
      setError(requestError.message || 'Unable to verify your session.')
      setStatus('error')
      return null
    }
  }, [])

  useEffect(() => {
    let active = true
    getCurrentUser()
      .then((currentUser) => {
        if (!active) return
        setUser(currentUser)
        setSessionExpired(false)
        setStatus('ready')
      })
      .catch((requestError) => {
        if (!active) return
        setUser(null)
        setError(requestError.message || 'Unable to verify your session.')
        setStatus('error')
      })

    return () => {
      active = false
    }
  }, [])

  const refreshUser = useCallback(() => {
    setStatus('loading')
    setError('')
    return loadUser()
  }, [loadUser])

  useEffect(() => {
    function handleSessionExpired() {
      setUser(null)
      setSessionExpired(true)
    }
    window.addEventListener('session-expired', handleSessionExpired)
    return () => window.removeEventListener('session-expired', handleSessionExpired)
  }, [])

  const signIn = useCallback(async (credentials) => {
    const authenticatedUser = await login(credentials)
    setUser(authenticatedUser)
    setSessionExpired(false)
    return authenticatedUser
  }, [])

  const signOut = useCallback(async () => {
    try {
      await logout()
      setUser(null)
      setSessionExpired(false)
    } catch (requestError) {
      if (requestError instanceof ApiError && [401, 403].includes(requestError.status)) {
        setUser(null)
        setSessionExpired(true)
      }
      throw requestError
    }
  }, [])

  const value = useMemo(
    () => ({
      user,
      status,
      error,
      sessionExpired,
      isSuperAdmin: user?.role === 'SUPER_ADMIN',
      isAccountant: user?.role === 'ACCOUNTANT',
      signIn,
      signOut,
      refreshUser,
    }),
    [user, status, error, sessionExpired, signIn, signOut, refreshUser],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
