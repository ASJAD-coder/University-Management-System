import { Navigate, Outlet, useLocation } from 'react-router-dom'
import useAuth from './useAuth'

export function SuperAdminRoute() {
  const { isSuperAdmin } = useAuth()
  return isSuperAdmin ? <Outlet /> : <Navigate to="/" replace />
}

function ProtectedRoute() {
  const { user, status, error, refreshUser } = useAuth()
  const location = useLocation()

  if (status === 'loading') {
    return (
      <main className="auth-screen">
        <div className="text-secondary" role="status">Checking your session…</div>
      </main>
    )
  }

  if (status === 'error') {
    return (
      <main className="auth-screen">
        <section className="auth-card" role="alert">
          <h1>Cannot connect</h1>
          <p className="auth-description">{error}</p>
          <button className="btn btn-primary w-100" onClick={refreshUser} type="button">
            Try again
          </button>
        </section>
      </main>
    )
  }

  return user ? <Outlet /> : <Navigate to="/login" replace state={{ from: location }} />
}

export default ProtectedRoute
