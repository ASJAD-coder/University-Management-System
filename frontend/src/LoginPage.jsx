import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { Icon } from './ui'
import useAuth from './useAuth'

function LoginPage() {
  const { user, status, sessionExpired, signIn } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [capsLock, setCapsLock] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [attemptsLeft, setAttemptsLeft] = useState(null)
  const [lockedUntil, setLockedUntil] = useState(null)
  const [now, setNow] = useState(() => Date.now())

  useEffect(() => {
    if (!lockedUntil) return undefined
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [lockedUntil])

  const secondsLocked = lockedUntil ? Math.max(Math.ceil((lockedUntil - now) / 1000), 0) : 0
  const locked = secondsLocked > 0

  if (status === 'loading') {
    return (
      <main className="auth-screen">
        <div className="text-secondary" role="status">Checking your session…</div>
      </main>
    )
  }
  if (user) return <Navigate to="/" replace />

  async function handleSubmit(event) {
    event.preventDefault()
    if (locked) return
    setError('')
    setAttemptsLeft(null)
    setSubmitting(true)
    try {
      await signIn({ username: username.trim(), password })
    } catch (requestError) {
      setPassword('')
      const retryAfter = requestError.data?.retry_after_seconds
      if (requestError.status === 429 && retryAfter) {
        setLockedUntil(Date.now() + retryAfter * 1000)
        setNow(Date.now())
      }
      setAttemptsLeft(requestError.data?.attempts_remaining ?? null)
      setError(requestError.message || 'Unable to sign in.')
    } finally {
      setSubmitting(false)
    }
  }

  const minutes = Math.floor(secondsLocked / 60)
  const seconds = String(secondsLocked % 60).padStart(2, '0')

  return (
    <main className="auth-screen">
      <div className="auth-layout">
      <section className="auth-intro" aria-labelledby="intro-title">
        <div className="auth-wordmark"><span className="auth-brand-mark"><Icon name="academic" size={26} /></span><span>University<span className="auth-wordmark-sub">ACCOUNT MANAGEMENT</span></span></div>
        <div className="auth-intro-content">
          <span className="auth-pill"><span className="auth-status-dot" /> THE STAFF WORKSPACE</span>
          <h2 id="intro-title">A clearer view.<br /><span>A better campus.</span></h2>
          <p>Bring student accounts, payments, and university finances together in one thoughtfully connected workspace.</p>
          <div className="auth-workspace-preview" aria-label="Workspace features">
            <div className="auth-preview-heading"><span className="auth-preview-icon"><Icon name="academic" size={24} /></span><div><strong>Everything, connected.</strong><span>Your campus. One workspace.</span></div><span className="auth-preview-check"><Icon name="check" /></span></div>
            <div className="auth-feature"><Icon name="students" /><span>Student accounts</span><span>Organized</span></div>
            <div className="auth-feature"><Icon name="payments" /><span>Fees & payments</span><span>In sync</span></div>
            <div className="auth-feature"><Icon name="reports" /><span>Financial reports</span><span>At a glance</span></div>
          </div>
        </div>
        <p className="auth-intro-footer">Built for the people behind every student’s journey.</p>
      </section>
      <section className="auth-card" aria-labelledby="login-title">
        <div className="auth-login-icon" aria-hidden="true"><Icon name="key" size={25} /></div>
        <p className="auth-eyebrow">WELCOME BACK</p>
        <h1 id="login-title">Your campus awaits.</h1>
        <p className="auth-description">Sign in to your staff account to continue.</p>

        {sessionExpired && !error && (
          <div className="alert alert-warning" role="alert">
            You were signed out after 30 minutes of inactivity. Please sign in again.
          </div>
        )}
        {locked ? (
          <div className="alert alert-danger" role="alert">
            <strong>Account temporarily locked.</strong> Too many wrong passwords were entered.
            You can try again in <strong>{minutes}:{seconds}</strong>, or ask an administrator to unlock it.
          </div>
        ) : error && (
          <div className="alert alert-danger" role="alert">
            {error}
            {attemptsLeft !== null && attemptsLeft > 0 && (
              <div className="small mt-1">
                {attemptsLeft} {attemptsLeft === 1 ? 'attempt' : 'attempts'} left before the account is locked for 15 minutes.
              </div>
            )}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          <div className="mb-3">
            <label className="form-label" htmlFor="username">Username</label>
            <input
              className="form-control form-control-lg"
              id="username"
              name="username"
              placeholder="Enter your username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck="false"
              maxLength={150}
              required
              autoFocus
              value={username}
              onChange={(event) => setUsername(event.target.value)}
            />
          </div>
          <div className="mb-4">
            <label className="form-label" htmlFor="password">Password</label>
            <div className="input-group">
              <input
                className="form-control form-control-lg"
                id="password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                placeholder="Enter your password"
                autoComplete="current-password"
                maxLength={256}
                required
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                onKeyUp={(event) => setCapsLock(event.getModifierState?.('CapsLock') ?? false)}
              />
              <button
                className="btn btn-outline-secondary"
                type="button"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                onClick={() => setShowPassword((current) => !current)}
              >
                <Icon name={showPassword ? 'eyeOff' : 'eye'} />
              </button>
            </div>
            {capsLock && <div className="form-text text-warning-emphasis">Caps Lock is on.</div>}
          </div>
          <button className="btn btn-primary btn-lg w-100" type="submit" disabled={submitting || locked}>
            {submitting ? 'Signing in…' : 'Sign in to workspace'} <span aria-hidden="true">→</span>
          </button>
        </form>
        <p className="auth-footnote"><strong>Need help signing in?</strong><br />Ask a Super Admin to reset your password from Staff Accounts.</p>
        <div className="auth-access-note"><Icon name="key" size={14} /> Authorized staff access only</div>
      </section>
      </div>
    </main>
  )
}

export default LoginPage
