import { api } from './api'

export function mastery(path, options = {}) {
  return api(`/api/mastery${path}`, options)
}

export const getSummary = () => mastery('/summary')

export const getConcepts = () => mastery('/concepts')

export const startReview = () => mastery('/review/start', { method: 'POST' })

export const submitReview = (sessionId, answers) => mastery('/review/submit', {
  method: 'POST',
  body: { session_id: sessionId, answers },
})
