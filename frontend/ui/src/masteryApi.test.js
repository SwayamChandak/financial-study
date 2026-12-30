import { afterEach, describe, expect, it, vi } from 'vitest'
import { getConcepts, getSummary, startReview, submitReview } from './masteryApi'

function stubFetch(status, body) {
  const fetchMock = vi.fn(async () => new Response(JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('masteryApi', () => {
  afterEach(() => vi.unstubAllGlobals())

  it('reads the summary and concepts', async () => {
    const fetchMock = stubFetch(200, { due: 1 })
    expect(await getSummary()).toEqual({ due: 1 })
    await getConcepts()
    expect(fetchMock.mock.calls.map(call => call[0])).toEqual([
      '/api/mastery/summary',
      '/api/mastery/concepts',
    ])
  })

  it('starts a review with a POST', async () => {
    const fetchMock = stubFetch(200, { session_id: 's', questions: [] })
    await startReview()
    const [path, init] = fetchMock.mock.calls[0]
    expect(path).toBe('/api/mastery/review/start')
    expect(init.method).toBe('POST')
  })

  it('submits the session id and answers as JSON', async () => {
    const fetchMock = stubFetch(200, { score: '1/1' })
    await submitReview('abc', { q1: 'A' })
    const [path, init] = fetchMock.mock.calls[0]
    expect(path).toBe('/api/mastery/review/submit')
    expect(JSON.parse(init.body)).toEqual({ session_id: 'abc', answers: { q1: 'A' } })
  })

  it('surfaces the server message on failure', async () => {
    stubFetch(502, { detail: 'Review generation failed.' })
    const error = await startReview().catch(e => e)
    expect(error.status).toBe(502)
    expect(error.message).toBe('Review generation failed.')
  })
})
