import { useCallback, useState } from 'react'
import { apiRequest, listFrom } from '../api'
import { money } from '../format'
import { useLoader, useNotice, useSubmit } from '../hooks'
import { EmptyState, Field, FormModal, Loading, Modal, StatusBadge } from '../ui'
import useAuth from '../useAuth'

async function loadStructure() {
  const [components, packages, programs, sessions] = await Promise.all([
    apiRequest('/fee-components/'),
    apiRequest('/fee-packages/'),
    apiRequest('/programs/'),
    apiRequest('/academic-sessions/'),
  ])
  return {
    components: listFrom(components),
    packages: listFrom(packages),
    programs: listFrom(programs).filter((item) => item.is_active),
    sessions: listFrom(sessions),
  }
}

function ComponentForm({ record, onClose, onSaved }) {
  const [values, setValues] = useState({
    name: record?.name ?? '',
    code: record?.code ?? '',
    description: record?.description ?? '',
    is_active: record?.is_active ?? true,
  })
  const { busy, error, run } = useSubmit()
  async function submit(event) {
    event.preventDefault()
    const saved = await run(() =>
      apiRequest(record ? `/fee-components/${record.id}/` : '/fee-components/', {
        method: record ? 'PATCH' : 'POST',
        body: values,
      }),
    )
    if (saved) onSaved(`Fee type “${saved.name}” saved.`)
  }
  const set = (name) => (event) => setValues((current) => ({ ...current, [name]: event.target.value }))
  return (
    <FormModal title={record ? 'Edit fee type' : 'Add fee type'} onClose={onClose} onSubmit={submit} submitLabel="Save" busy={busy} error={error}>
      <div className="row g-3">
        <Field label="Name" className="col-md-8" hint="For example Tuition Fee, Admission Fee, Library Fee">
          {(id) => <input id={id} className="form-control" required maxLength={150} value={values.name} onChange={set('name')} />}
        </Field>
        <Field label="Short code" className="col-md-4">
          {(id) => <input id={id} className="form-control text-uppercase" required maxLength={30} value={values.code} onChange={set('code')} />}
        </Field>
        <Field label="Description (optional)">
          {(id) => <textarea id={id} className="form-control" rows={2} value={values.description} onChange={set('description')} />}
        </Field>
        <div className="col-12 form-check ms-1">
          <input id="component-active" className="form-check-input" type="checkbox" checked={values.is_active} onChange={(event) => setValues((current) => ({ ...current, is_active: event.target.checked }))} />
          <label className="form-check-label" htmlFor="component-active">In use (can be added to packages)</label>
        </div>
      </div>
    </FormModal>
  )
}

function PackageForm({ record, lookups, onClose, onSaved }) {
  const [values, setValues] = useState({
    name: record?.name ?? '',
    program: record ? String(record.program) : '',
    academic_session: record ? String(record.academic_session) : '',
    description: record?.description ?? '',
  })
  const { busy, error, run } = useSubmit()
  async function submit(event) {
    event.preventDefault()
    const saved = await run(() =>
      apiRequest(record ? `/fee-packages/${record.id}/` : '/fee-packages/', {
        method: record ? 'PATCH' : 'POST',
        body: { ...values, program: Number(values.program), academic_session: Number(values.academic_session) },
      }),
    )
    if (saved) onSaved(saved)
  }
  const set = (name) => (event) => setValues((current) => ({ ...current, [name]: event.target.value }))
  return (
    <FormModal title={record ? 'Edit package' : 'Add fee package'} onClose={onClose} onSubmit={submit} submitLabel="Save" busy={busy} error={error}>
      <div className="row g-3">
        <Field label="Package name" hint="For example: BS Computer Science – Regular">
          {(id) => <input id={id} className="form-control" required maxLength={150} value={values.name} onChange={set('name')} />}
        </Field>
        <Field label="Program" className="col-md-6">
          {(id) => (
            <select id={id} className="form-select" required disabled={Boolean(record)} value={values.program} onChange={set('program')}>
              <option value="">Choose a program</option>
              {lookups.programs.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          )}
        </Field>
        <Field label="Academic session" className="col-md-6">
          {(id) => (
            <select id={id} className="form-select" required disabled={Boolean(record)} value={values.academic_session} onChange={set('academic_session')}>
              <option value="">Choose a session</option>
              {lookups.sessions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          )}
        </Field>
        <Field label="Description (optional)">
          {(id) => <textarea id={id} className="form-control" rows={2} value={values.description} onChange={set('description')} />}
        </Field>
      </div>
    </FormModal>
  )
}

function PackageDetails({ pkg, components, canEdit, onClose, onChanged, onEdit }) {
  const loader = useCallback(async () => listFrom(await apiRequest(`/fee-package-items/?fee_package=${pkg.id}`)), [pkg.id])
  const { data, loading, error, reload } = useLoader(loader)
  const [adding, setAdding] = useState({ fee_component: '', amount: '' })
  const [confirmArchive, setConfirmArchive] = useState(false)
  const action = useSubmit()
  const items = data ?? []
  const editable = canEdit && pkg.is_active
  const available = components.filter((item) => item.is_active && !items.some((row) => row.fee_component === item.id))
  const total = items.reduce((sum, item) => sum + Number(item.amount), 0)

  async function addItem(event) {
    event.preventDefault()
    const ok = await action.run(async () => {
      await apiRequest('/fee-package-items/', {
        method: 'POST',
        body: { fee_package: pkg.id, fee_component: Number(adding.fee_component), amount: adding.amount },
      })
      return true
    })
    if (ok) {
      setAdding({ fee_component: '', amount: '' })
      reload()
      onChanged()
    }
  }

  async function removeItem(item) {
    const ok = await action.run(async () => {
      await apiRequest(`/fee-package-items/${item.id}/`, { method: 'DELETE' })
      return true
    })
    if (ok) {
      reload()
      onChanged()
    }
  }

  async function archive() {
    const ok = await action.run(async () => {
      await apiRequest(`/fee-packages/${pkg.id}/`, { method: 'PATCH', body: { is_active: false } })
      return true
    })
    if (ok) onChanged(`“${pkg.name}” was archived.`, true)
  }

  if (confirmArchive) {
    return (
      <FormModal title={`Archive “${pkg.name}”?`} onClose={() => setConfirmArchive(false)} onSubmit={(event) => { event.preventDefault(); archive() }} submitLabel="Archive package" busy={action.busy} error={action.error} danger>
        <p className="mb-0">An archived package can no longer be assigned or changed. Students already assigned to it keep their fees.</p>
      </FormModal>
    )
  }

  return (
    <Modal
      title={pkg.name}
      onClose={onClose}
      wide
      footer={editable && (
        <>
          <button type="button" className="btn btn-outline-danger me-auto" onClick={() => setConfirmArchive(true)}>Archive</button>
          <button type="button" className="btn btn-light" onClick={onEdit}>Edit details</button>
        </>
      )}
    >
      <p className="text-secondary">{pkg.program_name} · {pkg.academic_session_name} {!pkg.is_active && <StatusBadge status="ARCHIVED" />}</p>
      {(error || action.error) && <div className="alert alert-danger">{error || action.error}</div>}
      {loading && !data ? <Loading /> : (
        <table className="table mb-3">
          <thead><tr><th>Fee</th><th className="text-end">Amount</th>{editable && <th aria-label="Actions" />}</tr></thead>
          <tbody>
            {items.length === 0 && <tr><td colSpan={3} className="text-secondary">No fees added yet.</td></tr>}
            {items.map((item) => (
              <tr key={item.id}>
                <td>{item.fee_component_name}</td>
                <td className="text-end">{money(item.amount)}</td>
                {editable && (
                  <td className="text-end">
                    <button type="button" className="btn btn-sm btn-link text-danger" disabled={action.busy} onClick={() => removeItem(item)}>Remove</button>
                  </td>
                )}
              </tr>
            ))}
            <tr className="fw-semibold"><td>Total</td><td className="text-end">{money(total)}</td>{editable && <td />}</tr>
          </tbody>
        </table>
      )}
      {editable && (
        <form className="row g-2 align-items-end" onSubmit={addItem}>
          <Field label="Add a fee" className="col-md-6">
            {(id) => (
              <select id={id} className="form-select" required value={adding.fee_component} onChange={(event) => setAdding((current) => ({ ...current, fee_component: event.target.value }))}>
                <option value="">{available.length ? 'Choose fee type' : 'All fee types already added'}</option>
                {available.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            )}
          </Field>
          <Field label="Amount (PKR)" className="col-md-4">
            {(id) => <input id={id} className="form-control" type="number" min="0" step="0.01" required value={adding.amount} onChange={(event) => setAdding((current) => ({ ...current, amount: event.target.value }))} />}
          </Field>
          <div className="col-md-2">
            <button type="submit" className="btn btn-primary w-100" disabled={action.busy || !available.length}>Add</button>
          </div>
        </form>
      )}
    </Modal>
  )
}

function FeeStructure() {
  const { isSuperAdmin } = useAuth()
  const loader = useCallback(() => loadStructure(), [])
  const { data, loading, error, reload } = useLoader(loader)
  const notice = useNotice()
  const [dialog, setDialog] = useState(null)
  const [showArchived, setShowArchived] = useState(false)

  if (loading && !data) return <Loading label="Loading fee structure…" />
  const lookups = data ?? { components: [], packages: [], programs: [], sessions: [] }
  const packages = lookups.packages.filter((item) => showArchived || item.is_active)
  const close = () => setDialog(null)
  const saved = (message) => {
    setDialog(null)
    notice.success(message)
    reload()
  }

  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice.element}
      {!isSuperAdmin && (
        <div className="alert alert-info mb-0">You can view the fee structure. Only a Super Admin can change fee amounts.</div>
      )}

      <div className="two-column two-column-wide-right">
        <section className="panel panel-flush">
          <div className="panel-header">
            <h2>Fee types</h2>
            {isSuperAdmin && <button type="button" className="btn btn-sm btn-primary" onClick={() => setDialog({ type: 'component' })}>Add fee type</button>}
          </div>
          {lookups.components.length === 0 ? (
            <EmptyState title="No fee types yet">Add the kinds of fees you charge, such as Tuition or Admission.</EmptyState>
          ) : (
            <table className="table data-table table-hover mb-0">
              <tbody>
                {lookups.components.map((item) => (
                  <tr key={item.id}>
                    <td>
                      {isSuperAdmin ? (
                        <button type="button" className="link-button" onClick={() => setDialog({ type: 'component', record: item })}>{item.name}</button>
                      ) : item.name}
                      <div className="cell-sub">{item.code}</div>
                    </td>
                    <td className="text-end">{!item.is_active && <StatusBadge status="INACTIVE" />}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>

        <section className="panel panel-flush">
          <div className="panel-header">
            <h2>Fee packages</h2>
            <div className="d-flex gap-2 align-items-center">
              <label className="small text-secondary d-flex gap-1 align-items-center">
                <input type="checkbox" checked={showArchived} onChange={(event) => setShowArchived(event.target.checked)} /> Show archived
              </label>
              {isSuperAdmin && <button type="button" className="btn btn-sm btn-primary" onClick={() => setDialog({ type: 'package' })}>Add package</button>}
            </div>
          </div>
          {packages.length === 0 ? (
            <EmptyState title="No fee packages yet">A package is the list of fees charged to students of one program in one session.</EmptyState>
          ) : (
            <div className="table-responsive">
              <table className="table data-table table-hover mb-0">
                <thead><tr><th>Package</th><th>Session</th><th className="text-end">Total</th><th /></tr></thead>
                <tbody>
                  {packages.map((item) => (
                    <tr key={item.id} className={item.is_active ? '' : 'row-muted'}>
                      <td>
                        <button type="button" className="link-button" onClick={() => setDialog({ type: 'details', record: item })}>{item.name}</button>
                        <div className="cell-sub">{item.program_name}</div>
                      </td>
                      <td>{item.academic_session_name}</td>
                      <td className="text-end">{money(item.total_amount)}</td>
                      <td className="text-end">{!item.is_active && <StatusBadge status="ARCHIVED" />}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {dialog?.type === 'component' && <ComponentForm record={dialog.record} onClose={close} onSaved={saved} />}
      {dialog?.type === 'package' && (
        <PackageForm
          record={dialog.record}
          lookups={lookups}
          onClose={close}
          onSaved={(pkg) => {
            notice.success(`Package “${pkg.name}” saved.${dialog.record ? '' : ' Now add its fees.'}`)
            reload()
            setDialog({ type: 'details', record: pkg })
          }}
        />
      )}
      {dialog?.type === 'details' && (
        <PackageDetails
          pkg={dialog.record}
          components={lookups.components}
          canEdit={isSuperAdmin}
          onClose={close}
          onEdit={() => setDialog({ type: 'package', record: dialog.record })}
          onChanged={(message, closeAfter) => {
            reload()
            if (message) notice.success(message)
            if (closeAfter) close()
          }}
        />
      )}
    </div>
  )
}

export default FeeStructure
