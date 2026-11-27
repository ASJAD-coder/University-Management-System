const API_BASE_URL = '/api'
const NOT_AUTHENTICATED = 'Authentication credentials were not provided.'

export class ApiError extends Error {
  constructor(message, { status, data } = {}) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.data = data
  }
}

function readCsrfCookie() {
  const match = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/)
  return match ? decodeURIComponent(match[1]) : null
}

async function readResponse(response) {
  if (response.status === 204) return null
  const contentType = response.headers.get('content-type') ?? ''
  if (!contentType.includes('application/json')) return null
  return response.json()
}

function fieldLabel(field) {
  if (!field || ['detail', 'non_field_errors'].includes(field)) return ''
  const last = field.split('.').pop().replaceAll('_', ' ')
  return /^\d+$/.test(last) ? '' : `${last.charAt(0).toUpperCase()}${last.slice(1)}: `
}

function errorMessage(data, fallback) {
  if (typeof data?.detail === 'string') return data.detail
  if (!data || typeof data !== 'object') return fallback
  const collect = (value, field) => {
    if (Array.isArray(value)) return value.map((item) => collect(item, field)).filter(Boolean).join(' ')
    if (value && typeof value === 'object') {
      return Object.entries(value)
        .map(([key, nested]) => collect(nested, field ? `${field}.${key}` : key))
        .filter(Boolean)
        .join(' ')
    }
    return `${fieldLabel(field)}${String(value)}`
  }
  return collect(data, '') || fallback
}

async function ensureCsrfCookie() {
  if (readCsrfCookie()) return
  await fetch(`${API_BASE_URL}/auth/me/`, {
    credentials: 'include',
    headers: { Accept: 'application/json' },
  })
  if (!readCsrfCookie()) {
    throw new ApiError('Security token could not be created. Refresh the page and try again.')
  }
}

export async function apiRequest(path, { method = 'GET', body } = {}) {
  const verb = method.toUpperCase()
  const headers = { Accept: 'application/json' }
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  if (!['GET', 'HEAD', 'OPTIONS'].includes(verb)) {
    await ensureCsrfCookie()
    headers['X-CSRFToken'] = readCsrfCookie()
  }

  let response
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method: verb,
      credentials: 'include',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('Cannot reach the server. Check your connection and try again.')
  }

  const data = await readResponse(response)
  if (!response.ok) {
    const sessionEnded =
      response.status === 401 || (response.status === 403 && data?.detail === NOT_AUTHENTICATED)
    if (sessionEnded && !path.startsWith('/auth/')) {
      window.dispatchEvent(new Event('session-expired'))
    }
    throw new ApiError(errorMessage(data, `Request failed (${response.status}).`), {
      status: response.status,
      data,
    })
  }
  return data
}

export function listFrom(response) {
  if (Array.isArray(response)) return response
  return Array.isArray(response?.results) ? response.results : []
}

export async function getCurrentUser() {
  try {
    return await apiRequest('/auth/me/')
  } catch (error) {
    if (error instanceof ApiError && [401, 403].includes(error.status)) return null
    throw error
  }
}

export const login = (credentials) => apiRequest('/auth/login/', { method: 'POST', body: credentials })
export const logout = () => apiRequest('/auth/logout/', { method: 'POST', body: {} })
export const changePassword = (values) =>
  apiRequest('/auth/change-password/', { method: 'POST', body: values })
