export function lastStudied(completed) {
  if (!Array.isArray(completed) || completed.length === 0) return null
  const [module, chapter] = completed.reduce((best, pair) => (
    pair[0] > best[0] || (pair[0] === best[0] && pair[1] > best[1]) ? pair : best
  ))
  return { module, chapter }
}
