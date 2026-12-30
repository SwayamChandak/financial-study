import { useCallback, useEffect, useRef, useState } from 'react'
import {
  accuracyPercent,
  formatAccuracy,
  formatDue,
  formatNextReview,
  groupByModule,
  labelText,
  optionEntries,
  remainingNote,
  summaryCards,
} from './mastery'
import { getConcepts, getSummary, startReview, submitReview } from './masteryApi'

const TABS = [
  { id: 'review', label: 'Review' },
  { id: 'mastery', label: 'Mastery' },
]

function ConceptChip({ name, label, due }) {
  return (
    <span className="trade-chip mastery-chip">
      {name}
      {label && <span className="mastery-chip-meta">{labelText(label)}</span>}
      {due && <span className="mastery-chip-meta">{due}</span>}
    </span>
  )
}

function ReviewResults({ results, onDone }) {
  return (
    <div className="mastery-results">
      <p className="mastery-score" role="status">
        <span className={`score-label ${results.percentage >= 60 ? 'pass' : 'fail'}`}>
          Score: {results.score} ({results.percentage}%)
        </span>
      </p>
      <ol className="mastery-result-list">
        {results.results.map(item => (
          <li key={item.question_id} className={`mastery-result ${item.is_correct ? 'is-correct' : 'is-wrong'}`}>
            <p className="q-text">{item.question}</p>
            <p className="mastery-verdict">
              {item.is_correct ? 'Correct' : `Incorrect. You chose ${item.user_answer || 'nothing'}; the answer is ${item.correct_answer}.`}
              {!item.is_correct && item.options?.[item.correct_answer] && ` ${item.options[item.correct_answer]}`}
            </p>
            {item.explanation && <p className="mastery-explanation">{item.explanation}</p>}
            {item.concepts?.length > 0 && (
              <div className="trade-chips" aria-label="Concepts tested">
                {item.concepts.map(concept => (
                  <ConceptChip
                    key={concept.name}
                    name={concept.name}
                    label={concept.label}
                    due={`Next review: ${formatNextReview(concept.due_at)}`}
                  />
                ))}
              </div>
            )}
          </li>
        ))}
      </ol>
      <div className="mastery-actions">
        <button type="button" className="trade-btn trade-btn-primary" onClick={onDone}>Done</button>
      </div>
    </div>
  )
}

function ReviewTab({ summary, summaryError, summaryLoading, onReloadSummary, onReviewed, onDone }) {
  const [phase, setPhase] = useState('intro')
  const [session, setSession] = useState(null)
  const [index, setIndex] = useState(0)
  const [answers, setAnswers] = useState({})
  const [results, setResults] = useState(null)
  const [error, setError] = useState('')
  const heading = useRef(null)
  const alive = useRef(true)

  useEffect(() => {
    alive.current = true
    return () => { alive.current = false }
  }, [])

  useEffect(() => {
    if (phase === 'asking') heading.current?.focus()
  }, [phase, index])

  async function start() {
    setPhase('starting')
    setError('')
    try {
      const data = await startReview()
      if (!alive.current) return
      if (!data.questions.length) {
        setPhase('intro')
        onReloadSummary()
        return
      }
      setSession(data)
      setAnswers({})
      setIndex(0)
      setPhase('asking')
    } catch (err) {
      if (!alive.current) return
      setError(err.message)
      setPhase('intro')
    }
  }

  async function submit() {
    setPhase('submitting')
    setError('')
    try {
      const data = await submitReview(session.session_id, answers)
      if (!alive.current) return
      setResults(data)
      setPhase('results')
      onReviewed(data.summary)
    } catch (err) {
      if (!alive.current) return
      setError(err.message)
      setPhase('asking')
    }
  }

  if (phase === 'results' && results) return <ReviewResults results={results} onDone={onDone} />

  if (phase === 'asking' || phase === 'submitting') {
    const questions = session.questions
    const question = questions[index]
    const selected = answers[question.id]
    const last = index === questions.length - 1
    const busy = phase === 'submitting'
    return (
      <div className="mastery-question">
        <p className="trade-muted" role="status">Question {index + 1} of {questions.length}</p>
        <div className="mastery-progress" aria-hidden="true">
          <span style={{ width: `${((index + (selected ? 1 : 0)) / questions.length) * 100}%` }} />
        </div>
        <fieldset className="mastery-fieldset" disabled={busy}>
          <legend ref={heading} tabIndex={-1} className="q-text">{question.question}</legend>
          <div className="q-options">
            {optionEntries(question.options).map(([key, value]) => (
              <label key={key} className={`q-option${selected === key ? ' selected' : ''}`}>
                <input
                  className="q-radio"
                  type="radio"
                  name={`review-${question.id}`}
                  value={key}
                  checked={selected === key}
                  onChange={() => setAnswers(prev => ({ ...prev, [question.id]: key }))}
                />
                <span className="q-checkbox" aria-hidden="true">{selected === key ? '✓' : ''}</span>
                <span className="q-option-letter">{key}.</span>
                <span className="q-option-text">{value}</span>
              </label>
            ))}
          </div>
        </fieldset>
        {error && <p className="trade-error" role="alert">{error}</p>}
        <div className="mastery-actions">
          {index > 0 && (
            <button type="button" className="trade-btn" disabled={busy} onClick={() => setIndex(index - 1)}>Back</button>
          )}
          {last ? (
            <button type="button" className="trade-btn trade-btn-primary" disabled={busy || Object.keys(answers).length < questions.length} onClick={submit}>
              {busy ? 'Submitting...' : 'Submit answers'}
            </button>
          ) : (
            <button type="button" className="trade-btn trade-btn-primary" disabled={!selected} onClick={() => setIndex(index + 1)}>Next</button>
          )}
        </div>
      </div>
    )
  }

  if (summaryLoading && !summary) return <p className="trade-muted trade-loading" role="status">Loading your review...</p>

  const failure = error || summaryError
  const size = summary?.review_size ?? 0
  return (
    <div className="mastery-intro">
      {failure && (
        <div className="trade-error-box" role="alert">
          <p className="trade-error">{failure}</p>
          <button type="button" className="trade-btn" onClick={error ? start : onReloadSummary} disabled={phase === 'starting'}>
            Try again
          </button>
        </div>
      )}
      {!summaryError && summary && size === 0 && !error && (
        <p className="trade-muted mastery-empty" role="status">
          Nothing due. Finish a chapter or take a quiz to add concepts to your review.
        </p>
      )}
      {summary && size > 0 && (
        <>
          <p className="mastery-lead">
            {size} {size === 1 ? 'question' : 'questions'} ready, about 5 minutes. Concepts you missed come back first.
          </p>
          <div className="mastery-actions">
            <button type="button" className="trade-btn trade-btn-primary" onClick={start} disabled={phase === 'starting'}>
              {phase === 'starting' ? 'Preparing questions...' : 'Start review'}
            </button>
          </div>
          {phase === 'starting' && (
            <p className="trade-muted" role="status">New questions may take a moment to generate.</p>
          )}
        </>
      )}
    </div>
  )
}

function MasteryTab({ summary, concepts, error, loading, onRetry }) {
  if (loading && !concepts) return <p className="trade-muted trade-loading" role="status">Loading your mastery...</p>
  if (error) {
    return (
      <div className="trade-error-box" role="alert">
        <p className="trade-error">{error}</p>
        <button type="button" className="trade-btn" onClick={onRetry}>Try again</button>
      </div>
    )
  }
  if (!concepts?.length) {
    return <p className="trade-muted mastery-empty">No concepts yet. Complete a chapter to start tracking mastery.</p>
  }
  const groups = groupByModule(concepts)
  return (
    <div>
      <dl className="trade-cards mastery-stats">
        {summaryCards(summary).map(card => (
          <div key={card.key} className="trade-card">
            <dt>{card.label}</dt>
            <dd>{card.value}</dd>
          </div>
        ))}
      </dl>
      {groups.map(group => (
        <section key={group.key} className="trade-section" aria-label={group.title}>
          <h3>{group.title}</h3>
          <ul className="mastery-concepts">
            {group.concepts.map(concept => (
              <li key={concept.slug} className="mastery-concept">
                <div className="mastery-concept-head">
                  <strong>{concept.name}</strong>
                  <span className={`trade-chip mastery-label mastery-label-${concept.label}`}>{labelText(concept.label)}</span>
                  {concept.weak && <span className="mastery-weak">Weak</span>}
                </div>
                <div className="mastery-meter">
                  <div className="trade-bar-track" role="img" aria-label={`Accuracy ${formatAccuracy(concept.accuracy)}`}>
                    <span className="trade-bar" style={{ width: `${accuracyPercent(concept.accuracy)}%` }} />
                  </div>
                  <span className="mastery-meter-value">{formatAccuracy(concept.accuracy)}</span>
                </div>
                <p className="trade-help">
                  {concept.attempts > 0 ? `${concept.correct} of ${concept.attempts} correct. ` : ''}
                  {formatDue(concept)}
                </p>
                {remainingNote(concept) && <p className="trade-help">{remainingNote(concept)}</p>}
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  )
}

export default function MasteryPanel({ onClose, onSummary }) {
  const dialog = useRef(null)
  const alive = useRef(true)
  const [tab, setTab] = useState('review')
  const [summary, setSummary] = useState(null)
  const [summaryError, setSummaryError] = useState('')
  const [summaryLoading, setSummaryLoading] = useState(true)
  const [concepts, setConcepts] = useState(null)
  const [conceptsError, setConceptsError] = useState('')
  const [conceptsLoading, setConceptsLoading] = useState(false)

  const loadSummary = useCallback(async () => {
    setSummaryLoading(true)
    setSummaryError('')
    try {
      const data = await getSummary()
      if (!alive.current) return
      setSummary(data)
      onSummary?.(data)
    } catch (err) {
      if (alive.current) setSummaryError(err.message)
    } finally {
      if (alive.current) setSummaryLoading(false)
    }
  }, [onSummary])

  const loadConcepts = useCallback(async () => {
    setConceptsLoading(true)
    setConceptsError('')
    try {
      const data = await getConcepts()
      if (alive.current) setConcepts(data)
    } catch (err) {
      if (alive.current) setConceptsError(err.message)
    } finally {
      if (alive.current) setConceptsLoading(false)
    }
  }, [])

  useEffect(() => {
    alive.current = true
    dialog.current.showModal()
    loadSummary()
    return () => { alive.current = false }
  }, [loadSummary])

  function selectTab(id, focus = false) {
    setTab(id)
    if (id === 'mastery') loadConcepts()
    if (focus) document.getElementById(`mastery-tab-${id}`)?.focus()
  }

  function onTabKeyDown(event) {
    const index = TABS.findIndex(item => item.id === tab)
    const keys = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: TABS.length - 1 }
    if (!(event.key in keys)) return
    event.preventDefault()
    selectTab(TABS[(keys[event.key] + TABS.length) % TABS.length].id, true)
  }

  function reviewed(next) {
    setSummary(next)
    setConcepts(null)
    onSummary?.(next)
  }

  return (
    <dialog ref={dialog} className="trade-dialog mastery-dialog" aria-labelledby="mastery-title" onCancel={event => { event.preventDefault(); onClose() }}>
      <div className="trade-header">
        <div>
          <p className="trade-eyebrow">Short reviews, timed to when you are about to forget.</p>
          <h2 id="mastery-title">Daily review</h2>
        </div>
        <button className="trade-btn" type="button" onClick={onClose}>Close</button>
      </div>

      <div className="trade-tabs" role="tablist" aria-label="Review sections" onKeyDown={onTabKeyDown}>
        {TABS.map(item => (
          <button
            key={item.id}
            id={`mastery-tab-${item.id}`}
            type="button"
            role="tab"
            aria-selected={tab === item.id}
            aria-controls={`mastery-panel-${item.id}`}
            tabIndex={tab === item.id ? 0 : -1}
            onClick={() => selectTab(item.id)}
          >{item.label}</button>
        ))}
      </div>

      <div id="mastery-panel-review" role="tabpanel" aria-labelledby="mastery-tab-review" hidden={tab !== 'review'}>
        <ReviewTab
          summary={summary}
          summaryError={summaryError}
          summaryLoading={summaryLoading}
          onReloadSummary={loadSummary}
          onReviewed={reviewed}
          onDone={onClose}
        />
      </div>
      <div id="mastery-panel-mastery" role="tabpanel" aria-labelledby="mastery-tab-mastery" hidden={tab !== 'mastery'}>
        {tab === 'mastery' && (
          <MasteryTab summary={summary} concepts={concepts} error={conceptsError} loading={conceptsLoading} onRetry={loadConcepts} />
        )}
      </div>
    </dialog>
  )
}
