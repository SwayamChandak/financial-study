import { useCallback, useEffect, useRef, useState } from 'react'
import { duration, inr, istDateTime, signedInr, signedPercent, pnlClass } from './format'
import { trade } from './tradeApi'
import { chapterLabel, shortSymbol } from './tradeMath'
import { directionBadge, productBadge } from './tradeUi'

function yesNo(value) {
  return value ? 'Yes' : 'No'
}

function Facts({ facts }) {
  const chips = [
    ['P&L', `${signedInr(facts.pnl)} (${signedPercent(facts.pnl_pct)})`, pnlClass(facts.pnl)],
    ['Held', duration(facts.held_seconds)],
    ['Entry to exit', `${inr(facts.entry_price)} to ${inr(facts.exit_price)}`],
    ['Stop-loss set', yesNo(facts.stop_loss_set)],
    ['Target set', yesNo(facts.target_set)],
  ]
  if (facts.reward_to_risk != null) chips.push(['Reward-to-risk', Number(facts.reward_to_risk).toFixed(2)])
  if (facts.trend) chips.push(['Trend', String(facts.trend)])
  if (facts.rsi != null) chips.push(['RSI', Number(facts.rsi).toFixed(1)])
  if (facts.near_support) chips.push(['Near', 'Support'])
  if (facts.near_resistance) chips.push(['Near', 'Resistance'])
  return (
    <ul className="trade-facts" aria-label="Trade facts">
      {chips.map(([label, value, tone = '']) => (
        <li key={`${label}-${value}`}><span>{label}</span><strong className={tone}>{value}</strong></li>
      ))}
    </ul>
  )
}

function failureMessage(error) {
  if (error.status === 502) return `${error.message} Check LLM settings in the page header, then try again.`
  return error.message
}

export default function ReviewView({ position, onBack }) {
  const heading = useRef(null)
  const [review, setReview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async (regenerate, signal) => {
    setLoading(true)
    setError('')
    try {
      const body = regenerate ? { regenerate: true } : {}
      setReview(await trade(`/positions/${position.id}/review`, { method: 'POST', body, signal }))
    } catch (err) {
      if (err.name !== 'AbortError') setError(failureMessage(err))
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [position.id])

  useEffect(() => {
    const controller = new AbortController()
    load(false, controller.signal)
    return () => controller.abort()
  }, [load])

  useEffect(() => { heading.current?.focus() }, [])

  const facts = review?.facts
  return (
    <section className="trade-review" aria-labelledby="trade-review-title" aria-busy={loading}>
      <div className="trade-review-head">
        <button type="button" className="trade-btn" onClick={onBack}>Back to portfolio</button>
        <button type="button" className="trade-btn" onClick={() => load(true)} disabled={loading}>
          {loading && review ? 'Regenerating...' : 'Regenerate review'}
        </button>
      </div>
      <h3 id="trade-review-title" tabIndex={-1} ref={heading}>Trade review: {shortSymbol(position.symbol)}</h3>
      <p className="trade-review-meta">
        <span className="trade-badges">{productBadge(position.product)}{directionBadge(position.direction)}</span>
        {' '}{position.quantity} shares · {inr(position.avg_entry)} to {inr(position.avg_exit)} ·{' '}
        <span className={pnlClass(position.realized_pnl)}>{signedInr(position.realized_pnl)}</span>
      </p>
      {loading && !review && <p className="trade-muted" role="status">Reviewing your trade. This can take a few seconds...</p>}
      {loading && review && <p className="trade-muted" role="status">Generating a fresh review...</p>}
      {error && <p className="trade-error" role="alert">{error}</p>}
      {review && (
        <div className="trade-review-body">
          {facts && <Facts facts={facts} />}
          <p className="trade-review-summary">{review.summary}</p>
          <div className="trade-review-cols">
            <section aria-labelledby="trade-well-title">
              <h4 id="trade-well-title">What went well</h4>
              {review.went_well?.length ? <ul>{review.went_well.map(item => <li key={item}>{item}</li>)}</ul> : <p className="trade-muted">Nothing stood out this time.</p>}
            </section>
            <section aria-labelledby="trade-improve-title">
              <h4 id="trade-improve-title">What to improve</h4>
              {review.issues?.length ? (
                <ul>{review.issues.map(issue => (
                  <li key={issue.observation}>
                    <p>{issue.observation}</p>
                    <p className="trade-chips">
                      {chapterLabel(issue) && <span className="trade-chip">{chapterLabel(issue)}</span>}
                      {issue.studied === false && <span className="trade-tag-muted">Not studied yet</span>}
                    </p>
                  </li>
                ))}</ul>
              ) : <p className="trade-muted">No issues flagged.</p>}
            </section>
          </div>
          <section aria-labelledby="trade-next-title">
            <h4 id="trade-next-title">Next steps</h4>
            {review.next_steps?.length ? <ol>{review.next_steps.map(item => <li key={item}>{item}</li>)}</ol> : <p className="trade-muted">No next steps suggested.</p>}
          </section>
          <p className="trade-muted">
            Generated {istDateTime(review.created_at)} IST{review.model ? ` by ${review.model}` : ''}{review.cached ? ' (saved earlier)' : ''}. AI feedback can be wrong; it is for learning only.
          </p>
        </div>
      )}
    </section>
  )
}
