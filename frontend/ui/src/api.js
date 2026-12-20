export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

let onUnauthorized = null

export function setUnauthorizedHandler(fn) {
  onUnauthorized = typeof fn === 'function' ? fn : null
}

export function errorMessage(status, body) {
  for (const value of [body?.detail, body?.error]) {
    if (typeof value === 'string' && value.trim()) return value
  }
  return `Request failed (${status})`
}

export function isSessionExpiry(path, status) {
  return status === 401 && !String(path).startsWith('/api/auth/')
}

function withJsonBody(options) {
  const { body } = options
  const isPlainObject = body !== null && typeof body === 'object'
    && Object.getPrototypeOf(body) === Object.prototype
  if (!isPlainObject) return options
  return {
    ...options,
    headers: { 'Content-Type': 'application/json', ...options.headers },
    body: JSON.stringify(body),
  }
}

export async function api(path, options = {}) {
  const response = await fetch(path, withJsonBody(options))
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    if (isSessionExpiry(path, response.status)) onUnauthorized?.()
    throw new ApiError(errorMessage(response.status, body), response.status)
  }
  return response.status === 204 ? null : response.json()
}
