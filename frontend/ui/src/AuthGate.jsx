import { Fragment, useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { api, setUnauthorizedHandler } from './api'
import { PASSWORD_HELP, USERNAME_HELP, credentialsProblem } from './authRules'
import CandleStudy from './CandleStudy'
import { CandleLoader, SwapLabel, Toggle } from './controls'
import { EyeIcon, EyeOffIcon, LogoMark } from './icons'
import { SETTLE } from './motion'

const MODES = {
  login: { submit: 'Sign in', busy: 'Signing in...', path: '/api/auth/login', password: 'current-password' },
  register: { submit: 'Create account', busy: 'Creating account...', path: '/api/auth/register', password: 'new-password' },
}

function FieldHelp({ show, id, children }) {
  return (
    <AnimatePresence initial={false}>
      {show && (
        <motion.p
          id={id}
          className="auth-help"
          initial={{ height: 0, opacity: 0 }}
          animate={{ height: 'auto', opacity: 1 }}
          exit={{ height: 0, opacity: 0 }}
          transition={{ ...SETTLE, duration: 0.35 }}
        >{children}</motion.p>
      )}
    </AnimatePresence>
  )
}

function AuthForm({ expired, onAuthenticated }) {
  const [mode, setMode] = useState('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const usernameRef = useRef(null)
  const errorRef = useRef(null)
  const config = MODES[mode]

  useEffect(() => { usernameRef.current?.focus() }, [])
  useEffect(() => { if (error) errorRef.current?.focus() }, [error])

  function chooseMode(next) {
    if (busy) return
    setMode(next)
    setError('')
    setPassword('')
    setShowPassword(false)
  }

  async function handleSubmit(event) {
    event.preventDefault()
    if (busy) return
    const name = username.trim()
    const problem = credentialsProblem(mode, name, password)
    if (problem) {
      setError(problem)
      return
    }
    setBusy(true)
    setError('')
    try {
      const user = await api(config.path, { method: 'POST', body: { username: name, password } })
      onAuthenticated(user)
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  return (
    <main className="auth-screen">
      <section className="auth-card" aria-labelledby="auth-title">
        <div className="auth-brand">
          <LogoMark size={44} />
          <h1 id="auth-title">Devraj Pant</h1>
          <p className="auth-tagline">Your personal finance bro</p>
        </div>

        <Toggle
          className="toggle-fill"
          label="Account options"
          options={Object.entries(MODES).map(([key, item]) => [key, item.submit])}
          value={mode}
          onChange={chooseMode}
        />

        {expired && !error && (
          <p className="auth-notice" role="status">Your session ended. Sign in again to continue.</p>
        )}

        <form className="auth-form" onSubmit={handleSubmit} noValidate aria-busy={busy}>
          <div className="auth-field">
            <label htmlFor="auth-username">Username</label>
            <input
              ref={usernameRef}
              id="auth-username"
              name="username"
              type="text"
              autoComplete="username"
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              maxLength={32}
              value={username}
              readOnly={busy}
              aria-describedby={mode === 'register' ? 'auth-username-help' : undefined}
              onChange={e => setUsername(e.target.value)}
            />
            <FieldHelp show={mode === 'register'} id="auth-username-help">{USERNAME_HELP}</FieldHelp>
          </div>

          <div className="auth-field">
            <label htmlFor="auth-password">Password</label>
            <div className="auth-password">
              <input
                id="auth-password"
                name="password"
                type={showPassword ? 'text' : 'password'}
                autoComplete={config.password}
                maxLength={128}
                value={password}
                readOnly={busy}
                aria-describedby={mode === 'register' ? 'auth-password-help' : undefined}
                onChange={e => setPassword(e.target.value)}
              />
              <button
                type="button"
                className="icon-only auth-reveal"
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                aria-pressed={showPassword}
                onClick={() => setShowPassword(shown => !shown)}
              >
                {showPassword ? <EyeOffIcon /> : <EyeIcon />}
              </button>
            </div>
            <FieldHelp show={mode === 'register'} id="auth-password-help">{PASSWORD_HELP}</FieldHelp>
          </div>

          {error && <p ref={errorRef} className="auth-error" role="alert" tabIndex={-1}>{error}</p>}

          <button type="submit" className="btn btn-primary btn-large" disabled={busy}>
            <SwapLabel id={`${mode}-${busy}`}>{busy ? config.busy : config.submit}</SwapLabel>
          </button>
        </form>
      </section>
      <div className="auth-aside">
        <p className="auth-pitch">Learn the market before you risk a rupee.</p>
        <CandleStudy />
      </div>
    </main>
  )
}

function AuthLoading() {
  return (
    <main className="auth-screen auth-checking">
      <div className="auth-loading" role="status">
        <LogoMark size={44} />
        <span><CandleLoader />Loading Devraj Pant...</span>
      </div>
    </main>
  )
}

export default function AuthGate({ children }) {
  const [status, setStatus] = useState('checking')
  const [user, setUser] = useState(null)
  const [expired, setExpired] = useState(false)
  const [session, setSession] = useState(0)

  useEffect(() => {
    let active = true
    api('/api/auth/me')
      .then(me => { if (active) { setUser(me); setStatus('authed') } })
      .catch(() => { if (active) setStatus('anon') })
    return () => { active = false }
  }, [])

  useEffect(() => {
    setUnauthorizedHandler(() => {
      setUser(null)
      setExpired(true)
      setStatus('anon')
    })
    return () => setUnauthorizedHandler(null)
  }, [])

  const handleAuthenticated = useCallback(me => {
    setUser(me)
    setExpired(false)
    setSession(n => n + 1)
    setStatus('authed')
  }, [])

  const signOut = useCallback(async () => {
    await api('/api/auth/logout', { method: 'POST' })
    setUser(null)
    setExpired(false)
    setStatus('anon')
  }, [])

  if (status === 'checking') return <AuthLoading />
  if (status === 'anon') return <AuthForm expired={expired} onAuthenticated={handleAuthenticated} />
  return <Fragment key={session}>{children({ username: user.username, signOut })}</Fragment>
}
