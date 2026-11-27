import { useCallback, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { apiRequest, listFrom } from '../api'
import { formatDate, fullName, matches, todayIso } from '../format'
import { useLoader, useNotice, useSubmit } from '../hooks'
import { EmptyState, Field, FormModal, Loading, Modal, SearchBox, StatusBadge } from '../ui'
import useAuth from '../useAuth'

const STATUSES = [
  ['ACTIVE', 'Active'],
  ['INACTIVE', 'Inactive'],
  ['GRADUATED', 'Graduated'],
  ['SUSPENDED', 'Suspended'],
]

async function loadStudents() {
  const [students, programs, sessions, semesters] = await Promise.all([
    apiRequest('/students/'),
    apiRequest('/programs/'),
    apiRequest('/academic-sessions/'),
    apiRequest('/semesters/'),
  ])
  return {
    students: listFrom(students),
    programs: listFrom(programs),
    sessions: listFrom(sessions),
    semesters: listFrom(semesters),
  }
}

function blankStudent() {
  return {
    student_id: '',
    first_name: '',
    last_name: '',
    email: '',
    phone: '',
    program: '',
    academic_session: '',
    current_semester: '',
    status: 'ACTIVE',
    admission_date: todayIso(),
  }
}

function StudentForm({ initial, studentPk, lookups, locked, onClose, onSaved }) {
  const [values, setValues] = useState(initial)
  const { busy, error, run } = useSubmit()
  const set = (name) => (event) => {
    const value = event.target.value
    setValues((current) => {
      const next = { ...current, [name]: value }
      if (name === 'academic_session') next.current_semester = ''
      return next
    })
  }
  const semesters = lookups.semesters.filter(
    (item) => String(item.academic_session) === String(values.academic_session),
  )
  const activePrograms = lookups.programs.filter(
    (item) => item.is_active || String(item.id) === String(values.program),
  )
  const activeSessions = lookups.sessions.filter(
    (item) => item.is_active || String(item.id) === String(values.academic_session),
  )

  async function submit(event) {
    event.preventDefault()
    const payload = {
      ...values,
      program: Number(values.program),
      academic_session: Number(values.academic_session),
      current_semester: values.current_semester ? Number(values.current_semester) : null,
    }
    const saved = await run(() =>
      apiRequest(studentPk ? `/students/${studentPk}/` : '/students/', {
        method: studentPk ? 'PATCH' : 'POST',
        body: payload,
      }),
    )
    if (saved) onSaved(saved)
  }

  return (
    <FormModal
      title={studentPk ? 'Edit student' : 'Add student'}
      onClose={onClose}
      onSubmit={submit}
      submitLabel={studentPk ? 'Save changes' : 'Add student'}
      busy={busy}
      error={error}
      wide
    >
      <div className="row g-3">
        <Field label="Student ID" className="col-md-4" hint="Letters, numbers and hyphens, e.g. CS-2026-001">
          {(id) => <input id={id} className="form-control" required minLength={2} maxLength={32} value={values.student_id} onChange={set('student_id')} />}
        </Field>
        <Field label="First name" className="col-md-4">
          {(id) => <input id={id} className="form-control" required maxLength={150} value={values.first_name} onChange={set('first_name')} />}
        </Field>
        <Field label="Last name" className="col-md-4">
          {(id) => <input id={id} className="form-control" required maxLength={150} value={values.last_name} onChange={set('last_name')} />}
        </Field>
        <Field label="Email (optional)" className="col-md-6">
          {(id) => <input id={id} className="form-control" type="email" maxLength={254} value={values.email} onChange={set('email')} />}
        </Field>
        <Field label="Phone (optional)" className="col-md-6">
          {(id) => <input id={id} className="form-control" type="tel" maxLength={30} placeholder="+92 300 1234567" value={values.phone} onChange={set('phone')} />}
        </Field>
        <Field label="Program" className="col-md-6" hint={locked ? 'Locked because this student already has fee records.' : null}>
          {(id) => (
            <select id={id} className="form-select" required disabled={locked} value={values.program} onChange={set('program')}>
              <option value="">Choose a program</option>
              {activePrograms.map((item) => <option key={item.id} value={item.id}>{item.name} ({item.code})</option>)}
            </select>
          )}
        </Field>
        <Field label="Academic session" className="col-md-6">
          {(id) => (
            <select id={id} className="form-select" required disabled={locked} value={values.academic_session} onChange={set('academic_session')}>
              <option value="">Choose a session</option>
              {activeSessions.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          )}
        </Field>
        <Field label="Current semester (optional)" className="col-md-4">
          {(id) => (
            <select id={id} className="form-select" disabled={!values.academic_session} value={values.current_semester ?? ''} onChange={set('current_semester')}>
              <option value="">Not set</option>
              {semesters.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
            </select>
          )}
        </Field>
        <Field label="Admission date" className="col-md-4">
          {(id) => <input id={id} className="form-control" type="date" required value={values.admission_date} onChange={set('admission_date')} />}
        </Field>
        <Field label="Status" className="col-md-4">
          {(id) => (
            <select id={id} className="form-select" required value={values.status} onChange={set('status')}>
              {STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          )}
        </Field>
      </div>
    </FormModal>
  )
}

function Students() {
  const { isSuperAdmin } = useAuth()
  const loader = useCallback(() => loadStudents(), [])
  const { data, loading, error, reload } = useLoader(loader)
  const notice = useNotice()
  const [query, setQuery] = useState('')
  const [program, setProgram] = useState('')
  const [status, setStatus] = useState('')
  const [viewing, setViewing] = useState(null)
  const [editor, setEditor] = useState(null)

  const lookups = data ?? { students: [], programs: [], sessions: [], semesters: [] }
  const nameOf = (list, id) => list.find((item) => item.id === id)?.name ?? '—'

  const visible = useMemo(
    () =>
      lookups.students.filter(
        (student) =>
          matches(query, student.student_id, student.first_name, student.last_name, student.email, student.phone) &&
          (!program || String(student.program) === program) &&
          (!status || student.status === status),
      ),
    [lookups.students, query, program, status],
  )

  async function openEditor(student) {
    setViewing(null)
    if (!student) {
      setEditor({ initial: blankStudent(), pk: null, locked: false })
      return
    }
    let locked = true
    try {
      locked = listFrom(await apiRequest(`/student-fee-assignments/?student=${student.id}`)).length > 0
    } catch {
      locked = true
    }
    setEditor({
      pk: student.id,
      locked,
      initial: {
        student_id: student.student_id,
        first_name: student.first_name,
        last_name: student.last_name,
        email: student.email ?? '',
        phone: student.phone ?? '',
        program: String(student.program),
        academic_session: String(student.academic_session),
        current_semester: student.current_semester ? String(student.current_semester) : '',
        status: student.status,
        admission_date: student.admission_date,
      },
    })
  }

  if (loading && !data) return <Loading label="Loading students…" />

  return (
    <div className="page-stack">
      {error && <div className="alert alert-danger" role="alert">{error}</div>}
      {notice.element}

      <div className="toolbar">
        <div className="toolbar-filters">
          <SearchBox value={query} onChange={setQuery} placeholder="Search by name, ID, email or phone" />
          <select className="form-select" aria-label="Filter by program" value={program} onChange={(event) => setProgram(event.target.value)}>
            <option value="">All programs</option>
            {lookups.programs.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
          <select className="form-select" aria-label="Filter by status" value={status} onChange={(event) => setStatus(event.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </div>
        {isSuperAdmin && (
          <button type="button" className="btn btn-primary" onClick={() => openEditor(null)}>Add student</button>
        )}
      </div>

      <section className="panel panel-flush">
        {visible.length === 0 ? (
          <EmptyState title={lookups.students.length === 0 ? 'No students yet' : 'No students match your search'}>
            {lookups.students.length === 0 && (isSuperAdmin
              ? 'Use “Add student” to register the first student.'
              : 'A Super Admin needs to register students first.')}
          </EmptyState>
        ) : (
          <div className="table-responsive">
            <table className="table data-table table-hover mb-0">
              <thead>
                <tr><th>Student</th><th>Program</th><th>Session</th><th>Status</th><th aria-label="Actions" /></tr>
              </thead>
              <tbody>
                {visible.map((student) => (
                  <tr key={student.id}>
                    <td>
                      <button type="button" className="link-button" onClick={() => setViewing(student)}>{fullName(student)}</button>
                      <div className="cell-sub">{student.student_id}</div>
                    </td>
                    <td>{nameOf(lookups.programs, student.program)}</td>
                    <td>{nameOf(lookups.sessions, student.academic_session)}</td>
                    <td><StatusBadge status={student.status} /></td>
                    <td className="text-end">
                      <Link className="btn btn-sm btn-outline-primary" to={`/student-fees/${student.id}`}>Fees</Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="table-footnote">{visible.length} of {lookups.students.length} students</p>
      </section>

      {viewing && (
        <Modal
          title={fullName(viewing)}
          onClose={() => setViewing(null)}
          footer={
            <>
              {isSuperAdmin && <button type="button" className="btn btn-light" onClick={() => openEditor(viewing)}>Edit</button>}
              <Link className="btn btn-primary" to={`/student-fees/${viewing.id}`}>Open fee account</Link>
            </>
          }
        >
          <dl className="detail-list">
            <dt>Student ID</dt><dd>{viewing.student_id}</dd>
            <dt>Status</dt><dd><StatusBadge status={viewing.status} /></dd>
            <dt>Program</dt><dd>{nameOf(lookups.programs, viewing.program)}</dd>
            <dt>Session</dt><dd>{nameOf(lookups.sessions, viewing.academic_session)}</dd>
            <dt>Semester</dt><dd>{nameOf(lookups.semesters, viewing.current_semester)}</dd>
            <dt>Admitted</dt><dd>{formatDate(viewing.admission_date)}</dd>
            <dt>Email</dt><dd>{viewing.email || '—'}</dd>
            <dt>Phone</dt><dd>{viewing.phone || '—'}</dd>
          </dl>
        </Modal>
      )}

      {editor && (
        <StudentForm
          initial={editor.initial}
          studentPk={editor.pk}
          locked={editor.locked}
          lookups={lookups}
          onClose={() => setEditor(null)}
          onSaved={(saved) => {
            setEditor(null)
            notice.success(`${fullName(saved)} was ${editor.pk ? 'updated' : 'added'}.`)
            reload()
          }}
        />
      )}
    </div>
  )
}

export default Students
