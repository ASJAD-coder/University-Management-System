import { useCallback, useMemo, useState } from 'react'
import { Bar } from 'react-chartjs-2'
import { apiRequest, listFrom } from '../api'
import { barOptions, monthLabel } from '../chart'
import { formatDate, money, plural, todayIso } from '../format'
import { useLoader } from '../hooks'
import { EmptyState, Loading } from '../ui'

const EMPTY_FILTERS = { academic_session: '', semester: '', date_from: '', date_to: '' }

function csvCell(value) {
  const text = String(value ?? '')
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text
  return `"${safe.replaceAll('"', '""')}"`
}

function downloadCsv(rows) {
  const header = ['Student ID', 'Student', 'Voucher', 'Session', 'Due date', 'Amount', 'Paid', 'Balance']
  const lines = rows.map((row) => [
    row.student_id, row.student_name, row.voucher_number, row.academic_session, row.due_date,
    row.voucher_amount, row.valid_payments_received, row.outstanding_balance,
  ])
  const csv = [header, ...lines].map((line) => line.map(csvCell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([`﻿${csv}`], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `outstanding-fees-${todayIso()}.csv`
  link.click()
  URL.revokeObjectURL(url)
}

function Reports() {
  const [filters, setFilters] = useState(EMPTY_FILTERS)
  const query = useMemo(() => {
    const params = new URLSearchParams()
    Object.entries(filters).forEach(([key, value]) => value && params.set(key, value))
    return params.toString()
  }, [filters])

  const lookupLoader = useCallback(async () => {
    const [sessions, semesters] = await Promise.all([apiRequest('/academic-sessions/'), apiRequest('/semesters/')])
    return { sessions: listFrom(sessions), semesters: listFrom(semesters) }
  }, [])
  const reportLoader = useCallback(() => apiRequest(`/reports/financial/${query ? `?${query}` : ''}`), [query])
  const lookups = useLoader(lookupLoader)
  const { data: report, loading, error } = useLoader(reportLoader)

  const sessions = lookups.data?.sessions ?? []
  const semesters = (lookups.data?.semesters ?? []).filter(
    (item) => !filters.academic_session || String(item.academic_session) === filters.academic_session,
  )
  const set = (name) => (event) => {
    const value = event.target.value
    setFilters((current) => ({ ...current, [name]: value, ...(name === 'academic_session' ? { semester: '' } : {}) }))
  }
  const dateError = filters.date_from && filters.date_to && filters.date_from > filters.date_to

  const summary = report?.summary
  const monthly = report?.monthly_collections ?? []
  const sessionRows = report?.academic_session_financials ?? []
  const outstanding = report?.outstanding_records ?? []
  const today = todayIso()

  return (
    <div className="page-stack">
      <section className="panel filter-bar" aria-label="Report filters">
        <label>
          <span>Session</span>
          <select className="form-select" value={filters.academic_session} onChange={set('academic_session')}>
            <option value="">All sessions</option>
            {sessions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <label>
          <span>Semester</span>
          <select className="form-select" value={filters.semester} onChange={set('semester')}>
            <option value="">All semesters</option>
            {semesters.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
        </label>
        <label>
          <span>From</span>
          <input className="form-control" type="date" value={filters.date_from} onChange={set('date_from')} />
        </label>
        <label>
          <span>To</span>
          <input className="form-control" type="date" value={filters.date_to} onChange={set('date_to')} />
        </label>
        {Object.values(filters).some(Boolean) && (
          <button type="button" className="btn btn-link" onClick={() => setFilters(EMPTY_FILTERS)}>Reset</button>
        )}
      </section>

      {dateError && <div className="alert alert-warning">The “From” date must be before the “To” date.</div>}
      {error && !dateError && <div className="alert alert-danger" role="alert">{error}</div>}

      {loading && !report ? <Loading label="Preparing report…" /> : report && (
        <>
          <section className="metric-grid">
            <article className="metric-card"><p className="metric-label">Fees charged</p><p className="metric-value">{money(summary.assigned_fee_total)}</p><p className="metric-note">{plural(summary.active_assignment_count, 'fee assignment')}</p></article>
            <article className="metric-card"><p className="metric-label">Vouchers issued</p><p className="metric-value">{money(summary.voucher_amount_total)}</p><p className="metric-note">{plural(summary.active_voucher_count, 'voucher')}</p></article>
            <article className="metric-card metric-good"><p className="metric-label">Collected</p><p className="metric-value">{money(summary.payments_collected_total)}</p><p className="metric-note">{plural(summary.valid_payment_count, 'payment')}</p></article>
            <article className="metric-card metric-warn"><p className="metric-label">Outstanding</p><p className="metric-value">{money(summary.outstanding_voucher_balance)}</p><p className="metric-note">Unpaid on issued vouchers</p></article>
          </section>

          <div className="two-column">
            <section className="panel">
              <div className="panel-header"><h2>Collections by month</h2></div>
              {monthly.length === 0 ? <EmptyState title="No collections in this period" /> : (
                <div className="chart-box">
                  <Bar options={barOptions} data={{
                    labels: monthly.map((row) => monthLabel(row.month)),
                    datasets: [{ label: 'Collected', data: monthly.map((row) => Number(row.total)), backgroundColor: '#2f6690' }],
                  }} />
                </div>
              )}
            </section>
            <section className="panel panel-flush">
              <div className="panel-header"><h2>By academic session</h2></div>
              {sessionRows.length === 0 ? <EmptyState title="No data for these filters" /> : (
                <div className="table-responsive">
                  <table className="table data-table mb-0">
                    <thead><tr><th>Session</th><th className="text-end">Charged</th><th className="text-end">Collected</th><th className="text-end">Outstanding</th></tr></thead>
                    <tbody>
                      {sessionRows.map((row) => (
                        <tr key={row.id ?? row.name}>
                          <td>{row.name}</td>
                          <td className="text-end">{money(row.assigned_fee_total)}</td>
                          <td className="text-end">{money(row.payments_collected_total)}</td>
                          <td className="text-end">{money(row.outstanding_voucher_balance)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          </div>

          <section className="panel panel-flush">
            <div className="panel-header">
              <h2>Unpaid vouchers</h2>
              {outstanding.length > 0 && (
                <button type="button" className="btn btn-sm btn-outline-primary" onClick={() => downloadCsv(outstanding)}>Export to Excel (CSV)</button>
              )}
            </div>
            {outstanding.length === 0 ? <EmptyState title="Nothing outstanding">All issued vouchers are fully paid.</EmptyState> : (
              <div className="table-responsive">
                <table className="table data-table mb-0">
                  <thead><tr><th>Student</th><th>Voucher</th><th>Due date</th><th className="text-end">Amount</th><th className="text-end">Paid</th><th className="text-end">Balance</th></tr></thead>
                  <tbody>
                    {outstanding.map((row) => (
                      <tr key={row.voucher_id}>
                        <td>{row.student_name}<div className="cell-sub">{row.student_id}</div></td>
                        <td>{row.voucher_number}</td>
                        <td className={row.due_date < today ? 'text-danger' : ''}>{formatDate(row.due_date)}{row.due_date < today && <div className="cell-sub text-danger">Overdue</div>}</td>
                        <td className="text-end">{money(row.voucher_amount)}</td>
                        <td className="text-end">{money(row.valid_payments_received)}</td>
                        <td className="text-end fw-semibold">{money(row.outstanding_balance)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}

export default Reports
