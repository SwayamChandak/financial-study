import { useState, useRef, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import rehypeHighlight from 'rehype-highlight'
import 'katex/dist/katex.min.css'
import 'github-markdown-css/github-markdown-dark.css'
import 'highlight.js/styles/github-dark.css'
import LLMSettings, { llmRequest } from './LLMSettings'
import MarketPanel from './MarketPanel'
import { normalizeMathDelimiters } from './markdown'
import { chartLinksIn } from './chartConcepts'

function Message({ text, role, onSeeChart }) {
  if (role === 'bot') {
    const links = onSeeChart ? chartLinksIn(text) : []
    return (
      <div className={`message ${role} markdown-body`}>
        <ReactMarkdown
          remarkPlugins={[remarkGfm, remarkMath]}
          rehypePlugins={[rehypeKatex, rehypeHighlight]}
        >
          {normalizeMathDelimiters(text)}
        </ReactMarkdown>
        {links.map(config => (
          <button
            key={`${config.concept}-${config.candlePattern ?? ''}`}
            type="button"
            className="see-chart-btn"
            aria-label={`See it on a live chart: ${config.candlePattern ?? config.concept}`}
            onClick={() => onSeeChart(config)}
          >
            See it on a live chart
          </button>
        ))}
      </div>
    )
  }
  return (
    <div className={`message ${role}`}>
      {text}
    </div>
  )
}

function QuizOverlay({ quiz, onClose, onSubmit }) {
  const [answers, setAnswers] = useState({})
  const [results, setResults] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [quizState, setQuizState] = useState(quiz)
  const [retrying, setRetrying] = useState(false)

  function handleSelect(qId, option) {
    if (results) return
    setAnswers(prev => ({ ...prev, [qId]: option }))
  }

  async function handleSubmit() {
    if (submitting || results) return
    const unanswered = quizState.questions.filter(q => !answers[q.id])
    if (unanswered.length > 0) {
      alert(`Please answer all questions before submitting. (${unanswered.length} unanswered)`)
      return
    }
    setSubmitting(true)
    try {
      const res = await fetch('/api/quiz/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ quiz_id: quizState.quiz_id, answers }),
      })
      if (!res.ok) {
        const err = await res.text()
        throw new Error(err || 'Submission failed')
      }
      const data = await res.json()
      setResults(data)
    } catch (err) {
      alert('Error: ' + err.message)
    } finally {
      setSubmitting(false)
    }
  }

  async function handleRetry() {
    setRetrying(true)
    setAnswers({})
    setResults(null)
    setSubmitting(false)
    try {
      const res = await fetch('/api/quiz/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ count: 10 }),
      })
      if (!res.ok) {
        const err = await res.text()
        throw new Error(err || 'Generation failed')
      }
      const data = await res.json()
      setQuizState(data)
    } catch (err) {
      alert('Error: ' + err.message)
    } finally {
      setRetrying(false)
    }
  }

  if (!quizState) return null

  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = previousOverflow }
  }, [])

  return (
    <div className="quiz-backdrop" onClick={onClose}>
      <div className="quiz-overlay" role="dialog" aria-modal="true" aria-labelledby="quiz-title" onClick={e => e.stopPropagation()}>
        <div className="quiz-header">
          <h2 id="quiz-title">Knowledge Quiz</h2>
          <span className="quiz-count">{quizState.total_questions} Questions</span>
          <button className="quiz-close" onClick={onClose} aria-label="Close quiz">&times;</button>
        </div>

        {results && (
          <div className="quiz-score-bar">
            <span className={`score-label ${results.percentage >= 60 ? 'pass' : 'fail'}`}>
              Score: {results.score} ({results.percentage}%)
            </span>
            <button className="teach-btn quiz-retry-btn" onClick={handleRetry}>
              Retry Quiz
            </button>
          </div>
        )}

        <div className="quiz-body">
          {quizState.questions.map(q => {
            const result = results?.results?.find(r => r.question_id === String(q.id))
            const selected = answers[q.id]
            return (
              <div key={q.id} className={`quiz-question ${result ? 'reviewed' : ''}`}>
                <p className="q-text">{q.id}. {q.question}</p>
                <div className="q-options">
                  {Object.entries(q.options).map(([key, val]) => {
                    const isSelected = selected === key
                    const isCorrect = result && result.correct_answer === key
                    const isWrong = result && isSelected && result.user_answer === key && !result.is_correct
                    let cls = 'q-option'
                    if (isSelected && !result) cls += ' selected'
                    if (result) {
                      if (isCorrect) cls += ' correct'
                      if (isWrong) cls += ' wrong'
                    }
                    return (
                      <label key={key} className={cls}>
                        <input
                          className="q-radio"
                          type="radio"
                          name={`question-${q.id}`}
                          value={key}
                          checked={isSelected}
                          disabled={Boolean(result)}
                          onChange={() => handleSelect(q.id, key)}
                        />
                        <span className="q-checkbox" aria-hidden="true">
                          {result
                            ? (isCorrect ? '✓' : isWrong ? '✗' : '')
                            : (isSelected ? '✓' : '')
                          }
                        </span>
                        <span className="q-option-letter">{key}.</span>
                        <span className="q-option-text">{val}</span>
                      </label>
                    )
                  })}
                </div>
                {result && !result.is_correct && (
                  <div className="q-feedback">
                    <p><strong>Correct answer:</strong> {result.correct_answer}</p>
                    <p><strong>Explanation:</strong> {result.explanation}</p>
                    {result.source && (
                      <p className="q-source">Source: {result.source}</p>
                    )}
                  </div>
                )}
                {result && result.is_correct && (
                  <div className="q-feedback correct-feedback">
                    <p className="q-source">Source: {result.source}</p>
                  </div>
                )}
              </div>
            )
          })}
        </div>

        <div className="quiz-footer">
          {!results ? (
            <button
              className="teach-btn quiz-submit-btn"
              onClick={handleSubmit}
              disabled={submitting}
            >
              {submitting ? 'Submitting...' : 'Submit Answers'}
            </button>
          ) : (
            <button className="teach-btn quiz-close-btn" onClick={onClose}>
              Close
            </button>
          )}
        </div>
      </div>
    </div>
  )
}

function App() {
  const [messages, setMessages] = useState([])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [teachLoading, setTeachLoading] = useState(false)
  const [currentPos, setCurrentPos] = useState(null)
  const [teachDone, setTeachDone] = useState(false)
  const [quizLoading, setQuizLoading] = useState(false)
  const [quizData, setQuizData] = useState(null)
  const [llmSettingsOpen, setLlmSettingsOpen] = useState(false)
  const [marketOpen, setMarketOpen] = useState(false)
  const [marketConfig, setMarketConfig] = useState(null)
  const [marketKey, setMarketKey] = useState(0)
  const [llmConfig, setLlmConfig] = useState(null)
  const [llmConfigError, setLlmConfigError] = useState('')
  const endRef = useRef(null)

  function openChart(config) {
    setMarketConfig(config)
    setMarketKey(key => key + 1)
    setMarketOpen(true)
  }

  useEffect(() => {
    let active = true
    llmRequest('config')
      .then(config => { if (active) setLlmConfig(config) })
      .catch(err => { if (active) setLlmConfigError(err.message) })
    return () => { active = false }
  }, [])

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function sendQuery() {
    const query = input.trim()
    if (!query || loading) return

    setInput('')
    setLoading(true)
    setMessages(prev => [...prev, { text: query, role: 'user' }])

    try {
      const res = await fetch('/api/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query }),
      })

      if (!res.ok) {
        const errText = await res.text()
        throw new Error(errText || `Request failed (${res.status})`)
      }

      const data = await res.json()
      setMessages(prev => [...prev, { text: data.response, role: 'bot' }])
    } catch (err) {
      setMessages(prev => [...prev, { text: 'Error: ' + err.message, role: 'error' }])
    } finally {
      setLoading(false)
    }
  }

  async function handleTeach(action) {
    if (teachLoading) return
    setTeachLoading(true)

    try {
      const endpoint = action === 'start' ? '/api/teach/start' : '/api/teach/next'
      const res = await fetch(endpoint, { method: 'POST' })

      if (!res.ok) {
        const errText = await res.text()
        throw new Error(errText || `Request failed (${res.status})`)
      }

      const data = await res.json()

      if (action === 'start') {
        setMessages([{
          text: `**Teaching Mode — Module ${data.module}, Chapter ${data.chapter}**\n\n${data.summary}`,
          role: 'bot',
        }])
      } else {
        setMessages(prev => [...prev, {
          text: `**Module ${data.module}, Chapter ${data.chapter}**\n\n${data.summary}`,
          role: 'bot',
        }])
      }

      setCurrentPos({ module: data.module, chapter: data.chapter })
      setTeachDone(data.done)
    } catch (err) {
      setMessages(prev => [...prev, { text: 'Error: ' + err.message, role: 'error' }])
    } finally {
      setTeachLoading(false)
    }
  }

  async function handleTakeQuiz() {
    if (quizLoading) return
    setQuizLoading(true)
    try {
      const res = await fetch('/api/quiz/generate', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ count: 10 }),
      })
      if (!res.ok) {
        const err = await res.json()
        throw new Error(err.error || `Request failed (${res.status})`)
      }
      const data = await res.json()
      setQuizData(data)
    } catch (err) {
      alert('Error: ' + err.message)
    } finally {
      setQuizLoading(false)
    }
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      sendQuery()
    }
  }

  return (
    <>
      <header>
        <div className="dot" />
        <h1>Financial Study</h1>
        <span className="subtitle">— Chatbot</span>
        <span className="llm-badge" title={llmConfigError || 'Saved selections expire; reopen settings to refresh.'}>
          {llmConfig?.selection
            ? `${llmConfig.selection.provider}: ${llmConfig.selection.deployment || llmConfig.selection.model}`
            : llmConfig ? `Defaults: ${llmConfig.defaults.chat} / ${llmConfig.defaults.study}`
              : llmConfigError ? 'LLM settings unavailable' : 'Loading LLM settings...'}
        </span>
        <button className="teach-btn" onClick={() => setLlmSettingsOpen(true)}>LLM settings</button>
      </header>

      <div id="teach-bar">
        <button
          className="teach-btn restart"
          onClick={() => handleTeach('start')}
          disabled={teachLoading}
        >
          Restart Teaching
        </button>
        <button
          className="teach-btn next"
          onClick={() => handleTeach('next')}
          disabled={teachLoading || teachDone}
        >
          {teachLoading ? 'Loading...' : 'Next Chapter'}
        </button>
        <button
          className="teach-btn quiz-btn"
          onClick={handleTakeQuiz}
          disabled={quizLoading}
        >
          {quizLoading ? 'Generating...' : 'Take Quiz'}
        </button>
        <button className="teach-btn" onClick={() => openChart(null)}>Stock prices</button>
        {currentPos && (
          <span id="teach-pos">
            Module {currentPos.module}, Chapter {currentPos.chapter}
            {teachDone && ' — All done!'}
          </span>
        )}
      </div>

      <div id="chat-container" aria-busy={loading}>
        {messages.length === 0 && (
          <div className="empty-state">
            Ask a question or use the teaching buttons above to read chapter summaries.
          </div>
        )}
        <div role="log" aria-live="polite" aria-relevant="additions" className="message-log">
          {messages.map((msg, i) => (
            <Message key={i} text={msg.text} role={msg.role} onSeeChart={openChart} />
          ))}
          {loading && (
            <div className="message bot loading" role="status">Thinking<span className="loading-dots" aria-hidden="true">...</span></div>
          )}
        </div>
        <div ref={endRef} />
      </div>

      <div id="input-area">
        <input
          type="text"
          id="query-input"
          placeholder="Ask about financial markets, stocks, economics..."
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={loading}
          autoFocus
        />
        <button id="send-btn" onClick={sendQuery} disabled={loading || !input.trim()}>
          Send
        </button>
      </div>

      {quizData && (
        <QuizOverlay
          quiz={quizData}
          onClose={() => { setQuizData(null) }}
        />
      )}
      {llmSettingsOpen && (
        <LLMSettings onClose={() => setLlmSettingsOpen(false)} onChange={setLlmConfig} />
      )}
      {marketOpen && <MarketPanel key={marketKey} initialConfig={marketConfig} onClose={() => setMarketOpen(false)} />}
    </>
  )
}

export default App
