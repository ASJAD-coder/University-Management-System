import { useCallback, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { apiRequest, listFrom } from '../api'
import { formatDate, matches, money, plural, todayIso } from '../format'
import { useLoader, useNotice, useSubmit } from '../hooks'
import { EmptyState, Field, FormModal, Loading, SearchBox, StatusBadge } from '../ui'
import useAuth from '../useAuth'

async function loadPayments() {
  const [payments, vouchers] = await Promise.all([
    apiRequest('/payments/'),
    apiRequest('/vouchers/?is_void=false'),
  ])
  return { payments: listFrom(payments), vouchers: listFrom(vouchers) }
}

function RecordPaymentDialog({ vouchers, initialVoucherId, onClose, onDone }) {
  const payable = vouchers.filter((voucher) => Number(voucher.balance) > 0)
  const [query, setQuery] = useState('')
  const [voucherId, setVoucherId] = useState(initialVoucherId ?? '')
  const selected = payable.find((voucher) => String(voucher.id) === String(voucherId))
  const [values, setValues] = useState({
    amount: selected ? selected.balance : '',
    payment_date: todayIso(),
    reference: '',
    notes: '',
  })
  const { busy, error, setError, run } = useSubmit()
  const options = payable.filter((voucher) =>
    matches(query, voucher.voucher_number, voucher.student_id, voucher.student_name),
  )

  function chooseVoucher(id) {
    setVoucherId(id)
    const voucher = payable.find((item) => String(item.id) === String(id))
    setValues((current) => ({ ...current, amount: voucher ? voucher.balance : '' }))
  }

  const set = (name) => (event) => setValues((current) => ({ ...current, [name]: event.target.value }))

  async function submit(event) {
    event.preventDefault()
    if (!selected) {
      setError('Choose the voucher this payment is for.')
      return
    }
    if (Number(values.amount) > Number(selected.balance)) {
      setError(`The amount cannot be more than the balance of ${money(selected.balance)}.`)
      return
    }
    const created = await run(() =>
      apiRequest('/payments/', {
        method: 'POST',
        body: { voucher: selected.id, ...values },
      }),
    )
    if (created) onDone(created)
  }

  return (
    <FormModal title="Record a payment" onClose={onClose} onSubmit={submit} submitLabel="Save payment" busy={busy} error={error} wide>
      <div className="row g-3">
        {!initialVoucherId && (
          <div className="col-12">
            <SearchBox value={query} onChange={setQuery} placeholder="Find voucher by number, student name or ID" />
          </div>
        )}
        <Field label="Voucher">
          {(id) => (
            <select id={id} className="form-select" required value={voucherId} onChange={(event) => chooseVoucher(event.target.value)}>
              <option value="">{options.length ? 'Choose a voucher' : 'No unpaid vouchers match'}</option>
              {options.map((voucher) => (
                <option key={voucher.id} value={voucher.id}>
                  {voucher.voucher_number} — {voucher.student_name} ({voucher.student_id}) — balance {money(voucher.balance)}
                </option>
              ))}
            </select>
          )}
        </Field>
        {selected && (
          <div className="col-12">
            <div className="voucher-summary">
              <div><span>Amount</span><strong>{money(selected.amount_due)}</strong></div>
              <div><span>Already paid</span><strong>{money(selected.amount_paid)}</strong></div>
              <div><span>Balance</span><strong>{money(selected.balance)}</strong></div>
              <div><span>Due</span><strong>{formatDate(selected.due_date)}</strong></div>
            </div>
          </div>
        )}
        <Field label="Amount received (PKR)" className="col-md-6">
          {(id) => <input id={id} className="form-control" type="number" min="0.01" max={selected?.balance} step="0.01" required value={values.amount} onChange={set('amount')} />}
        </Field>
        <Field label="Date received" className="col-md-6">
          {(id) => <input id={id} className="form-control" type="date" required max={todayIso()} value={values.payment_date} onChange={set('payment_date')} />}
        </Field>
        <Field label="Receipt / bank reference (optional)" className="col-md-6">
          {(id) => <input id={id} className="form-control" maxLength={100} value={values.reference} onChange={set('reference')} />}
        </Field>
        <Field label="Notes (optional)" className="col-md-6">
          {(id) => <input id={id} className="form-control" maxLength={1000} value={values.notes} onChange={set('notes')} />}
        </Field>
      </div>
    </FormModal>
  )
}

function ReverseDialog({ payment, onClose, onDone }) {
  const [reason, setReason] = useState('')
  const { busy, error, run } = useSubmit()
  async function submit(event) {
    event.preventDefault()
    const updated = await run(() =>
      apiRequest(`/payments/${payment.id}/void/`, { method: 'POST', body: { void_reason: reason } }),
    )
    if (updated) onDone(updated)
  }
  return (
    <FormModal title="Reverse this payment?" onClose={onClose} onSubmit={submit} submitLabel="Reverse payment" busy={busy} error={error} danger>
      <p>
        {money(payment.amount)} from {payment.student_name} on voucher {payment.voucher_number} will no longer count as paid.
        The record is kept for the audit trail and cannot be restored.
      </p>
      <Field label="Reason (required)">
        {(id) => <textarea id={id} className="form-control" rows={3} required minLength={3} maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} />}
      </Field>
    </FormModal>
  )
}

function Payments() {
  const { isSuperAdmin } = useAuth()
  const [params, setParams] = useSearchParams()
  const loader = useCallback(() => loadPayments(), [])
  const { data, loading, error, reload } = useLoader(loader)
  const notice = useNotice()
  const [query, setQuery] = useState('')
  const [status, setStatus] = useState('')
  const [recording, setRecording] = useState(false)
  const [reversing, setReversing] = useState(null)
  const preselected = params.get('voucher')

  const payments = useMemo(() => data?.payments ?? [], [data])
  const visible = payments.filter(
    (payment) =>
      matches(query, payment.voucher_number, payment.student_id, payment.student_name, payment.reference) &&
      (!status || (status === 'reversed') === payment.is_void),
  )
  const total = visible.filter((payment) => !payment.is_void).reduce((sum, payment) => sum + Number(payment.amount), 0)

  function closeRecorder() {
    setRecording(false)
    if (preselected) setParams({}, { replace: true })
  }

  if (loading && !data) return <Loading label="Loading payments…" />

  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice.element}

      <div className="toolbar">
        <div className="toolbar-filters">
          <SearchBox value={query} onChange={setQuery} placeholder="Search voucher, student or reference" />
          <select className="form-select" aria-label="Filter payments" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All payments</option>
            <option value="received">Received</option>
            <option value="reversed">Reversed</option>
          </select>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => setRecording(true)}>Record payment</button>
      </div>

      <section className="panel panel-flush">
        {visible.length === 0 ? (
          <EmptyState title={payments.length ? 'No payments match your search' : 'No payments recorded yet'}>
            {!payments.length && 'Use “Record payment” when a student pays a voucher.'}
          </EmptyState>
        ) : (
          <div className="table-responsive">
            <table className="table data-table mb-0">
              <thead><tr><th>Date</th><th>Student</th><th>Voucher</th><th>Reference</th><th className="text-end">Amount</th><th>Status</th>{isSuperAdmin && <th aria-label="Actions" />}</tr></thead>
              <tbody>
                {visible.map((payment) => (
                  <tr key={payment.id} className={payment.is_void ? 'row-muted' : ''}>
                    <td>{formatDate(payment.payment_date)}</td>
                    <td>{payment.student_name}<div className="cell-sub">{payment.student_id}</div></td>
                    <td>{payment.voucher_number}</td>
                    <td>{payment.reference || '—'}</td>
                    <td className="text-end">{money(payment.amount)}</td>
                    <td>
                      <StatusBadge status={payment.is_void ? 'REVERSED' : 'RECEIVED'} />
                      {payment.is_void && <div className="cell-sub" title={payment.void_reason}>Reversed by {payment.voided_by_username}</div>}
                    </td>
                    {isSuperAdmin && (
                      <td className="text-end">
                        {!payment.is_void && (
                          <button type="button" className="btn btn-sm btn-outline-danger" onClick={() => setReversing(payment)}>Reverse</button>
                        )}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="table-footnote">{plural(visible.length, 'payment')} · {money(total)} received</p>
      </section>

      {(recording || preselected) && data && (
        <RecordPaymentDialog
          vouchers={data.vouchers}
          initialVoucherId={preselected}
          onClose={closeRecorder}
          onDone={(created) => {
            closeRecorder()
            notice.success(`Payment of ${money(created.amount)} saved for voucher ${created.voucher_number}. Remaining balance: ${money(created.remaining_balance)}.`)
            reload()
          }}
        />
      )}
      {reversing && (
        <ReverseDialog
          payment={reversing}
          onClose={() => setReversing(null)}
          onDone={() => {
            setReversing(null)
            notice.success('The payment was reversed.')
            reload()
          }}
        />
      )}
    </div>
  )
}

export default Payments
