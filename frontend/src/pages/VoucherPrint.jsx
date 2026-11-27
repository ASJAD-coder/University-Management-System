import { useCallback } from 'react'
import { useParams } from 'react-router-dom'
import { apiRequest } from '../api'
import { formatDate, money } from '../format'
import { useLoader } from '../hooks'
import { Icon, Loading, StatusBadge } from '../ui'

function VoucherCopy({ voucher, copy }) {
  return (
    <section className="voucher-copy">
      <header className="voucher-copy-header">
        <div>
          <p className="voucher-university">University Fee Voucher</p>
          <p className="voucher-copy-label">{copy}</p>
        </div>
        <div className="text-end">
          <p className="voucher-number">{voucher.voucher_number}</p>
          <StatusBadge status={voucher.payment_status} />
        </div>
      </header>
      <dl className="voucher-grid">
        <dt>Student</dt><dd>{voucher.student_name}</dd>
        <dt>Student ID</dt><dd>{voucher.student_id}</dd>
        <dt>Program</dt><dd>{voucher.program}</dd>
        <dt>Session</dt><dd>{voucher.academic_session}</dd>
        <dt>Fee package</dt><dd>{voucher.fee_package}</dd>
        <dt>Installment</dt><dd>No. {voucher.installment_number}</dd>
        <dt>Issue date</dt><dd>{formatDate(voucher.issue_date)}</dd>
        <dt>Due date</dt><dd><strong>{formatDate(voucher.due_date)}</strong></dd>
      </dl>
      <div className="voucher-amount">
        <span>Amount payable</span>
        <strong>{money(voucher.balance)}</strong>
      </div>
      {Number(voucher.amount_paid) > 0 && (
        <p className="voucher-note">Original amount {money(voucher.amount_due)}, already paid {money(voucher.amount_paid)}.</p>
      )}
      <footer className="voucher-signatures">
        <span>Received by</span>
        <span>Stamp &amp; date</span>
      </footer>
    </section>
  )
}

function VoucherPrint() {
  const { voucherId } = useParams()
  const loader = useCallback(() => apiRequest(`/vouchers/${encodeURIComponent(voucherId)}/`), [voucherId])
  const { data: voucher, loading, error } = useLoader(loader)

  if (loading && !voucher) return <main className="print-page"><Loading label="Loading voucher…" /></main>
  if (error || !voucher) return <main className="print-page"><div className="alert alert-danger">{error || 'Voucher not found.'}</div></main>

  return (
    <main className="print-page">
      <div className="print-actions">
        <button type="button" className="btn btn-primary" onClick={() => window.print()}>
          <Icon name="print" size={16} /> Print voucher
        </button>
        <button type="button" className="btn btn-light" onClick={() => window.close()}>Close</button>
      </div>
      {voucher.is_void ? (
        <div className="alert alert-danger">This voucher was cancelled and must not be used for payment.</div>
      ) : (
        <>
          <VoucherCopy voucher={voucher} copy="Student copy" />
          <div className="voucher-cut" aria-hidden="true">cut here</div>
          <VoucherCopy voucher={voucher} copy="Accounts office copy" />
        </>
      )}
    </main>
  )
}

export default VoucherPrint
