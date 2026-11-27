import { useCallback, useState } from 'react'
import { apiRequest, listFrom } from '../api'
import { useLoader, useNotice, useSubmit } from '../hooks'
import { EmptyState, Field, FormModal, Loading, StatusBadge } from '../ui'
import useAuth from '../useAuth'

const RESOURCES = {
  sessions: {
    tab: '1. Sessions',
    singular: 'session',
    endpoint: '/academic-sessions/',
    hint: 'An intake period such as 2026–2030.',
    fields: [
      { name: 'name', label: 'Session name', placeholder: '2026-2030', maxLength: 30 },
      { name: 'start_year', label: 'Start year', type: 'number', min: 1950, max: 2100 },
      { name: 'end_year', label: 'End year', type: 'number', min: 1951, max: 2110 },
    ],
    columns: [['Start', (row) => row.start_year], ['End', (row) => row.end_year]],
  },
  semesters: {
    tab: '2. Semesters',
    singular: 'semester',
    endpoint: '/semesters/',
    hint: 'The semesters inside a session.',
    fields: [
      { name: 'name', label: 'Semester name', placeholder: 'Fall 2026', maxLength: 50 },
      { name: 'number', label: 'Semester number', type: 'number', min: 1, max: 20 },
      { name: 'academic_session', label: 'Session', type: 'select', source: 'sessions' },
    ],
    columns: [['No.', (row) => row.number], ['Session', (row, lookup) => lookup('sessions', row.academic_session)]],
  },
  departments: {
    tab: '3. Departments',
    singular: 'department',
    endpoint: '/departments/',
    hint: 'Faculties or departments that run programs.',
    fields: [
      { name: 'name', label: 'Department name', placeholder: 'Computer Science', maxLength: 150 },
      { name: 'code', label: 'Short code', placeholder: 'CS', maxLength: 20 },
    ],
    columns: [['Code', (row) => row.code]],
  },
  programs: {
    tab: '4. Programs',
    singular: 'program',
    endpoint: '/programs/',
    hint: 'Degree programs students enrol in.',
    fields: [
      { name: 'name', label: 'Program name', placeholder: 'BS Computer Science', maxLength: 150 },
      { name: 'code', label: 'Short code', placeholder: 'BSCS', maxLength: 20 },
      { name: 'department', label: 'Department', type: 'select', source: 'departments' },
      { name: 'duration_years', label: 'Duration (years)', type: 'number', min: 1, max: 10 },
    ],
    columns: [['Code', (row) => row.code], ['Department', (row, lookup) => lookup('departments', row.department)], ['Years', (row) => row.duration_years]],
  },
}

async function loadAll() {
  const entries = await Promise.all(
    Object.entries(RESOURCES).map(async ([key, resource]) => [key, listFrom(await apiRequest(resource.endpoint))]),
  )
  return Object.fromEntries(entries)
}

function RecordForm({ resource, record, records, onClose, onSaved }) {
  const [values, setValues] = useState(() =>
    Object.fromEntries([
      ...resource.fields.map((field) => [field.name, record?.[field.name] ?? '']),
      ['is_active', record?.is_active ?? true],
    ]),
  )
  const { busy, error, run } = useSubmit()

  async function submit(event) {
    event.preventDefault()
    const body = Object.fromEntries(
      Object.entries(values).map(([key, value]) => {
        const field = resource.fields.find((item) => item.name === key)
        return [key, field && ['number', 'select'].includes(field.type) ? Number(value) : value]
      }),
    )
    const saved = await run(() =>
      apiRequest(record ? `${resource.endpoint}${record.id}/` : resource.endpoint, {
        method: record ? 'PATCH' : 'POST',
        body,
      }),
    )
    if (saved) onSaved(`${saved.name} saved.`)
  }

  return (
    <FormModal title={`${record ? 'Edit' : 'Add'} ${resource.singular}`} onClose={onClose} onSubmit={submit} submitLabel="Save" busy={busy} error={error}>
      <div className="row g-3">
        {resource.fields.map((field) => (
          <Field key={field.name} label={field.label} className={field.type === 'number' ? 'col-md-6' : 'col-12'}>
            {(id) => field.type === 'select' ? (
              <select id={id} className="form-select" required value={values[field.name]} onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}>
                <option value="">Choose…</option>
                {records[field.source].map((option) => <option key={option.id} value={option.id}>{option.name}</option>)}
              </select>
            ) : (
              <input
                id={id}
                className="form-control"
                type={field.type ?? 'text'}
                required
                min={field.min}
                max={field.max}
                maxLength={field.maxLength}
                placeholder={field.placeholder}
                value={values[field.name]}
                onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}
              />
            )}
          </Field>
        ))}
        <div className="col-12 form-check ms-1">
          <input id="record-active" className="form-check-input" type="checkbox" checked={values.is_active} onChange={(event) => setValues((current) => ({ ...current, is_active: event.target.checked }))} />
          <label className="form-check-label" htmlFor="record-active">Active (shown in drop-down lists)</label>
        </div>
      </div>
    </FormModal>
  )
}

function AcademicSetup() {
  const { isSuperAdmin } = useAuth()
  const loader = useCallback(() => loadAll(), [])
  const { data, loading, error, reload } = useLoader(loader)
  const notice = useNotice()
  const [tab, setTab] = useState('sessions')
  const [editing, setEditing] = useState(null)

  if (loading && !data) return <Loading label="Loading academic setup…" />
  const records = data ?? { sessions: [], semesters: [], departments: [], programs: [] }
  const resource = RESOURCES[tab]
  const rows = records[tab]
  const lookup = (source, id) => records[source].find((item) => item.id === id)?.name ?? '—'

  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice.element}

      <div className="toolbar">
        <div className="tabs" role="tablist" aria-label="Academic records">
          {Object.entries(RESOURCES).map(([key, item]) => (
            <button key={key} type="button" role="tab" aria-selected={tab === key} className={`tab${tab === key ? ' active' : ''}`} onClick={() => setTab(key)}>
              {item.tab} <span className="tab-count">{records[key].length}</span>
            </button>
          ))}
        </div>
        {isSuperAdmin && (
          <button type="button" className="btn btn-primary" onClick={() => setEditing({ record: null })}>Add {resource.singular}</button>
        )}
      </div>

      <section className="panel panel-flush">
        <p className="panel-hint">{resource.hint}{!isSuperAdmin && ' Only a Super Admin can make changes.'}</p>
        {rows.length === 0 ? (
          <EmptyState title={`No ${resource.singular}s yet`} />
        ) : (
          <div className="table-responsive">
            <table className="table data-table table-hover mb-0">
              <thead><tr><th>Name</th>{resource.columns.map(([label]) => <th key={label}>{label}</th>)}<th>Status</th></tr></thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.id}>
                    <td>{isSuperAdmin ? <button type="button" className="link-button" onClick={() => setEditing({ record: row })}>{row.name}</button> : row.name}</td>
                    {resource.columns.map(([label, render]) => <td key={label}>{render(row, lookup)}</td>)}
                    <td><StatusBadge status={row.is_active ? 'ACTIVE' : 'INACTIVE'} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {editing && (
        <RecordForm
          key={tab}
          resource={resource}
          record={editing.record}
          records={records}
          onClose={() => setEditing(null)}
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

export default AcademicSetup
