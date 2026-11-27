import { useEffect, useId, useRef } from 'react'

const ICON_PATHS = {
  home: 'M3 10.5 12 3l9 7.5V21a1 1 0 0 1-1 1h-5v-7H9v7H4a1 1 0 0 1-1-1z',
  students: 'M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7m13 9v-1a4 4 0 0 0-3-3.87M16 3.13a3.5 3.5 0 0 1 0 6.75',
  fees: 'M4 4h16v16H4zM8 9h8M8 13h8M8 17h5',
  payments: 'M2 6h20v12H2zM2 10h20M6 15h4',
  reports: 'M4 20V10M10 20V4M16 20v-7M22 20H2',
  setup: 'M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6m7.4-3a7.4 7.4 0 0 0-.1-1.2l2.1-1.6-2-3.5-2.5 1a7.3 7.3 0 0 0-2-1.2L14.5 2h-5l-.4 2.5a7.3 7.3 0 0 0-2 1.2l-2.5-1-2 3.5 2.1 1.6a7.4 7.4 0 0 0 0 2.4l-2.1 1.6 2 3.5 2.5-1a7.3 7.3 0 0 0 2 1.2l.4 2.5h5l.4-2.5a7.3 7.3 0 0 0 2-1.2l2.5 1 2-3.5-2.1-1.6c.1-.4.1-.8.1-1.2',
  academic: 'M2 9 12 4l10 5-10 5zM6 11v5c3 2 9 2 12 0v-5',
  staff: 'M12 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8m-8 10a8 8 0 0 1 16 0',
  log: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  search: 'M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16m10 2-4.35-4.35',
  print: 'M6 9V2h12v7M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5a2 2 0 0 1-2 2h-2M6 14h12v8H6z',
  key: 'M15 7a4 4 0 1 1-3.87 5H3v4h3v-2h2v2h3.13A4 4 0 0 1 15 7',
  logout: 'M9 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h4m7 14 5-5-5-5m5 5H9',
  help: 'M12 22a10 10 0 1 0 0-20 10 10 0 0 0 0 20m-2.5-13a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14m0 3h.01',
  check: 'M20 6 9 17l-5-5',
  eye: 'M1 12s4-8 11-8 11 8 11 8-4 8-11 8S1 12 1 12m11 3a3 3 0 1 0 0-6 3 3 0 0 0 0 6',
  eyeOff: 'M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 3.19M1 1l22 22',
}

export function Icon({ name, size = 18 }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={ICON_PATHS[name]} />
    </svg>
  )
}

export function Modal({ title, onClose, children, footer, wide = false, busy = false }) {
  const titleId = useId()
  const dialogRef = useRef(null)

  useEffect(() => {
    const dialog = dialogRef.current
    dialog?.querySelector('input, select, textarea, button:not(.btn-close)')?.focus()
    function onKey(event) {
      if (event.key === 'Escape' && !busy) onClose()
    }
    document.addEventListener('keydown', onKey)
    document.body.classList.add('modal-open-lock')
    return () => {
      document.removeEventListener('keydown', onKey)
      document.body.classList.remove('modal-open-lock')
    }
  }, [onClose, busy])

  return (
    <div className="app-modal-backdrop" role="presentation" onMouseDown={(event) => {
      if (event.target === event.currentTarget && !busy) onClose()
    }}>
      <div
        ref={dialogRef}
        className={`app-modal${wide ? ' app-modal-wide' : ''}`}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
      >
        <div className="app-modal-header">
          <h2 id={titleId}>{title}</h2>
          <button type="button" className="btn-close" aria-label="Close" onClick={onClose} disabled={busy} />
        </div>
        <div className="app-modal-body">{children}</div>
        {footer && <div className="app-modal-footer">{footer}</div>}
      </div>
    </div>
  )
}

export function FormModal({ title, onClose, onSubmit, submitLabel, busy, error, children, wide, danger = false }) {
  return (
    <Modal title={title} onClose={onClose} busy={busy} wide={wide}>
      <form onSubmit={onSubmit} noValidate={false}>
        {error && <div className="alert alert-danger" role="alert">{error}</div>}
        {children}
        <div className="app-modal-actions">
          <button type="button" className="btn btn-light" onClick={onClose} disabled={busy}>Cancel</button>
          <button type="submit" className={`btn ${danger ? 'btn-danger' : 'btn-primary'}`} disabled={busy}>
            {busy ? 'Please wait…' : submitLabel}
          </button>
        </div>
      </form>
    </Modal>
  )
}

export function Field({ label, hint, children, className = 'col-12' }) {
  const id = useId()
  const child = typeof children === 'function' ? children(id) : children
  return (
    <div className={className}>
      <label className="form-label" htmlFor={id}>{label}</label>
      {child}
      {hint && <div className="form-text">{hint}</div>}
    </div>
  )
}

const BADGES = {
  ACTIVE: ['Active', 'success'],
  INACTIVE: ['Inactive', 'secondary'],
  GRADUATED: ['Graduated', 'info'],
  SUSPENDED: ['Suspended', 'warning'],
  VOIDED: ['Cancelled', 'danger'],
  RECEIVED: ['Received', 'success'],
  REVERSED: ['Reversed', 'danger'],
  PAID: ['Paid', 'success'],
  PARTIALLY_PAID: ['Part paid', 'warning'],
  UNPAID: ['Unpaid', 'secondary'],
  ARCHIVED: ['Archived', 'secondary'],
  LOCKED: ['Locked', 'danger'],
}

export function StatusBadge({ status }) {
  const [label, tone] = BADGES[status] ?? [status, 'secondary']
  return <span className={`status-badge status-${tone}`}>{label}</span>
}

export function EmptyState({ title, children, action }) {
  return (
    <div className="empty-state">
      <p className="empty-state-title">{title}</p>
      {children && <p className="empty-state-text">{children}</p>}
      {action}
    </div>
  )
}

export function Loading({ label = 'Loading…' }) {
  return (
    <div className="loading-state" role="status">
      <span className="spinner-border spinner-border-sm" aria-hidden="true" /> {label}
    </div>
  )
}

export function SearchBox({ value, onChange, placeholder, label }) {
  return (
    <div className="search-box">
      <Icon name="search" size={16} />
      <input
        className="form-control"
        type="search"
        aria-label={label ?? placeholder}
        placeholder={placeholder}
        value={value}
        maxLength={100}
        onChange={(event) => onChange(event.target.value)}
      />
    </div>
  )
}

