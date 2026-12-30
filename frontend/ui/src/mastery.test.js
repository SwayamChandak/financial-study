import { describe, expect, it } from 'vitest'
import {
  accuracyPercent,
  conceptTags,
  formatAccuracy,
  formatDue,
  formatNextReview,
  groupByModule,
  labelText,
  optionEntries,
  remainingNote,
  reviewBadge,
  sortWeakFirst,
  summaryCards,
} from './mastery'

const NOW = Date.parse('2026-01-01T09:00:00Z')
const DAY = 24 * 60 * 60 * 1000

describe('labels and accuracy', () => {
  it('maps labels and falls back to New', () => {
    expect(labelText('mastered')).toBe('Mastered')
    expect(labelText('mystery')).toBe('New')
  })

  it('formats accuracy as a percentage or a dash', () => {
    expect(formatAccuracy(0.667)).toBe('67%')
    expect(formatAccuracy(0)).toBe('0%')
    expect(formatAccuracy(null)).toBe('—')
    expect(formatAccuracy(undefined)).toBe('—')
  })

  it('clamps the accuracy bar width', () => {
    expect(accuracyPercent(0.5)).toBe(50)
    expect(accuracyPercent(1.4)).toBe(100)
    expect(accuracyPercent(null)).toBe(0)
  })
})

describe('formatNextReview', () => {
  it('describes due now, later today, tomorrow and days ahead', () => {
    expect(formatNextReview(new Date(NOW - 1000).toISOString(), NOW)).toBe('Due now')
    expect(formatNextReview(new Date(NOW + 3 * 60 * 60 * 1000).toISOString(), NOW)).toBe('Later today')
    expect(formatNextReview(new Date(NOW + DAY).toISOString(), NOW)).toBe('Tomorrow')
    expect(formatNextReview(new Date(NOW + 6 * DAY).toISOString(), NOW)).toBe('In 6 days')
  })

  it('handles missing or invalid dates', () => {
    expect(formatNextReview(null, NOW)).toBe('Not scheduled')
    expect(formatNextReview('nonsense', NOW)).toBe('Not scheduled')
  })
})

describe('formatDue', () => {
  it('prefers the due flag and handles unreviewed concepts', () => {
    expect(formatDue({ attempts: 0 }, NOW)).toBe('Not reviewed yet')
    expect(formatDue({ attempts: 2, due: true, due_at: null }, NOW)).toBe('Due now')
    expect(formatDue({ attempts: 2, due: false, due_at: new Date(NOW + 2 * DAY).toISOString() }, NOW)).toBe('In 2 days')
  })
})

describe('sorting and grouping', () => {
  const concepts = [
    { name: 'Zeta', weak: false, due: false, module_no: 1, chapter_no: 2 },
    { name: 'Alpha', weak: false, due: true, module_no: 1, chapter_no: 2 },
    { name: 'Mid', weak: true, due: false, module_no: 1, chapter_no: 2 },
    { name: 'Other', weak: false, due: false, module_no: 1, chapter_no: 1 },
  ]

  it('puts weak concepts first, then due, then by name', () => {
    expect(sortWeakFirst(concepts.slice(0, 3)).map(c => c.name)).toEqual(['Mid', 'Alpha', 'Zeta'])
  })

  it('does not mutate its input', () => {
    const copy = [...concepts]
    sortWeakFirst(concepts)
    expect(concepts).toEqual(copy)
  })

  it('groups by module in order with weak first inside each group', () => {
    const groups = groupByModule([
      { name: 'Two', weak: false, due: false, module_no: 2 },
      ...concepts,
    ])
    expect(groups.map(g => g.title)).toEqual(['Module 1', 'Module 2'])
    expect(groups[0].concepts.map(c => c.name)).toEqual(['Mid', 'Alpha', 'Other', 'Zeta'])
  })

  it('returns no groups for no concepts', () => {
    expect(groupByModule([])).toEqual([])
  })
})

describe('remainingNote', () => {
  it('is empty when every chapter is studied', () => {
    expect(remainingNote({ remaining: [] })).toBe('')
    expect(remainingNote({})).toBe('')
  })

  it('names the chapters still to study, singular and plural', () => {
    expect(remainingNote({ remaining: [[1, 3]] })).toContain('chapter 3')
    expect(remainingNote({ remaining: [[1, 3], [1, 10]] })).toContain('chapters 3, 10')
  })
})

describe('summary helpers', () => {
  it('builds the stat cards', () => {
    const cards = summaryCards({ accuracy: 0.75, due: 3, weak: 1, tracked: 4, total: 10 })
    expect(cards.map(c => c.value)).toEqual(['75%', '3', '1', '4 of 10'])
    expect(summaryCards(null)).toEqual([])
  })

  it('reports the review badge only when positive', () => {
    expect(reviewBadge({ review_size: 4 })).toBe(4)
    expect(reviewBadge({ review_size: 0 })).toBe(0)
    expect(reviewBadge(null)).toBe(0)
  })
})

describe('question helpers', () => {
  it('orders options by letter', () => {
    expect(optionEntries({ B: 'two', A: 'one' })).toEqual([['A', 'one'], ['B', 'two']])
    expect(optionEntries(undefined)).toEqual([])
  })

  it('extracts concept names from strings or objects', () => {
    expect(conceptTags({ concepts: ['IPO', { name: 'Stop-loss' }, null] })).toEqual(['IPO', 'Stop-loss'])
    expect(conceptTags({})).toEqual([])
  })
})
