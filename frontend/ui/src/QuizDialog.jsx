import { useRef, useState } from 'react'
import { api } from './api'
import { Loading, SwapLabel } from './controls'
import Dialog from './Dialog'
import { CheckIcon, CloseIcon } from './icons'
import { conceptTags } from './mastery'
import { ScoreRing } from './Rolling'

function ConceptChips({ result }) {
  const tags = conceptTags(result)
  if (!tags.length) return null
  return (
    <div className="trade-chips q-concepts" aria-label="Concepts tested">
      {tags.map(tag => <span key={tag} className="trade-chip">{tag}</span>)}
    </div>
  )
}

function Question({ question, index, selected, result, disabled, onSelect }) {
  return (
    <fieldset className="quiz-question" style={{ '--i': index }} disabled={disabled}>
      <legend className="q-text"><span className="q-number">{question.id}</span>{question.question}</legend>
      <div className="q-options">
        {Object.entries(question.options).map(([key, value]) => {
          const isSelected = selected === key
          const isCorrect = result && result.correct_answer === key
          const isWrong = result && isSelected && !result.is_correct
          const state = isCorrect ? ' correct' : isWrong ? ' wrong' : isSelected && !result ? ' selected' : ''
          return (
            <label key={key} className={`q-option${state}`}>
              <input
                className="q-radio"
                type="radio"
                name={`question-${question.id}`}
                value={key}
                checked={isSelected}
                disabled={Boolean(result)}
                onChange={() => onSelect(question.id, key)}
              />
              <span className="q-key" aria-hidden="true">
                {isCorrect ? <CheckIcon size={15} /> : isWrong ? <CloseIcon size={15} /> : key}
              </span>
              <span className="q-option-text">{value}</span>
              {isCorrect && <span className="sr-only">Correct answer</span>}
              {isWrong && <span className="sr-only">Your answer, incorrect</span>}
            </label>
          )
        })}
      </div>
      {result && (
        <div className="q-feedback">
          {!result.is_correct && <p>{result.explanation}</p>}
          {result.source && <p className="q-source">Source: {result.source}</p>}
          <ConceptChips result={result} />
        </div>
      )}
    </fieldset>
  )
}

export default function QuizDialog({ quiz, onClose, onGraded }) {
  const [answers, setAnswers] = useState({})
  const [results, setResults] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [quizState, setQuizState] = useState(quiz)
  const [retrying, setRetrying] = useState(false)
  const [notice, setNotice] = useState('')
  const scroller = useRef(null)

  const total = quizState.questions.length
  const answered = quizState.questions.filter(question => answers[question.id]).length

  function handleSelect(id, option) {
    if (results) return
    setAnswers(prev => ({ ...prev, [id]: option }))
    setNotice('')
  }

  async function handleSubmit() {
    if (submitting || results) return
    if (answered < total) {
      setNotice(`Please answer all questions before submitting. ${total - answered} still unanswered.`)
      return
    }
    setSubmitting(true)
    setNotice('')
    try {
      const data = await api('/api/quiz/submit', {
        method: 'POST',
        body: { quiz_id: quizState.quiz_id, answers },
      })
      setResults(data)
      scroller.current?.scrollTo({ top: 0 })
      onGraded?.()
    } catch (err) {
      setNotice('Error: ' + err.message)
    } finally {
      setSubmitting(false)
    }
  }

  async function handleRetry() {
    if (retrying) return
    setRetrying(true)
    setNotice('')
    try {
      const data = await api('/api/quiz/generate', { method: 'POST', body: { count: 10 } })
      setQuizState(data)
      setAnswers({})
      setResults(null)
      scroller.current?.scrollTo({ top: 0 })
    } catch (err) {
      setNotice('Error: ' + err.message)
    } finally {
      setRetrying(false)
    }
  }

  const passed = results?.percentage >= 60

  return (
    <Dialog
      className="quiz-dialog"
      titleId="quiz-title"
      title="Knowledge quiz"
      subtitle={results ? `${total} questions` : `${answered} of ${total} answered`}
      closeLabel="Close quiz"
      onClose={onClose}
      onBackdrop={results || answered === 0 ? onClose : undefined}
      scrollRef={scroller}
      header={!results && (
        <div className="progress-track" aria-hidden="true"><span style={{ '--p': answered / total }} /></div>
      )}
      footer={(
        <div className="dialog-foot">
          {notice && <p className="quiz-notice" role="alert">{notice}</p>}
          {results ? (
            <>
              <button type="button" className="btn" onClick={onClose}>Close</button>
              <button type="button" className="btn btn-primary" onClick={handleRetry} disabled={retrying}>
                <SwapLabel id={retrying}>{retrying ? 'Preparing a new quiz...' : 'Try a new quiz'}</SwapLabel>
              </button>
            </>
          ) : (
            <button type="button" className="btn btn-primary" onClick={handleSubmit} disabled={submitting}>
              <SwapLabel id={submitting}>{submitting ? 'Submitting...' : 'Submit answers'}</SwapLabel>
            </button>
          )}
        </div>
      )}
    >
      {results && (
        <div className="score-panel" role="status">
          <ScoreRing percentage={results.percentage} passed={passed} />
          <div>
            <p className="score-title">You scored {results.score}<span className="sr-only"> ({results.percentage}%)</span></p>
            <p className="trade-muted">{passed ? 'Good work. The notes below cover anything you missed.' : 'Read the notes below, then try a new quiz.'}</p>
          </div>
        </div>
      )}
      {retrying && <Loading>Writing new questions. This can take a moment.</Loading>}
      <div key={quizState.quiz_id} className={`quiz-questions${results ? ' reviewed' : ''}`}>
        {quizState.questions.map((question, index) => (
          <Question
            key={question.id}
            question={question}
            index={index}
            selected={answers[question.id]}
            result={results?.results?.find(item => item.question_id === String(question.id))}
            disabled={submitting}
            onSelect={handleSelect}
          />
        ))}
      </div>
    </Dialog>
  )
}
