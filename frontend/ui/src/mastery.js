const DAY_MS = 24 * 60 * 60 * 1000

export const LABELS = {
  new: 'New',
  learning: 'Learning',
  reviewing: 'Reviewing',
  mastered: 'Mastered',
}

export function labelText(label) {
  return LABELS[label] ?? 'New'
}

export function formatAccuracy(accuracy) {
  if (accuracy === null || accuracy === undefined || Number.isNaN(accuracy)) return '—'
  return `${Math.round(accuracy * 100)}%`
}

export function accuracyPercent(accuracy) {
  if (typeof accuracy !== 'number' || Number.isNaN(accuracy)) return 0
  return Math.min(100, Math.max(0, Math.round(accuracy * 100)))
}

export function formatNextReview(dueAt, now = Date.now()) {
  if (!dueAt) return 'Not scheduled'
  const due = new Date(dueAt).getTime()
  if (Number.isNaN(due)) return 'Not scheduled'
  const remaining = due - now
  if (remaining <= 0) return 'Due now'
  const days = Math.round(remaining / DAY_MS)
  if (days === 0) return 'Later today'
  if (days === 1) return 'Tomorrow'
  return `In ${days} days`
}

export function formatDue(concept, now = Date.now()) {
  if (!concept.attempts) return 'Not reviewed yet'
  if (concept.due) return 'Due now'
  return formatNextReview(concept.due_at, now)
}

export function sortWeakFirst(concepts) {
  return [...concepts].sort((a, b) => (
    Number(b.weak) - Number(a.weak)
    || Number(b.due) - Number(a.due)
    || a.name.localeCompare(b.name)
  ))
}

export function groupByModule(concepts) {
  const groups = new Map()
  for (const concept of concepts) {
    if (!groups.has(concept.module_no)) {
      groups.set(concept.module_no, {
        key: `module-${concept.module_no}`,
        module_no: concept.module_no,
        title: `Module ${concept.module_no}`,
        concepts: [],
      })
    }
    groups.get(concept.module_no).concepts.push(concept)
  }
  return [...groups.values()]
    .sort((a, b) => a.module_no - b.module_no)
    .map(group => ({ ...group, concepts: sortWeakFirst(group.concepts) }))
}

export function remainingNote(concept) {
  const remaining = Array.isArray(concept?.remaining) ? concept.remaining : []
  if (!remaining.length) return ''
  const chapters = remaining.map(([, chapter]) => chapter).join(', ')
  return remaining.length === 1
    ? `Also taught in chapter ${chapters}. It counts toward this concept once you study that chapter.`
    : `Also taught in chapters ${chapters}. They count toward this concept as you study them.`
}

export function summaryCards(summary) {
  if (!summary) return []
  return [
    { key: 'accuracy', label: 'Accuracy', value: formatAccuracy(summary.accuracy) },
    { key: 'due', label: 'Due now', value: String(summary.due ?? 0) },
    { key: 'weak', label: 'Weak concepts', value: String(summary.weak ?? 0) },
    { key: 'tracked', label: 'Tracked', value: `${summary.tracked ?? 0} of ${summary.total ?? 0}` },
  ]
}

export function reviewBadge(summary) {
  const size = Number(summary?.review_size)
  return Number.isFinite(size) && size > 0 ? size : 0
}

export function optionEntries(options) {
  return Object.entries(options ?? {}).sort(([a], [b]) => a.localeCompare(b))
}

export function conceptTags(result) {
  return Array.isArray(result?.concepts)
    ? result.concepts.map(item => (typeof item === 'string' ? item : item?.name)).filter(Boolean)
    : []
}
