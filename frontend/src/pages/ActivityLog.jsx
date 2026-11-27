import { useCallback, useEffect, useState } from 'react'
import { apiRequest, listFrom } from '../api'
import { formatDateTime } from '../format'
import { useLoader } from '../hooks'
import { EmptyState, Loading, SearchBox } from '../ui'

const ACTIONS = [
  ['', 'All activity'],
  ['LOGIN', 'Signed in'],
  ['LOGIN_FAILED', 'Failed sign-in'],
  ['ACCOUNT_LOCKED', 'Account locked'],
  ['ACCOUNT_UNLOCKED', 'Account unlocked'],
  ['LOGOUT', 'Signed out'],
  ['PASSWORD_CHANGED', 'Password changed'],
  ['CREATE', 'Created'],
  ['UPDATE', 'Updated'],
  ['DELETE', 'Deleted'],
  ['VOID', 'Cancelled / reversed'],
]
const LABELS = Object.fromEntries(ACTIONS)
const WARNING_ACTIONS = new Set(['LOGIN_FAILED', 'ACCOUNT_LOCKED', 'DELETE', 'VOID'])

function ActivityLog() {
  const [action, setAction] = useState('')
  const [search, setSearch] = useState('')
  const [debounced, setDebounced] = useState('')

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(search.trim()), 350)
    return () => clearTimeout(timer)
  }, [search])

  const loader = useCallback(async () => {
    const params = new URLSearchParams()
    if (action) params.set('action', action)
    if (debounced) params.set('search', debounced)
    return listFrom(await apiRequest(`/audit-log/?${params}`))
  }, [action, debounced])
  const { data, loading, error } = useLoader(loader)
  const entries = data ?? []

  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      <div className="toolbar">
        <div className="toolbar-filters">
          <SearchBox value={search} onChange={setSearch} placeholder="Search user, description or IP address" />
          <select className="form-select" aria-label="Filter by activity" value={action} onChange={(event) => setAction(event.target.value)}>
            {ACTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
      </div>
      <section className="panel panel-flush">
        {loading && !data ? <Loading /> : entries.length === 0 ? (
          <EmptyState title="No activity found" />
        ) : (
          <div className="table-responsive">
            <table className="table data-table mb-0">
              <thead><tr><th>When</th><th>Who</th><th>What</th><th>Details</th><th>IP address</th></tr></thead>
              <tbody>
                {entries.map((entry) => (
                  <tr key={entry.id}>
                    <td className="text-nowrap">{formatDateTime(entry.created_at)}</td>
                    <td>{entry.actor_username || '—'}</td>
                    <td className={WARNING_ACTIONS.has(entry.action) ? 'text-danger' : ''}>
                      {LABELS[entry.action] ?? entry.action}
                      {entry.object_type && <div className="cell-sub">{entry.object_type}</div>}
                    </td>
                    <td>{entry.summary}</td>
                    <td className="text-nowrap">{entry.ip_address || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="table-footnote">Showing the latest {entries.length} entries. Entries can never be edited or deleted.</p>
      </section>
    </div>
  )
}

export default ActivityLog
