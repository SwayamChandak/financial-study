import { useCallback, useState, useRef, useEffect } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import rehypeHighlight from 'rehype-highlight'
import 'katex/dist/katex.min.css'
import 'github-markdown-css/github-markdown-dark.css'
import 'highlight.js/styles/github-dark.css'
import LLMSettings, { llmRequest } from './LLMSettings'
import { api } from './api'
import { lastStudied } from './progress'
import MarketPanel from './MarketPanel'
import TradePanel from './TradePanel'
import MasteryPanel from './MasteryPanel'
import { getSummary } from './masteryApi'
import { conceptTags, reviewBadge } from './mastery'
import { trade } from './tradeApi'
import { newlyUnlocked, unlockNotice, unlockedKeys } from './tradeMath'
import { normalizeMathDelimiters } from './markdown'
import { chartLinksIn } from './chartConcepts'
import { ArrowRightIcon, BookIcon, ChartIcon, CloseIcon, LogOutIcon, LogoMark, QuizIcon, ReviewIcon, SendIcon, SettingsIcon, TradeIcon, UserIcon } from './icons'

const STARTER_QUESTIONS = [
  'What is a candlestick chart and how do I read it?',
  'Explain support and resistance with an example.',
  'What does the RSI indicator tell me?',
  'How do stock exchanges like NSE and BSE work?',
]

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

function ConceptChips({ result }) {
  const tags = conceptTags(result)
  if (!tags.length) return null
  return (
    <div className="trade-chips q-concepts" aria-label="Concepts tested">
      {tags.map(tag => <span key={tag} className="trade-chip">{tag}</span>)}
    </div>
  )
}

function QuizOverlay({ quiz, onClose, onGraded }) {
  const [answers, setAnswers] = useState({})
  const [results, setResults] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [quizState, setQuizState] = useState(quiz)
  const [, setRetrying] = useState(false)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    const previousOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.body.style.overflow = previousOverflow }
  }, [])

  useEffect(() => {
    const onKey = e => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])

  function handleSelect(qId, option) {
    if (results) return
    setAnswers(prev => ({ ...prev, [qId]: option }))
    setNotice('')
  }

  async function handleSubmit() {
    if (submitting || results) return
    const unanswered = quizState.questions.filter(q => !answers[q.id])
    if (unanswered.length > 0) {
      setNotice(`Please answer all questions before submitting. ${unanswered.length} still unanswered.`)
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
      onGraded?.()
    } catch (err) {
      setNotice('Error: ' + err.message)
    } finally {
      setSubmitting(false)
    }
  }

  async function handleRetry() {
    setRetrying(true)
    setAnswers({})
    setResults(null)
    setSubmitting(false)
    setNotice('')
    try {
      const data = await api('/api/quiz/generate', { method: 'POST', body: { count: 10 } })
      setQuizState(data)
    } catch (err) {
      setNotice('Error: ' + err.message)
    } finally {
      setRetrying(false)
    }
  }

  if (!quizState) return null

  const answeredCount = quizState.questions.filter(q => answers[q.id]).length

  return (
    <div className="quiz-backdrop" onClick={onClose}>
      <div className="quiz-overlay" role="dialog" aria-modal="true" aria-labelledby="quiz-title" onClick={e => e.stopPropagation()}>
        <div className="quiz-header">
          <h2 id="quiz-title">Knowledge Quiz</h2>
          <span className="quiz-count">{results ? `${quizState.total_questions} questions` : `${answeredCount} of ${quizState.total_questions} answered`}</span>
          <button className="quiz-close" onClick={onClose} aria-label="Close quiz"><CloseIcon /></button>
        </div>

        {results && (
          <div className="quiz-score-bar">
            <span className={`score-label ${results.percentage >= 60 ? 'pass' : 'fail'}`}>
              Score: {results.score} ({results.percentage}%)
            </span>
            <button className="teach-btn quiz-retry-btn" onClick={handleRetry}>
              Try a new quiz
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
                    <ConceptChips result={result} />
                  </div>
                )}
                {result && result.is_correct && (
                  <div className="q-feedback correct-feedback">
                    <p className="q-source">Source: {result.source}</p>
                    <ConceptChips result={result} />
                  </div>
                )}
              </div>
            )
          })}
        </div>

        {notice && <p className="quiz-notice" role="alert">{notice}</p>}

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

function App({ username, signOut }) {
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
  const [tradeOpen, setTradeOpen] = useState(false)
  const [reviewOpen, setReviewOpen] = useState(false)
  const [masterySummary, setMasterySummary] = useState(null)
  const [unlockMessage, setUnlockMessage] = useState('')
  const [llmConfig, setLlmConfig] = useState(null)
  const [llmConfigError, setLlmConfigError] = useState('')
  const [notice, setNotice] = useState('')
  const [previousPos, setPreviousPos] = useState(null)
  const [signingOut, setSigningOut] = useState(false)
  const endRef = useRef(null)
  const knownUnlocks = useRef(null)
  const inputRef = useRef(null)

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
    let active = true
    api('/api/teach/progress')
      .then(progress => { if (active) setPreviousPos(lastStudied(progress.completed)) })
      .catch(() => {})
    return () => { active = false }
  }, [])

  async function checkTradeUnlocks(announce) {
    try {
      const capabilities = await trade('/capabilities')
      const fresh = announce ? newlyUnlocked(knownUnlocks.current, capabilities) : []
      knownUnlocks.current = unlockedKeys(capabilities)
      if (fresh.length) setUnlockMessage(unlockNotice(fresh))
    } catch {
      // The trade panel reports capability errors itself; a missed notice is harmless.
    }
  }

  useEffect(() => {
    checkTradeUnlocks(false)
  }, [])

  const refreshMastery = useCallback(async () => {
    try {
      setMasterySummary(await getSummary())
    } catch {
      // The badge is a hint; the review panel reports its own errors.
    }
  }, [])

  useEffect(() => {
    refreshMastery()
  }, [refreshMastery])

  function closeReview() {
    setReviewOpen(false)
    refreshMastery()
  }

  useEffect(() => {
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    endRef.current?.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth' })
  }, [messages, loading])

  async function sendQuery(text) {
    const query = (typeof text === 'string' ? text : input).trim()
    if (!query || loading) return

    setInput('')
    setNotice('')
    setLoading(true)
    setMessages(prev => [...prev, { text: query, role: 'user' }])

    try {
      const data = await api('/api/chat', { method: 'POST', body: { query } })
      setMessages(prev => [...prev, { text: data.response, role: 'bot' }])
    } catch (err) {
      setMessages(prev => [...prev, { text: 'Error: ' + err.message, role: 'error' }])
    } finally {
      setLoading(false)
      inputRef.current?.focus()
    }
  }

  async function handleTeach(action) {
    if (teachLoading) return
    setTeachLoading(true)
    setNotice('')

    try {
      const endpoint = action === 'start' ? '/api/teach/start' : '/api/teach/next'
      const data = await api(endpoint, { method: 'POST' })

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
      checkTradeUnlocks(true)
    } catch (err) {
      setMessages(prev => [...prev, { text: 'Error: ' + err.message, role: 'error' }])
    } finally {
      setTeachLoading(false)
    }
  }

  async function handleTakeQuiz() {
    if (quizLoading) return
    setQuizLoading(true)
    setNotice('')
    try {
      const data = await api('/api/quiz/generate', { method: 'POST', body: { count: 10 } })
      setQuizData(data)
    } catch (err) {
      setNotice('Could not start the quiz. ' + err.message)
    } finally {
      setQuizLoading(false)
    }
  }

  async function handleSignOut() {
    if (signingOut) return
    setSigningOut(true)
    try {
      await signOut()
    } catch (err) {
      setNotice('Could not sign out. ' + err.message)
      setSigningOut(false)
    }
  }

  function handleKeyDown(e) {
    if (e.key !== 'Enter' || e.shiftKey || e.ctrlKey || e.metaKey || e.altKey) return
    if (e.nativeEvent.isComposing || e.keyCode === 229) return
    e.preventDefault()
    if (!e.repeat) sendQuery()
  }

  const modelLabel = llmConfig?.selection
    ? `${llmConfig.selection.provider}: ${llmConfig.selection.deployment || llmConfig.selection.model}`
    : llmConfig ? `Defaults: ${llmConfig.defaults.chat} / ${llmConfig.defaults.study}`
      : llmConfigError ? 'LLM settings unavailable' : 'Loading LLM settings...'

  return (
    <>
      <a className="skip-link" href="#query-input">Skip to message box</a>
      <header>
        <div className="brand">
          <LogoMark />
          <div className="brand-text">
            <h1>Devraj Pant</h1>
            <span className="subtitle">Your personal finance bro</span>
          </div>
        </div>
        <span className="llm-badge" title={llmConfigError || 'Saved selections expire; reopen settings to refresh.'}>
          {modelLabel}
        </span>
        <button className="teach-btn icon-btn" onClick={() => setLlmSettingsOpen(true)} aria-label="LLM settings">
          <SettingsIcon /><span>LLM settings</span>
        </button>
        <div className="account">
          <span className="account-name" title={`Signed in as ${username}`}>
            <UserIcon size={16} />
            <span className="account-name-text">{username}</span>
          </span>
          <button
            type="button"
            className="teach-btn icon-btn account-signout"
            onClick={handleSignOut}
            disabled={signingOut}
            aria-label="Sign out"
          >
            <LogOutIcon /><span>Sign out</span>
          </button>
        </div>
      </header>

      <nav id="teach-bar" aria-label="Study tools">
        <div className="tool-group" role="group" aria-label="Learn">
          <button
            className="teach-btn restart icon-btn"
            onClick={() => handleTeach('start')}
            disabled={teachLoading}
          >
            <BookIcon /><span>{currentPos ? 'Restart teaching' : 'Start teaching'}</span>
          </button>
          <button
            className="teach-btn next icon-btn"
            onClick={() => handleTeach('next')}
            disabled={teachLoading || teachDone}
          >
            <span>{teachLoading ? 'Loading...' : 'Next chapter'}</span><ArrowRightIcon />
          </button>
        </div>
        <div className="tool-group" role="group" aria-label="Practice and explore">
          <button
            className="teach-btn quiz-btn icon-btn"
            onClick={handleTakeQuiz}
            disabled={quizLoading}
          >
            <QuizIcon /><span>{quizLoading ? 'Generating...' : 'Take quiz'}</span>
          </button>
          <button
            className="teach-btn review-btn icon-btn"
            onClick={() => setReviewOpen(true)}
            aria-label={reviewBadge(masterySummary) ? `Daily review, ${reviewBadge(masterySummary)} due` : 'Daily review'}
          >
            <ReviewIcon /><span>Daily review</span>
            {reviewBadge(masterySummary) > 0 && (
              <span className="review-badge" aria-hidden="true">{reviewBadge(masterySummary)}</span>
            )}
          </button>
          <button className="teach-btn market-btn icon-btn" onClick={() => openChart(null)}>
            <ChartIcon /><span>Stock prices</span>
          </button>
          <button className="teach-btn trade-open-btn icon-btn" onClick={() => setTradeOpen(true)}>
            <TradeIcon /><span>Paper trade</span>
          </button>
        </div>
        {currentPos && (
          <span id="teach-pos">
            Module {currentPos.module}, Chapter {currentPos.chapter}
            {teachDone && ' — All done!'}
          </span>
        )}
        {!currentPos && previousPos && (
          <span id="teach-pos">
            Last studied: Module {previousPos.module}, Chapter {previousPos.chapter}
          </span>
        )}
      </nav>

      <main id="chat-container" aria-busy={loading}>
        {messages.length === 0 && (
          <section className="empty-state" aria-labelledby="welcome-title">
            <LogoMark size={44} />
            <h2 id="welcome-title">Devraj Pant, your personal finance bro</h2>
            <p>I will walk you through how financial markets work one chapter at a time, then quiz you on it. Pick a place to start, or just ask me anything.</p>
            <div className="starter-cards">
              <button type="button" className="starter-card" onClick={() => handleTeach('start')} disabled={teachLoading}>
                <BookIcon size={22} />
                <strong>Start teaching</strong>
                <span>Read chapter summaries in order.</span>
              </button>
              <button type="button" className="starter-card" onClick={handleTakeQuiz} disabled={quizLoading}>
                <QuizIcon size={22} />
                <strong>Take a quiz</strong>
                <span>Check what you have studied.</span>
              </button>
              <button type="button" className="starter-card" onClick={() => openChart(null)}>
                <ChartIcon size={22} />
                <strong>Explore stock prices</strong>
                <span>Live NSE and BSE charts.</span>
              </button>
            </div>
            <p className="starter-label">Or try asking</p>
            <div className="starter-chips">
              {STARTER_QUESTIONS.map(question => (
                <button key={question} type="button" className="chip" onClick={() => sendQuery(question)} disabled={loading}>
                  {question}
                </button>
              ))}
            </div>
          </section>
        )}
        <div role="log" aria-live="polite" aria-relevant="additions" className="message-log">
          {messages.map((msg, i) => (
            <Message key={i} text={msg.text} role={msg.role} onSeeChart={openChart} />
          ))}
          {loading && (
            <div className="message bot loading" role="status">
              Thinking<span className="loading-dots" aria-hidden="true"><i /><i /><i /></span>
            </div>
          )}
        </div>
        <div ref={endRef} />
      </main>

      {notice && (
        <div className="notice" role="alert">
          <span>{notice}</span>
          <button type="button" className="notice-close" onClick={() => setNotice('')} aria-label="Dismiss message"><CloseIcon size={16} /></button>
        </div>
      )}

      {unlockMessage && (
        <div className="notice notice-info" role="status">
          <span>{unlockMessage}</span>
          <button type="button" className="notice-close" onClick={() => setUnlockMessage('')} aria-label="Dismiss message"><CloseIcon size={16} /></button>
        </div>
      )}

      <div id="input-area">
        <label htmlFor="query-input" className="sr-only">Ask a question</label>
        <input
          ref={inputRef}
          type="text"
          id="query-input"
          placeholder="Ask about financial markets, stocks, economics..."
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={loading}
          autoComplete="off"
          autoFocus
        />
        <button id="send-btn" className="icon-btn" aria-label="Send message" onClick={() => sendQuery()} disabled={loading || !input.trim()}>
          <span>Send</span><SendIcon />
        </button>
      </div>

      {quizData && (
        <QuizOverlay
          quiz={quizData}
          onClose={() => { setQuizData(null) }}
          onGraded={refreshMastery}
        />
      )}
      {llmSettingsOpen && (
        <LLMSettings onClose={() => setLlmSettingsOpen(false)} onChange={setLlmConfig} />
      )}
      {reviewOpen && <MasteryPanel onClose={closeReview} onSummary={setMasterySummary} />}
      {tradeOpen && <TradePanel onClose={() => setTradeOpen(false)} />}
      {marketOpen && <MarketPanel key={marketKey} initialConfig={marketConfig} onClose={() => setMarketOpen(false)} />}
    </>
  )
}

export default App
