import { Suspense, forwardRef, lazy, useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import CandleStudy from './CandleStudy'
import { CandleLoader } from './controls'
import LLMSettings, { llmRequest } from './LLMSettings'
import QuizDialog from './QuizDialog'
import Sidebar from './Sidebar'
import { api } from './api'
import { chartLinksIn } from './chartConcepts'
import { ArrowRightIcon, ChartIcon, CloseIcon, QuizIcon, SendIcon, UnlockIcon } from './icons'
import { reviewBadge } from './mastery'
import { getSummary } from './masteryApi'
import { EASE_OUT, SETTLE } from './motion'
import { lastStudied } from './progress'
import { trade } from './tradeApi'
import { newlyUnlocked, unlockNotice, unlockedKeys } from './tradeMath'

// Charts, markdown and maths are heavy, so they load after the first paint.
const loadMarkdown = () => import('./BotMarkdown')
const loadMastery = () => import('./MasteryPanel')
const loadMarket = () => import('./MarketPanel')
const loadTrade = () => import('./TradePanel')
const BotMarkdown = lazy(loadMarkdown)
const MasteryPanel = lazy(loadMastery)
const MarketPanel = lazy(loadMarket)
const TradePanel = lazy(loadTrade)

const STARTER_QUESTIONS = [
  'What is a candlestick chart and how do I read it?',
  'Explain support and resistance with an example.',
  'What does the RSI indicator tell me?',
  'How do stock exchanges like NSE and BSE work?',
]

function Message({ text, role, onSeeChart, children }) {
  if (role !== 'bot') return <div className={`message ${role}`}>{text}</div>
  return (
    <div className="message bot markdown-body">
      <Suspense fallback={<p className="message-plain">{text}</p>}><BotMarkdown text={text} /></Suspense>
      <div className="message-actions">
        {chartLinksIn(text).map(config => (
          <button
            key={`${config.concept}-${config.candlePattern ?? ''}`}
            type="button"
            className="btn"
            aria-label={`See it on a live chart: ${config.candlePattern ?? config.concept}`}
            onClick={() => onSeeChart(config)}
          >
            <ChartIcon size={16} />See it on a live chart
          </button>
        ))}
        {children}
      </div>
    </div>
  )
}

// AnimatePresence measures these two as they leave, so they pass their ref on.
const Hero = forwardRef(function Hero({ started, done, onTeach, onMarket }, ref) {
  return (
    <motion.section
      ref={ref}
      className="hero"
      aria-labelledby="welcome-title"
      exit={{ opacity: 0, y: -24, transition: { duration: 0.2, ease: EASE_OUT } }}
    >
      <div className="hero-copy">
        <h2 id="welcome-title">Learn the market before you risk a rupee.</h2>
        <p>I will walk you through how financial markets work one chapter at a time, quiz you on it, then let you practise with virtual money.</p>
        <div className="hero-actions">
          <button type="button" className="btn btn-primary btn-large" onClick={() => onTeach(started ? 'next' : 'start')} disabled={done}>
            {started ? 'Continue learning' : 'Start teaching'}<ArrowRightIcon />
          </button>
          <button type="button" className="btn btn-large" onClick={onMarket}>Explore stock prices</button>
        </div>
      </div>
      <CandleStudy />
    </motion.section>
  )
})

const Starters = forwardRef(function Starters({ onAsk }, ref) {
  return (
    <motion.section ref={ref} className="starters" aria-labelledby="starters-title" exit={{ opacity: 0, transition: { duration: 0.12 } }}>
      <h3 id="starters-title">Or start with a question</h3>
      <ul>
        {STARTER_QUESTIONS.map(question => (
          <li key={question}>
            <button type="button" onClick={() => onAsk(question)}><span>{question}</span><ArrowRightIcon size={16} /></button>
          </li>
        ))}
      </ul>
    </motion.section>
  )
})

function Notice({ tone, role, icon, onDismiss, children }) {
  return (
    <motion.div
      layout="position"
      className={`notice notice-${tone}`}
      role={role}
      initial={{ opacity: 0, y: 16, scale: 0.97 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      exit={{ opacity: 0, scale: 0.97, transition: { duration: 0.14 } }}
      transition={{ type: 'spring', duration: 0.4, bounce: 0.2 }}
    >
      {icon}
      <span>{children}</span>
      <button type="button" className="icon-only" onClick={onDismiss} aria-label="Dismiss message"><CloseIcon size={16} /></button>
    </motion.div>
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
  const logRef = useRef(null)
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

  // Fetch the heavy panels once the page has settled so they open without a wait.
  useEffect(() => {
    const timer = setTimeout(() => {
      for (const load of [loadMarkdown, loadMastery, loadMarket, loadTrade]) load().catch(() => {})
    }, 1200)
    return () => clearTimeout(timer)
  }, [])

  // Ready to type on a computer. On a phone this would open the keyboard and hide the page.
  useEffect(() => {
    if (window.matchMedia('(hover: hover)').matches) inputRef.current?.focus({ preventScroll: true })
  }, [])

  function closeReview() {
    setReviewOpen(false)
    refreshMastery()
  }

  // A new answer is read from its first line, so bring its start into view, not its end.
  useEffect(() => {
    const items = logRef.current.children
    if (!items.length) return
    const answered = messages.at(-1)?.role === 'bot' && !loading && !teachLoading
    const asked = answered && messages.at(-2)?.role === 'user'
    const target = items[asked ? messages.length - 2 : items.length - 1]
    const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches
    target.scrollIntoView({ behavior: reduceMotion ? 'auto' : 'smooth', block: answered ? 'start' : 'end' })
  }, [messages, loading, teachLoading])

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
    }
  }

  async function handleTeach(action) {
    if (teachLoading) return
    setTeachLoading(true)
    setNotice('')

    try {
      const endpoint = action === 'start' ? '/api/teach/start' : '/api/teach/next'
      const data = await api(endpoint, { method: 'POST' })
      const message = {
        text: `## Module ${data.module}, Chapter ${data.chapter}\n\n${data.summary}`,
        role: 'bot',
        chapter: true,
      }
      setMessages(prev => (action === 'start' ? [message] : [...prev, message]))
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

  const busy = loading || teachLoading
  const started = Boolean(currentPos || previousPos)
  const empty = messages.length === 0 && !busy
  const position = currentPos
    ? `Module ${currentPos.module}, Chapter ${currentPos.chapter}${teachDone ? '. All done!' : ''}`
    : previousPos ? `Last studied: Module ${previousPos.module}, Chapter ${previousPos.chapter}` : ''
  const openPanel = quizData ? 'quiz' : reviewOpen ? 'review' : tradeOpen ? 'trade' : marketOpen ? 'market' : ''

  return (
    <div className="shell">
      <a className="skip-link" href="#query-input">Skip to message box</a>
      <Sidebar
        username={username}
        modelLabel={modelLabel}
        modelTitle={llmConfigError || 'Saved selections expire; reopen settings to refresh.'}
        position={position}
        started={started}
        done={teachDone}
        teaching={teachLoading}
        quizLoading={quizLoading}
        reviewDue={reviewBadge(masterySummary)}
        open={openPanel}
        onTeach={handleTeach}
        onQuiz={handleTakeQuiz}
        onReview={() => setReviewOpen(true)}
        onMarket={() => openChart(null)}
        onTrade={() => setTradeOpen(true)}
        onSettings={() => setLlmSettingsOpen(true)}
        onSignOut={handleSignOut}
        signingOut={signingOut}
      />

      <motion.main className={`stage${empty ? ' is-empty' : ''}`} layoutScroll>
        <AnimatePresence mode="popLayout">
          {empty && <Hero key="hero" started={started} done={teachDone} onTeach={handleTeach} onMarket={() => openChart(null)} />}
        </AnimatePresence>

        <div id="chat-container" aria-busy={busy}>
          <div ref={logRef} role="log" aria-live="polite" aria-relevant="additions" className="message-log">
            {messages.map((msg, i) => (
              <Message key={i} text={msg.text} role={msg.role} onSeeChart={openChart}>
                {msg.chapter && i === messages.length - 1 && !busy && (
                  <>
                    <button type="button" className="btn" onClick={handleTakeQuiz} disabled={quizLoading}>
                      <QuizIcon size={16} />{quizLoading ? 'Preparing quiz...' : 'Quiz me'}
                    </button>
                    {!teachDone && (
                      <button type="button" className="btn btn-primary" onClick={() => handleTeach('next')}>
                        Next chapter<ArrowRightIcon size={16} />
                      </button>
                    )}
                  </>
                )}
              </Message>
            ))}
            {busy && (
              <div className="message loading" role="status">
                <CandleLoader />{loading ? 'Thinking...' : 'Writing your chapter summary. This can take a minute.'}
              </div>
            )}
          </div>
        </div>

        <motion.div layout="position" transition={SETTLE} className="composer-dock">
          <div className="notices">
            <AnimatePresence>
              {notice && <Notice key="error" tone="error" role="alert" onDismiss={() => setNotice('')}>{notice}</Notice>}
              {unlockMessage && (
                <Notice key="unlock" tone="unlock" role="status" icon={<UnlockIcon size={20} />} onDismiss={() => setUnlockMessage('')}>
                  {unlockMessage}
                </Notice>
              )}
            </AnimatePresence>
          </div>
          <div className="composer">
            <label htmlFor="query-input" className="sr-only">Ask a question</label>
            <input
              ref={inputRef}
              type="text"
              id="query-input"
              placeholder="Ask me about the markets"
              value={input}
              onChange={e => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              autoComplete="off"
            />
            <button
              type="button"
              id="send-btn"
              aria-label="Send message"
              onClick={() => { sendQuery(); inputRef.current?.focus() }}
              disabled={loading || !input.trim()}
            >
              <SendIcon />
            </button>
          </div>
        </motion.div>

        <AnimatePresence mode="popLayout">
          {empty && <Starters key="starters" onAsk={sendQuery} />}
        </AnimatePresence>
      </motion.main>

      <AnimatePresence>
        {quizData && <QuizDialog key="quiz" quiz={quizData} onClose={() => setQuizData(null)} onGraded={refreshMastery} />}
      </AnimatePresence>
      <AnimatePresence>
        {llmSettingsOpen && <LLMSettings key="llm" onClose={() => setLlmSettingsOpen(false)} onChange={setLlmConfig} />}
      </AnimatePresence>
      <Suspense fallback={null}>
        <AnimatePresence>
          {reviewOpen && <MasteryPanel key="review" onClose={closeReview} onSummary={setMasterySummary} />}
        </AnimatePresence>
      </Suspense>
      <Suspense fallback={null}>
        <AnimatePresence>
          {tradeOpen && <TradePanel key="trade" onClose={() => setTradeOpen(false)} />}
        </AnimatePresence>
      </Suspense>
      <Suspense fallback={null}>
        <AnimatePresence>
          {marketOpen && <MarketPanel key={marketKey} initialConfig={marketConfig} onClose={() => setMarketOpen(false)} />}
        </AnimatePresence>
      </Suspense>
    </div>
  )
}

export default App
