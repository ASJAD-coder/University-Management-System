import { useCallback, useEffect, useState } from 'react'

export function useNotice() {
  const [notice, setNotice] = useState(null)
  useEffect(() => {
    if (notice?.type !== 'success') return undefined
    const timer = setTimeout(() => setNotice(null), 7000)
    return () => clearTimeout(timer)
  }, [notice])
  const success = useCallback((text) => setNotice({ type: 'success', text }), [])
  const error = useCallback((text) => setNotice({ type: 'error', text }), [])
  const element = notice && (
    <div
      className={`alert alert-${notice.type === 'success' ? 'success' : 'danger'} d-flex justify-content-between align-items-start gap-3`}
      role={notice.type === 'success' ? 'status' : 'alert'}
    >
      <span>{notice.text}</span>
      <button type="button" className="btn-close" aria-label="Dismiss" onClick={() => setNotice(null)} />
    </div>
  )
  return { element, success, error }
}

export function useLoader(loader) {
  const [state, setState] = useState({ data: null, loading: true, error: '' })
  const [version, setVersion] = useState(0)

  useEffect(() => {
    let active = true
    loader()
      .then((data) => active && setState({ data, loading: false, error: '' }))
      .catch((error) => active && setState((current) => ({
        data: current.data,
        loading: false,
        error: error.message || 'Something went wrong while loading this page.',
      })))
    return () => {
      active = false
    }
  }, [loader, version])

  const reload = useCallback(() => setVersion((current) => current + 1), [])
  return { ...state, reload }
}

export function useSubmit() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = useCallback(async (action) => {
    setBusy(true)
    setError('')
    try {
      return await action()
    } catch (requestError) {
      setError(requestError.message || 'Something went wrong. Please try again.')
      return undefined
    } finally {
      setBusy(false)
    }
  }, [])
  return { busy, error, setError, run }
}
