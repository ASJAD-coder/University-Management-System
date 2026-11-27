import { lazy, Suspense, useState } from 'react'
import { NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom'
import './App.css'
import { changePassword } from './api'
import LoginPage from './LoginPage'
import ProtectedRoute, { SuperAdminRoute } from './ProtectedRoute'
import { useSubmit } from './hooks'
import { Field, FormModal, Icon, Loading } from './ui'
import useAuth from './useAuth'

const Dashboard = lazy(() => import('./pages/Dashboard'))
const Students = lazy(() => import('./pages/Students'))
const StudentFees = lazy(() => import('./pages/StudentFees'))
const Payments = lazy(() => import('./pages/Payments'))
const Reports = lazy(() => import('./pages/Reports'))
const FeeStructure = lazy(() => import('./pages/FeeStructure'))
const AcademicSetup = lazy(() => import('./pages/AcademicSetup'))
const StaffAccounts = lazy(() => import('./pages/StaffAccounts'))
const ActivityLog = lazy(() => import('./pages/ActivityLog'))
const VoucherPrint = lazy(() => import('./pages/VoucherPrint'))

const NAVIGATION = [
  {
    heading: 'Daily work',
    items: [
      { label: 'Dashboard', path: '/', icon: 'home', help: 'A quick overview of fees collected and still outstanding.' },
      { label: 'Students', path: '/students', icon: 'students', help: 'Find students and view their records.' },
      { label: 'Student Fees', path: '/student-fees', icon: 'fees', help: 'Choose a student to assign their fee package, plan installments and issue vouchers.' },
      { label: 'Payments', path: '/payments', icon: 'payments', help: 'Record money received against a fee voucher.' },
      { label: 'Reports', path: '/reports', icon: 'reports', help: 'Collection totals and the list of unpaid vouchers.' },
    ],
  },
  {
    heading: 'Setup',
    items: [
      { label: 'Fee Structure', path: '/fee-structure', icon: 'setup', help: 'Fee types and the fee package charged to each program.' },
      { label: 'Academic Setup', path: '/academic-setup', icon: 'academic', help: 'Academic sessions, semesters, departments and programs.' },
      { label: 'Staff Accounts', path: '/staff', icon: 'staff', superAdminOnly: true, help: 'Create staff logins, reset passwords and unlock locked accounts.' },
      { label: 'Activity Log', path: '/activity-log', icon: 'log', superAdminOnly: true, help: 'A permanent record of every sign-in and change made in the system.' },
    ],
  },
]

const ALL_ITEMS = NAVIGATION.flatMap((group) => group.items)

function ChangePasswordDialog({ onClose }) {
  const [values, setValues] = useState({ current_password: '', new_password: '', confirm_password: '' })
  const [done, setDone] = useState(false)
  const { busy, error, run } = useSubmit()

  async function submit(event) {
    event.preventDefault()
    const ok = await run(async () => {
      await changePassword(values)
      return true
    })
    if (ok) setDone(true)
  }

  if (done) {
    return (
      <FormModal title="Password changed" onClose={onClose} onSubmit={(event) => { event.preventDefault(); onClose() }} submitLabel="Close">
        <p className="mb-0">Your password was changed. Any other device signed in with your account has been signed out.</p>
      </FormModal>
    )
  }

  const update = (name) => (event) => setValues((current) => ({ ...current, [name]: event.target.value }))
  return (
    <FormModal title="Change your password" onClose={onClose} onSubmit={submit} submitLabel="Change password" busy={busy} error={error}>
      <div className="row g-3">
        <Field label="Current password">
          {(id) => <input id={id} className="form-control" type="password" autoComplete="current-password" required maxLength={256} value={values.current_password} onChange={update('current_password')} />}
        </Field>
        <Field label="New password" hint="At least 10 characters. Avoid common words and personal details.">
          {(id) => <input id={id} className="form-control" type="password" autoComplete="new-password" required minLength={10} maxLength={256} value={values.new_password} onChange={update('new_password')} />}
        </Field>
        <Field label="Repeat new password">
          {(id) => <input id={id} className="form-control" type="password" autoComplete="new-password" required minLength={10} maxLength={256} value={values.confirm_password} onChange={update('confirm_password')} />}
        </Field>
      </div>
    </FormModal>
  )
}

function Layout() {
  const location = useLocation()
  const { user, isSuperAdmin, signOut } = useAuth()
  const [menuOpen, setMenuOpen] = useState(false)
  const [passwordDialog, setPasswordDialog] = useState(false)
  const [signOutError, setSignOutError] = useState('')

  const active =
    ALL_ITEMS.find((item) => item.path !== '/' && location.pathname.startsWith(item.path)) ??
    ALL_ITEMS[0]

  async function handleSignOut() {
    setSignOutError('')
    try {
      await signOut()
    } catch (error) {
      setSignOutError(error.message || 'Unable to sign out. Please try again.')
    }
  }

  const displayName = user?.first_name || user?.username

  return (
    <div className="app-shell">
      <aside className="app-sidebar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">U</div>
          <div>
            <p className="brand-name">University Accounts</p>
            <p className="brand-caption">Fee management system</p>
          </div>
        </div>
        <nav className="app-navigation" aria-label="Main navigation">
          {NAVIGATION.map((group) => {
            const items = group.items.filter((item) => !item.superAdminOnly || isSuperAdmin)
            return (
              <div className="navigation-group" key={group.heading}>
                <p className="navigation-heading">{group.heading}</p>
                {items.map((item) => (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    end={item.path === '/'}
                    className={({ isActive }) => `navigation-link${isActive ? ' active' : ''}`}
                  >
                    <Icon name={item.icon} />
                    <span>{item.label}</span>
                  </NavLink>
                ))}
              </div>
            )
          })}
        </nav>
      </aside>

      <div className="app-main">
        <header className="app-header">
          <div>
            <h1>{active.label}</h1>
            <p className="page-help">{active.help}</p>
          </div>
          <div className="account-menu">
            <button
              type="button"
              className="account-button"
              aria-expanded={menuOpen}
              aria-haspopup="menu"
              aria-label="Account menu"
              onClick={() => setMenuOpen((current) => !current)}
            >
              <span className="account-avatar" aria-hidden="true">{displayName?.charAt(0).toUpperCase()}</span>
              <span className="account-text">
                <span className="account-name">{displayName}</span>
                <span className="account-role">{isSuperAdmin ? 'Super Admin' : 'Accountant'}</span>
              </span>
            </button>
            {menuOpen && (
              <div className="account-dropdown" role="menu" onMouseLeave={() => setMenuOpen(false)}>
                <button type="button" role="menuitem" onClick={() => { setMenuOpen(false); setPasswordDialog(true) }}>
                  <Icon name="key" size={16} /> Change password
                </button>
                <button type="button" role="menuitem" onClick={handleSignOut}>
                  <Icon name="logout" size={16} /> Sign out
                </button>
              </div>
            )}
          </div>
        </header>

        <main className="content-area">
          {signOutError && <div className="alert alert-danger" role="alert">{signOutError}</div>}
          <Suspense fallback={<Loading />}>
            <Outlet />
          </Suspense>
        </main>
      </div>
      {passwordDialog && <ChangePasswordDialog onClose={() => setPasswordDialog(false)} />}
    </div>
  )
}

function App() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={<ProtectedRoute />}>
        <Route
          path="/vouchers/:voucherId/print"
          element={<Suspense fallback={<Loading />}><VoucherPrint /></Suspense>}
        />
        <Route element={<Layout />}>
          <Route index element={<Dashboard />} />
          <Route path="students" element={<Students />} />
          <Route path="student-fees" element={<StudentFees />} />
          <Route path="student-fees/:studentId" element={<StudentFees />} />
          <Route path="payments" element={<Payments />} />
          <Route path="reports" element={<Reports />} />
          <Route path="fee-structure" element={<FeeStructure />} />
          <Route path="academic-setup" element={<AcademicSetup />} />
          <Route element={<SuperAdminRoute />}>
            <Route path="staff" element={<StaffAccounts />} />
            <Route path="activity-log" element={<ActivityLog />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Route>
      </Route>
    </Routes>
  )
}

export default App
