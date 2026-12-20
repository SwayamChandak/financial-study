import { describe, expect, it } from 'vitest'
import { lastStudied } from './progress'

describe('lastStudied', () => {
  it('returns null when nothing is completed', () => {
    expect(lastStudied([])).toBeNull()
    expect(lastStudied(undefined)).toBeNull()
  })

  it('picks the highest module, then chapter', () => {
    expect(lastStudied([[1, 1], [1, 3], [2, 1], [1, 9]])).toEqual({ module: 2, chapter: 1 })
    expect(lastStudied([[3, 2], [3, 10], [3, 4]])).toEqual({ module: 3, chapter: 10 })
  })
})
