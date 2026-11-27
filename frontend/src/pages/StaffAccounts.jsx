import { useCallback, useState } from 'react'
import { apiRequest, listFrom } from '../api'
import { formatDateTime, fullName } from '../format'
import { useLoader, useNotice, useSubmit } from '../hooks'
import { EmptyState, Field, FormModal, Loading, StatusBadge } from '../ui'
import useAuth from '../useAuth'

const ROLES = [
  ['ACCOUNTANT', 'Accountant — records fees and payments'],
  ['SUPER_ADMIN', 'Super Admin — full control, including setup and staff'],
]

function StaffForm({ record, isSelf, onClose, onSaved }) {
  const [values, setValues] = useState({
    username: record?.username ?? '',
    first_name: record?.first_name ?? '',
    last_name: record?.last_name ?? '',
    email: record?.email ?? '',
    role: record?.role ?? 'ACCOUNTANT',
    is_active: record?.is_active ?? true,
    password: '',
  })
  const { busy, error, run } = useSubmit()
  const unlock = useSubmit()
  const [unlocked, setUnlocked] = useState(false)
  const set = (name) => (event) => setValues((current) => ({ ...current, [name]: event.target.value }))

  async function submit(event) {
    event.preventDefault()
    const body = { ...values }
    if (!body.password) delete body.password
    if (record) delete body.username
    const saved = await run(() =>
      apiRequest(record ? `/staff/${record.id}/` : '/staff/', { method: record ? 'PATCH' : 'POST', body }),
    )
    if (saved) onSaved(`${saved.username} saved.${values.password && record ? ' Their new password works immediately and their other sessions were signed out.' : ''}`)
  }

  async function doUnlock() {
    const result = await unlock.run(() => apiRequest(`/staff/${record.id}/unlock/`, { method: 'POST', body: {} }))
    if (result) setUnlocked(true)
  }

  return (
    <FormModal title={record ? `Edit ${record.username}` : 'Add staff member'} onClose={onClose} onSubmit={submit} submitLabel="Save" busy={busy} error={error || unlock.error}>
      {record?.is_locked && !unlocked && (
        <div className="alert alert-warning d-flex justify-content-between align-items-center gap-2">
          <span>This account is locked after too many wrong passwords.</span>
          <button type="button" className="btn btn-sm btn-warning" disabled={unlock.busy} onClick={doUnlock}>Unlock now</button>
        </div>
      )}
      {unlocked && <div className="alert alert-success">Account unlocked. They can sign in again.</div>}
      <div className="row g-3">
        <Field label="Username" hint={record ? 'Usernames cannot be changed.' : 'Used to sign in. Letters, numbers and @ . + - _ only.'}>
          {(id) => <input id={id} className="form-control" required disabled={Boolean(record)} maxLength={150} autoComplete="off" value={values.username} onChange={set('username')} />}
        </Field>
        <Field label="First name" className="col-md-6">
          {(id) => <input id={id} className="form-control" maxLength={150} value={values.first_name} onChange={set('first_name')} />}
        </Field>
        <Field label="Last name" className="col-md-6">
          {(id) => <input id={id} className="form-control" maxLength={150} value={values.last_name} onChange={set('last_name')} />}
        </Field>
        <Field label="Email (optional)">
          {(id) => <input id={id} className="form-control" type="email" maxLength={254} value={values.email} onChange={set('email')} />}
        </Field>
        <Field label="Role" hint={isSelf ? 'You cannot change your own role.' : null}>
          {(id) => (
            <select id={id} className="form-select" disabled={isSelf} value={values.role} onChange={set('role')}>
              {ROLES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          )}
        </Field>
        <Field
          label={record ? 'New password (leave empty to keep the current one)' : 'Temporary password'}
          hint="At least 10 characters. Ask the person to change it after their first sign-in."
        >
          {(id) => <input id={id} className="form-control" type="password" autoComplete="new-password" required={!record} minLength={10} maxLength={256} value={values.password} onChange={set('password')} />}
        </Field>
        <div className="col-12 form-check ms-1">
          <input id="staff-active" className="form-check-input" type="checkbox" disabled={isSelf} checked={values.is_active} onChange={(event) => setValues((current) => ({ ...current, is_active: event.target.checked }))} />
          <label className="form-check-label" htmlFor="staff-active">Account is active (can sign in)</label>
        </div>
      </div>
    </FormModal>
  )
}

function StaffAccounts() {
  const { user } = useAuth()
  const loader = useCallback(async () => listFrom(await apiRequest('/staff/')), [])
  const { data, loading, error, reload } = useLoader(loader)
  const notice = useNotice()
  const [editing, setEditing] = useState(null)

  if (loading && !data) return <Loading label="Loading staff…" />
  const staff = data ?? []

  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice.element}
      <div className="toolbar">
        <p className="text-secondary mb-0">Deactivate staff who leave instead of deleting them, so their history stays intact.</p>
        <button type="button" className="btn btn-primary" onClick={() => setEditing({ record: null })}>Add staff member</button>
      </div>
      <section className="panel panel-flush">
        {staff.length === 0 ? <EmptyState title="No staff accounts" /> : (
          <div className="table-responsive">
            <table className="table data-table table-hover mb-0">
              <thead><tr><th>Name</th><th>Role</th><th>Status</th><th>Last sign in</th></tr></thead>
              <tbody>
                {staff.map((member) => (
                  <tr key={member.id} className={member.is_active ? '' : 'row-muted'}>
                    <td>
                      <button type="button" className="link-button" onClick={() => setEditing({ record: member })}>{fullName(member) || member.username}</button>
                      <div className="cell-sub">{member.username}{member.id === user.id && ' (you)'}</div>
                    </td>
                    <td>{member.role === 'SUPER_ADMIN' ? 'Super Admin' : 'Accountant'}</td>
                    <td><StatusBadge status={member.is_locked ? 'LOCKED' : member.is_active ? 'ACTIVE' : 'INACTIVE'} /></td>
                    <td>{member.last_login ? formatDateTime(member.last_login) : 'Never'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
      {editing && (
        <StaffForm
          record={editing.record}
          isSelf={editing.record?.id === user.id}
          onClose={() => { setEditing(null); reload() }}
          onSaved={(message) => {
            setEditing(null)
            notice.success(message)
            reload()
          }}
        />
      )}
    </div>
  )
}

export default StaffAccounts
