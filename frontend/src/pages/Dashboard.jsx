import { useCallback } from 'react'
import { Link } from 'react-router-dom'
import { Bar } from 'react-chartjs-2'
import { apiRequest, listFrom } from '../api'
import { barOptions, monthLabel } from '../chart'
import { formatDate, money, plural, todayIso } from '../format'
import { useLoader } from '../hooks'
import { EmptyState, Icon, Loading } from '../ui'

async function loadDashboard() {
  const [report, students, sessions, programs, packages, payments] = await Promise.all([
    apiRequest('/reports/financial/'),
    apiRequest('/students/'),
    apiRequest('/academic-sessions/'),
    apiRequest('/programs/'),
    apiRequest('/fee-packages/?is_active=true'),
    apiRequest('/payments/?is_void=false'),
  ])
  return {
    report,
    studentCount: listFrom(students).length,
    hasAcademicSetup: listFrom(sessions).length > 0 && listFrom(programs).length > 0,
    hasFeeStructure: listFrom(packages).length > 0,
    recentPayments: listFrom(payments).slice(0, 5),
  }
}

function Metric({ label, value, note, tone = '' }) {
  return (
    <article className={`metric-card ${tone}`}>
      <p className="metric-label">{label}</p>
      <p className="metric-value">{value}</p>
      <p className="metric-note">{note}</p>
    </article>
  )
}

function GettingStarted({ steps }) {
  const done = steps.filter((step) => step.done).length
  if (done === steps.length) return null
  return (
    <section className="panel" aria-label="Getting started">
      <div className="panel-header">
        <h2>Getting started</h2>
        <span className="text-secondary small">{done} of {steps.length} done</span>
      </div>
      <ol className="setup-steps">
        {steps.map((step) => (
          <li key={step.title} className={step.done ? 'done' : ''}>
            <span className="setup-step-mark" aria-hidden="true">{step.done ? <Icon name="check" size={14} /> : null}</span>
            <div>
              <p className="setup-step-title">{step.title}</p>
              <p className="setup-step-text">{step.text}</p>
            </div>
            {!step.done && <Link className="btn btn-sm btn-outline-primary" to={step.link}>Open</Link>}
          </li>
        ))}
      </ol>
    </section>
  )
}

function Dashboard() {
  const loader = useCallback(() => loadDashboard(), [])
  const { data, loading, error } = useLoader(loader)

  if (loading && !data) return <Loading label="Loading dashboard…" />
  if (error && !data) return <div className="alert alert-danger" role="alert">{error}</div>

  const summary = data.report.summary
  const monthly = data.report.monthly_collections ?? []
  const today = todayIso()
  const overdue = (data.report.outstanding_records ?? [])
    .filter((row) => row.due_date < today)
    .sort((a, b) => a.due_date.localeCompare(b.due_date))

  const steps = [
    { title: 'Set up sessions and programs', text: 'Add the academic session, departments and programs.', link: '/academic-setup', done: data.hasAcademicSetup },
    { title: 'Create the fee structure', text: 'Add fee types and a fee package for each program.', link: '/fee-structure', done: data.hasFeeStructure },
    { title: 'Register students', text: 'Add students and their program.', link: '/students', done: data.studentCount > 0 },
    { title: 'Assign fees and issue vouchers', text: 'Open a student under Student Fees.', link: '/student-fees', done: Number(summary.voucher_amount_total) > 0 },
    { title: 'Record the first payment', text: 'Enter money received against a voucher.', link: '/payments', done: Number(summary.payments_collected_total) > 0 },
  ]

  return (
    <div className="page-stack">
      <section className="metric-grid" aria-label="Key figures">
        <Metric label="Total fees charged" value={money(summary.assigned_fee_total)} note="All active fee assignments" />
        <Metric label="Collected" value={money(summary.payments_collected_total)} note="Payments received" tone="metric-good" />
        <Metric label="Outstanding" value={money(summary.outstanding_voucher_balance)} note="Unpaid on issued vouchers" tone="metric-warn" />
        <Metric label="Students" value={data.studentCount} note={`${plural(overdue.length, 'overdue voucher')}`} />
      </section>

      <GettingStarted steps={steps} />

      <div className="two-column">
        <section className="panel">
          <div className="panel-header"><h2>Collections by month</h2></div>
          {monthly.length === 0 ? (
            <EmptyState title="No payments yet">Collections will appear here once payments are recorded.</EmptyState>
          ) : (
            <div className="chart-box">
              <Bar
                options={barOptions}
                data={{
                  labels: monthly.map((row) => monthLabel(row.month)),
                  datasets: [{ label: 'Collected', data: monthly.map((row) => Number(row.total)), backgroundColor: '#2f6690' }],
                }}
              />
            </div>
          )}
        </section>

        <section className="panel">
          <div className="panel-header">
            <h2>Overdue vouchers</h2>
            <Link to="/reports" className="small">See all</Link>
          </div>
          {overdue.length === 0 ? (
            <EmptyState title="Nothing overdue">Every issued voucher is either paid or not yet due.</EmptyState>
          ) : (
            <table className="table data-table mb-0">
              <thead><tr><th>Student</th><th>Due</th><th className="text-end">Balance</th></tr></thead>
              <tbody>
                {overdue.slice(0, 6).map((row) => (
                  <tr key={row.voucher_id}>
                    <td>{row.student_name}<div className="cell-sub">{row.voucher_number}</div></td>
                    <td className="text-danger">{formatDate(row.due_date)}</td>
                    <td className="text-end">{money(row.outstanding_balance)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>

      <section className="panel">
        <div className="panel-header">
          <h2>Recent payments</h2>
          <Link to="/payments" className="small">See all</Link>
        </div>
        {data.recentPayments.length === 0 ? (
          <EmptyState title="No payments recorded yet" />
        ) : (
          <table className="table data-table mb-0">
            <thead><tr><th>Date</th><th>Student</th><th>Voucher</th><th className="text-end">Amount</th></tr></thead>
            <tbody>
              {data.recentPayments.map((payment) => (
                <tr key={payment.id}>
                  <td>{formatDate(payment.payment_date)}</td>
                  <td>{payment.student_name}<div className="cell-sub">{payment.student_id}</div></td>
                  <td>{payment.voucher_number}</td>
                  <td className="text-end">{money(payment.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
    </div>
  )
}

export default Dashboard
