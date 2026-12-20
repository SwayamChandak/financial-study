import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, api, errorMessage, isSessionExpiry, setUnauthorizedHandler } from './api'

describe('errorMessage', () => {
  it('prefers detail, then error', () => {
    expect(errorMessage(401, { detail: 'Sign in to continue.', error: 'x' })).toBe('Sign in to continue.')
    expect(errorMessage(422, { error: 'Check the username and password format.' })).toBe('Check the username and password format.')
  })

  it('falls back when the body has no usable message', () => {
    expect(errorMessage(500, {})).toBe('Request failed (500)')
    expect(errorMessage(502, null)).toBe('Request failed (502)')
    expect(errorMessage(422, { detail: [{ msg: 'bad' }] })).toBe('Request failed (422)')
    expect(errorMessage(400, { detail: '  ' })).toBe('Request failed (400)')
  })
})

describe('isSessionExpiry', () => {
  it('flags 401s outside the auth routes only', () => {
    expect(isSessionExpiry('/api/chat', 401)).toBe(true)
    expect(isSessionExpiry('/api/auth/login', 401)).toBe(false)
    expect(isSessionExpiry('/api/auth/me', 401)).toBe(false)
    expect(isSessionExpiry('/api/chat', 500)).toBe(false)
  })
})

describe('api', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    setUnauthorizedHandler(null)
  })

  function stubFetch(status, body) {
    const fetchMock = vi.fn(async () => new Response(
      body === undefined ? null : JSON.stringify(body), { status },
    ))
    vi.stubGlobal('fetch', fetchMock)
    return fetchMock
  }

  it('serialises plain object bodies as JSON', async () => {
    const fetchMock = stubFetch(200, { ok: true })
    await api('/api/chat', { method: 'POST', body: { query: 'hi' } })
    const [, init] = fetchMock.mock.calls[0]
    expect(init.body).toBe('{"query":"hi"}')
    expect(init.headers['Content-Type']).toBe('application/json')
  })

  it('returns null on 204', async () => {
    stubFetch(204)
    expect(await api('/api/auth/logout', { method: 'POST' })).toBeNull()
  })

  it('throws ApiError with status and notifies on session expiry', async () => {
    stubFetch(401, { detail: 'Sign in to continue.' })
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    const error = await api('/api/chat').catch(e => e)
    expect(error).toBeInstanceOf(ApiError)
    expect(error.status).toBe(401)
    expect(error.message).toBe('Sign in to continue.')
    expect(handler).toHaveBeenCalledTimes(1)
  })

  it('does not notify for 401s from auth routes', async () => {
    stubFetch(401, { detail: 'Incorrect username or password.' })
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    await expect(api('/api/auth/login', { method: 'POST', body: {} })).rejects.toThrow('Incorrect username or password.')
    expect(handler).not.toHaveBeenCalled()
  })
})
