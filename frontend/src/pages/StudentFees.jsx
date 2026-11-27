import { useCallback, useMemo, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { apiRequest, listFrom } from '../api'
import { formatDate, fullName, matches, money, plural, todayIso } from '../format'
import { useLoader, useNotice, useSubmit } from '../hooks'
import { EmptyState, Field, FormModal, Icon, Loading, Modal, SearchBox, StatusBadge } from '../ui'
import useAuth from '../useAuth'

function shiftDate(iso, { days = 0, months = 0 }) {
  const [year, month, day] = iso.split('-').map(Number)
  const date = new Date(year, month - 1 + months, day + days)
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60000)
  return local.toISOString().slice(0, 10)
}

function splitAmount(total, parts) {
  const cents = Math.round(Number(total) * 100)
  const base = Math.floor(cents / parts)
  return Array.from({ length: parts }, (_, index) =>
    ((index === parts - 1 ? cents - base * (parts - 1) : base) / 100).toFixed(2),
  )
}

function StudentPicker() {
  const navigate = useNavigate()
  const loader = useCallback(async () => listFrom(await apiRequest('/students/')), [])
  const { data, loading, error } = useLoader(loader)
  const [query, setQuery] = useState('')
  const students = data ?? []
  const visible = students.filter((student) =>
    matches(query, student.student_id, student.first_name, student.last_name),
  )

  if (loading && !data) return <Loading label="Loading students…" />
  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      <section className="panel">
        <div className="panel-header"><h2>Which student?</h2></div>
        <SearchBox value={query} onChange={setQuery} placeholder="Type a name or student ID" />
        <div className="picker-list">
          {visible.slice(0, 50).map((student) => (
            <button key={student.id} type="button" className="picker-item" onClick={() => navigate(`/student-fees/${student.id}`)}>
              <span>
                <strong>{fullName(student)}</strong>
                <span className="cell-sub">{student.student_id}</span>
              </span>
              <StatusBadge status={student.status} />
            </button>
          ))}
          {visible.length === 0 && (
            <EmptyState title={students.length ? 'No student matches your search' : 'No students yet'}>
              {!students.length && 'Students must be added on the Students page first.'}
            </EmptyState>
          )}
        </div>
      </section>
    </div>
  )
}

async function loadAccount(studentId) {
  const student = await apiRequest(`/students/${studentId}/`)
  const [assignments, vouchers, payments, programs, sessions] = await Promise.all([
    apiRequest(`/student-fee-assignments/?student=${student.id}`),
    apiRequest(`/vouchers/?student=${student.id}`),
    apiRequest(`/payments/?voucher__student=${student.id}`),
    apiRequest('/programs/'),
    apiRequest('/academic-sessions/'),
  ])
  const assignmentList = listFrom(assignments)
  const active = assignmentList.find((item) => item.status === 'ACTIVE') ?? null
  const installments = active
    ? listFrom(await apiRequest(`/installments/?student_fee_assignment=${active.id}`))
    : []
  return {
    student,
    active,
    pastAssignments: assignmentList.filter((item) => item.status !== 'ACTIVE'),
    installments,
    vouchers: listFrom(vouchers),
    payments: listFrom(payments),
    programName: listFrom(programs).find((item) => item.id === student.program)?.name ?? '—',
    sessionName: listFrom(sessions).find((item) => item.id === student.academic_session)?.name ?? '—',
  }
}

function AssignPackageDialog({ student, onClose, onDone }) {
  const loader = useCallback(async () => {
    const packages = listFrom(
      await apiRequest(`/fee-packages/?program=${student.program}&academic_session=${student.academic_session}&is_active=true`),
    )
    const items = await Promise.all(
      packages.map((item) => apiRequest(`/fee-package-items/?fee_package=${item.id}`).then(listFrom)),
    )
    return packages.map((item, index) => ({ ...item, items: items[index] }))
  }, [student])
  const { data, loading, error: loadError } = useLoader(loader)
  const [packageId, setPackageId] = useState('')
  const [notes, setNotes] = useState('')
  const { busy, error, run } = useSubmit()
  const packages = data ?? []
  const chosen = packages.find((item) => String(item.id) === packageId)
  const total = chosen?.items.reduce((sum, item) => sum + Number(item.amount), 0) ?? 0

  async function submit(event) {
    event.preventDefault()
    const created = await run(() =>
      apiRequest('/student-fee-assignments/', {
        method: 'POST',
        body: { student: student.id, fee_package: Number(packageId), notes },
      }),
    )
    if (created) onDone(created)
  }

  return (
    <FormModal title="Assign fee package" onClose={onClose} onSubmit={submit} submitLabel="Assign package" busy={busy} error={error || loadError}>
      {loading && !data ? <Loading /> : packages.length === 0 ? (
        <EmptyState title="No fee package available">
          There is no active fee package for this student’s program and session. Create one under Fee Structure first.
        </EmptyState>
      ) : (
        <div className="row g-3">
          <Field label="Fee package">
            {(id) => (
              <select id={id} className="form-select" required value={packageId} onChange={(event) => setPackageId(event.target.value)}>
                <option value="">Choose a package</option>
                {packages.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
              </select>
            )}
          </Field>
          {chosen && (
            <div className="col-12">
              <table className="table table-sm mb-0">
                <tbody>
                  {chosen.items.map((item) => (
                    <tr key={item.id}><td>{item.fee_component_name}</td><td className="text-end">{money(item.amount)}</td></tr>
                  ))}
                  <tr className="fw-semibold"><td>Total</td><td className="text-end">{money(total)}</td></tr>
                </tbody>
              </table>
              {chosen.items.length === 0 && <p className="text-danger small mb-0">This package has no fees yet and cannot be assigned.</p>}
            </div>
          )}
          <Field label="Notes (optional)">
            {(id) => <textarea id={id} className="form-control" rows={2} maxLength={1000} value={notes} onChange={(event) => setNotes(event.target.value)} />}
          </Field>
        </div>
      )}
    </FormModal>
  )
}

function InstallmentDialog({ assignment, installments, onClose, onDone }) {
  const scheduled = installments.reduce((sum, item) => sum + Number(item.amount), 0)
  const remaining = Math.max(Number(assignment.total_fee) - scheduled, 0)
  const nextNumber = installments.reduce((max, item) => Math.max(max, item.installment_number), 0) + 1
  const [mode, setMode] = useState('single')
  const [count, setCount] = useState(2)
  const [amount, setAmount] = useState(remaining.toFixed(2))
  const [issueDate, setIssueDate] = useState(todayIso())
  const [dueDate, setDueDate] = useState(shiftDate(todayIso(), { days: 14 }))
  const { busy, error, setError, run } = useSubmit()

  async function submit(event) {
    event.preventDefault()
    if (dueDate < issueDate) {
      setError('The due date cannot be before the issue date.')
      return
    }
    const parts = mode === 'split' ? splitAmount(remaining, count) : [amount]
    const created = await run(async () => {
      for (const [index, partAmount] of parts.entries()) {
        try {
          await apiRequest('/installments/', {
            method: 'POST',
            body: {
              student_fee_assignment: assignment.id,
              installment_number: nextNumber + index,
              amount: partAmount,
              voucher_issue_date: shiftDate(issueDate, { months: index }),
              due_date: shiftDate(dueDate, { months: index }),
            },
          })
        } catch (requestError) {
          if (index > 0) requestError.message = `${index} of ${parts.length} installments were added. ${requestError.message}`
          throw requestError
        }
      }
      return parts.length
    })
    if (created) onDone(created)
  }

  return (
    <FormModal title="Add installments" onClose={onClose} onSubmit={submit} submitLabel="Add" busy={busy} error={error}>
      <p className="text-secondary">
        Still to schedule: <strong>{money(remaining)}</strong> of {money(assignment.total_fee)}.
      </p>
      <div className="segmented mb-3" role="radiogroup" aria-label="How to add">
        <label><input type="radio" name="mode" checked={mode === 'single'} onChange={() => setMode('single')} /> One installment</label>
        <label><input type="radio" name="mode" checked={mode === 'split'} onChange={() => setMode('split')} /> Split into monthly parts</label>
      </div>
      <div className="row g-3">
        {mode === 'single' ? (
          <Field label="Amount (PKR)" className="col-md-12">
            {(id) => <input id={id} className="form-control" type="number" min="0.01" max={remaining} step="0.01" required value={amount} onChange={(event) => setAmount(event.target.value)} />}
          </Field>
        ) : (
          <Field label="Number of monthly installments" className="col-md-12" hint={`Each about ${money(remaining / count)}. Later installments are one month apart.`}>
            {(id) => <input id={id} className="form-control" type="number" min="2" max="12" step="1" required value={count} onChange={(event) => setCount(Math.min(Math.max(Number(event.target.value) || 2, 2), 12))} />}
          </Field>
        )}
        <Field label={mode === 'split' ? 'First voucher issue date' : 'Voucher issue date'} className="col-md-6">
          {(id) => <input id={id} className="form-control" type="date" required value={issueDate} onChange={(event) => setIssueDate(event.target.value)} />}
        </Field>
        <Field label={mode === 'split' ? 'First due date' : 'Due date'} className="col-md-6">
          {(id) => <input id={id} className="form-control" type="date" required min={issueDate} value={dueDate} onChange={(event) => setDueDate(event.target.value)} />}
        </Field>
      </div>
    </FormModal>
  )
}

function VoucherDialog({ voucher, canCancel, onClose, onCancelled }) {
  const [reason, setReason] = useState('')
  const [confirming, setConfirming] = useState(false)
  const { busy, error, run } = useSubmit()
  const hasPayments = Number(voucher.amount_paid) > 0

  async function cancel(event) {
    event.preventDefault()
    const updated = await run(() =>
      apiRequest(`/vouchers/${voucher.id}/void/`, { method: 'POST', body: { void_reason: reason } }),
    )
    if (updated) onCancelled(updated)
  }

  if (confirming) {
    return (
      <FormModal title={`Cancel voucher ${voucher.voucher_number}`} onClose={onClose} onSubmit={cancel} submitLabel="Cancel voucher" busy={busy} error={error} danger>
        <p>A cancelled voucher stays in the records but can no longer be paid. You can then issue a new voucher for the same installment.</p>
        <Field label="Reason (required)">
          {(id) => <textarea id={id} className="form-control" rows={3} required minLength={3} maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} />}
        </Field>
      </FormModal>
    )
  }

  return (
    <Modal
      title={`Voucher ${voucher.voucher_number}`}
      onClose={onClose}
      footer={
        <>
          {canCancel && !voucher.is_void && (
            <button type="button" className="btn btn-outline-danger me-auto" disabled={hasPayments} title={hasPayments ? 'Vouchers with payments cannot be cancelled' : undefined} onClick={() => setConfirming(true)}>
              Cancel voucher
            </button>
          )}
          <Link className="btn btn-primary" to={`/vouchers/${voucher.id}/print`} target="_blank" rel="noopener">
            <Icon name="print" size={16} /> Print
          </Link>
        </>
      }
    >
      <dl className="detail-list">
        <dt>Status</dt><dd><StatusBadge status={voucher.payment_status} /></dd>
        <dt>Amount</dt><dd>{money(voucher.amount_due)}</dd>
        <dt>Paid</dt><dd>{money(voucher.amount_paid)}</dd>
        <dt>Balance</dt><dd>{money(voucher.balance)}</dd>
        <dt>Issued</dt><dd>{formatDate(voucher.issue_date)}</dd>
        <dt>Due</dt><dd>{formatDate(voucher.due_date)}</dd>
        {voucher.is_void && <><dt>Cancel reason</dt><dd>{voucher.void_reason}</dd></>}
      </dl>
      {canCancel && hasPayments && !voucher.is_void && (
        <p className="small text-secondary mb-0">This voucher has payments, so it cannot be cancelled. Reverse the payment first on the Payments page.</p>
      )}
    </Modal>
  )
}

function FeeAccount({ studentId }) {
  const { isSuperAdmin } = useAuth()
  const loader = useCallback(() => loadAccount(studentId), [studentId])
  const { data, loading, error, reload } = useLoader(loader)
  const notice = useNotice()
  const [dialog, setDialog] = useState(null)
  const issuing = useSubmit()

  const activeVouchers = useMemo(() => (data?.vouchers ?? []).filter((item) => !item.is_void), [data])

  if (loading && !data) return <Loading label="Loading fee account…" />
  if (error && !data) {
    return (
      <div className="page-stack">
        <div className="alert alert-danger" role="alert">{error}</div>
        <Link to="/student-fees">Choose another student</Link>
      </div>
    )
  }

  const { student, active, installments, payments, pastAssignments } = data
  const voucherFor = (installment) => activeVouchers.find((item) => item.installment === installment.id)
  const totals = activeVouchers.reduce(
    (sum, item) => ({ issued: sum.issued + Number(item.amount_due), paid: sum.paid + Number(item.amount_paid), balance: sum.balance + Number(item.balance) }),
    { issued: 0, paid: 0, balance: 0 },
  )
  const scheduled = installments.reduce((sum, item) => sum + Number(item.amount), 0)
  const unscheduled = active ? Number(active.total_fee) - scheduled : 0

  async function issueVoucher(installment) {
    const created = await issuing.run(() =>
      apiRequest('/vouchers/', { method: 'POST', body: { installment: installment.id } }),
    )
    if (created) {
      notice.success(`Voucher ${created.voucher_number} issued. Use Print to give it to the student.`)
      reload()
    }
  }

  async function cancelAssignment() {
    const updated = await issuing.run(() =>
      apiRequest(`/student-fee-assignments/${active.id}/void/`, { method: 'POST', body: {} }),
    )
    setDialog(null)
    if (updated) {
      notice.success('The fee package assignment was cancelled.')
      reload()
    }
  }

  const done = (message) => {
    setDialog(null)
    notice.success(message)
    reload()
  }

  return (
    <div className="page-stack">
      {notice.element}
      {issuing.error && !dialog && <div className="alert alert-danger" role="alert">{issuing.error}</div>}

      <section className="student-banner">
        <div>
          <p className="student-banner-name">{fullName(student)} <StatusBadge status={student.status} /></p>
          <p className="student-banner-meta">{student.student_id} · {data.programName} · {data.sessionName}</p>
        </div>
        <Link className="btn btn-light btn-sm" to="/student-fees">Change student</Link>
      </section>

      <section className="metric-grid">
        <article className="metric-card"><p className="metric-label">Total fee</p><p className="metric-value">{money(active?.total_fee ?? 0)}</p><p className="metric-note">{active ? active.fee_package_name : 'No package assigned'}</p></article>
        <article className="metric-card"><p className="metric-label">Vouchers issued</p><p className="metric-value">{money(totals.issued)}</p><p className="metric-note">{plural(activeVouchers.length, 'voucher')}</p></article>
        <article className="metric-card metric-good"><p className="metric-label">Paid</p><p className="metric-value">{money(totals.paid)}</p><p className="metric-note">{plural(payments.filter((item) => !item.is_void).length, 'payment')}</p></article>
        <article className="metric-card metric-warn"><p className="metric-label">Balance on vouchers</p><p className="metric-value">{money(totals.balance)}</p><p className="metric-note">Still to be paid</p></article>
      </section>

      <section className="panel">
        <div className="panel-header">
          <h2><span className="step-number">1</span> Fee package</h2>
          {active && isSuperAdmin && installments.every((item) => !voucherFor(item)) && (
            <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => setDialog({ type: 'cancel-assignment' })}>Cancel assignment</button>
          )}
        </div>
        {active ? (
          <div className="table-responsive">
            <table className="table table-sm mb-0">
              <tbody>
                {active.items.map((item) => (
                  <tr key={item.id}><td>{item.fee_component_name}</td><td className="text-end">{money(item.amount)}</td></tr>
                ))}
                <tr className="fw-semibold"><td>{active.fee_package_name} — total</td><td className="text-end">{money(active.total_fee)}</td></tr>
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyState
            title="No fee package assigned"
            action={<button type="button" className="btn btn-primary" onClick={() => setDialog({ type: 'assign' })}>Assign fee package</button>}
          >
            Start by assigning the fee package for {data.programName}.
          </EmptyState>
        )}
        {pastAssignments.length > 0 && (
          <p className="table-footnote">{plural(pastAssignments.length, 'cancelled earlier assignment')} kept in the history.</p>
        )}
      </section>

      {active && (
        <section className="panel panel-flush">
          <div className="panel-header">
            <h2><span className="step-number">2</span> Installments and vouchers</h2>
            {unscheduled > 0 && (
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setDialog({ type: 'installment' })}>Add installments</button>
            )}
          </div>
          {installments.length === 0 ? (
            <EmptyState title="No installments yet">
              Split the total fee into one or more installments. Each installment gets its own voucher.
            </EmptyState>
          ) : (
            <div className="table-responsive">
              <table className="table data-table mb-0">
                <thead><tr><th>#</th><th>Due date</th><th className="text-end">Amount</th><th>Voucher</th><th className="text-end">Balance</th><th aria-label="Actions" /></tr></thead>
                <tbody>
                  {installments.map((installment) => {
                    const voucher = voucherFor(installment)
                    return (
                      <tr key={installment.id}>
                        <td>{installment.installment_number}</td>
                        <td>{formatDate(installment.due_date)}</td>
                        <td className="text-end">{money(installment.amount)}</td>
                        <td>
                          {voucher ? (
                            <button type="button" className="link-button" onClick={() => setDialog({ type: 'voucher', voucher })}>
                              {voucher.voucher_number}
                            </button>
                          ) : <span className="text-secondary">Not issued</span>}
                          {voucher && <div><StatusBadge status={voucher.payment_status} /></div>}
                        </td>
                        <td className="text-end">{voucher ? money(voucher.balance) : '—'}</td>
                        <td className="text-end text-nowrap">
                          {!voucher && (
                            <button type="button" className="btn btn-sm btn-primary" disabled={issuing.busy} onClick={() => issueVoucher(installment)}>Issue voucher</button>
                          )}
                          {voucher && voucher.payment_status !== 'PAID' && (
                            <Link className="btn btn-sm btn-primary" to={`/payments?voucher=${voucher.id}`}>Record payment</Link>
                          )}
                          {voucher && (
                            <Link className="btn btn-sm btn-light ms-1" to={`/vouchers/${voucher.id}/print`} target="_blank" rel="noopener" aria-label={`Print voucher ${voucher.voucher_number}`} title="Print voucher">
                              <Icon name="print" size={16} />
                            </Link>
                          )}
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          )}
          {unscheduled > 0 && installments.length > 0 && (
            <p className="table-footnote">{money(unscheduled)} of the total fee is not in any installment yet.</p>
          )}
        </section>
      )}

      <section className="panel panel-flush">
        <div className="panel-header"><h2><span className="step-number">3</span> Payments received</h2></div>
        {payments.length === 0 ? (
          <EmptyState title="No payments yet" />
        ) : (
          <div className="table-responsive">
            <table className="table data-table mb-0">
              <thead><tr><th>Date</th><th>Voucher</th><th>Reference</th><th className="text-end">Amount</th><th>Status</th></tr></thead>
              <tbody>
                {payments.map((payment) => (
                  <tr key={payment.id} className={payment.is_void ? 'row-muted' : ''}>
                    <td>{formatDate(payment.payment_date)}</td>
                    <td>{payment.voucher_number}</td>
                    <td>{payment.reference || '—'}</td>
                    <td className="text-end">{money(payment.amount)}</td>
                    <td><StatusBadge status={payment.is_void ? 'REVERSED' : 'RECEIVED'} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {dialog?.type === 'assign' && (
        <AssignPackageDialog student={student} onClose={() => setDialog(null)} onDone={() => done('Fee package assigned. Next, add installments.')} />
      )}
      {dialog?.type === 'installment' && (
        <InstallmentDialog assignment={active} installments={installments} onClose={() => setDialog(null)} onDone={(count) => done(`${count} installment${count === 1 ? '' : 's'} added. Next, issue the vouchers.`)} />
      )}
      {dialog?.type === 'voucher' && (
        <VoucherDialog voucher={dialog.voucher} canCancel={isSuperAdmin} onClose={() => setDialog(null)} onCancelled={(updated) => done(`Voucher ${updated.voucher_number} was cancelled.`)} />
      )}
      {dialog?.type === 'cancel-assignment' && (
        <FormModal title="Cancel fee package assignment?" onClose={() => setDialog(null)} onSubmit={(event) => { event.preventDefault(); cancelAssignment() }} submitLabel="Cancel assignment" busy={issuing.busy} error={issuing.error} danger>
          <p className="mb-0">The assignment stays in the history but no longer counts. You can then assign a different package.</p>
        </FormModal>
      )}
    </div>
  )
}

function StudentFees() {
  const { studentId } = useParams()
  return studentId ? <FeeAccount key={studentId} studentId={studentId} /> : <StudentPicker />
}

export default StudentFees
