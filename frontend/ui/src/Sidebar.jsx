import { AnimatePresence, motion } from 'motion/react'
import { CandleLoader } from './controls'
import { ArrowRightIcon, BookIcon, ChartIcon, LogOutIcon, LogoMark, QuizIcon, ReviewIcon, SettingsIcon, TradeIcon } from './icons'

function NavItem({ icon: ItemIcon, label, active, busy, badge, ...props }) {
  return (
    <button type="button" className="nav-item" aria-haspopup="dialog" data-active={active || undefined} {...props}>
      <ItemIcon />
      <span>{label}</span>
      {busy && <CandleLoader />}
      <AnimatePresence initial={false}>
        {badge > 0 && (
          <motion.span
            key={badge}
            className="nav-badge"
            aria-hidden="true"
            initial={{ scale: 0.4, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            transition={{ type: 'spring', duration: 0.4, bounce: 0.4 }}
          >{badge}</motion.span>
        )}
      </AnimatePresence>
    </button>
  )
}

export default function Sidebar({
  username, modelLabel, modelTitle, position, started, done, teaching, quizLoading, reviewDue, open,
  onTeach, onQuiz, onReview, onMarket, onTrade, onSettings, onSignOut, signingOut,
}) {
  return (
    <header className="sidebar">
      <div className="brand">
        <LogoMark />
        <div className="brand-text">
          <h1>Devraj Pant</h1>
          <span>Your personal finance bro</span>
        </div>
      </div>

      <nav className="sidebar-tools" aria-label="Study tools">
        <div className="study-card" role="group" aria-label="Learn">
          {position && <p className="study-position">{position}</p>}
          <button type="button" className="btn study-next" onClick={() => onTeach(started ? 'next' : 'start')} disabled={teaching || done}>
            <span>{teaching ? 'Loading...' : started ? 'Next chapter' : 'Start teaching'}</span>
            {teaching ? <CandleLoader /> : <ArrowRightIcon />}
          </button>
        </div>
        <div className="nav-list" role="group" aria-label="Practice and explore">
          <NavItem icon={QuizIcon} label={quizLoading ? 'Preparing quiz' : 'Take quiz'} active={open === 'quiz'} busy={quizLoading} onClick={onQuiz} disabled={quizLoading} />
          <NavItem icon={ReviewIcon} label="Daily review" active={open === 'review'} badge={reviewDue} onClick={onReview}
            aria-label={reviewDue ? `Daily review, ${reviewDue} due` : 'Daily review'} />
          <NavItem icon={ChartIcon} label="Stock prices" active={open === 'market'} onClick={onMarket} />
          <NavItem icon={TradeIcon} label="Paper trade" active={open === 'trade'} onClick={onTrade} />
          {started && (
            <button type="button" className="nav-item" onClick={() => onTeach('start')} disabled={teaching}>
              <BookIcon /><span>Restart teaching</span>
            </button>
          )}
        </div>
      </nav>

      <div className="sidebar-foot">
        <button type="button" className="nav-item model-item" onClick={onSettings} aria-haspopup="dialog" aria-label="LLM settings" title={modelTitle}>
          <SettingsIcon />
          <span className="model-text"><strong>LLM settings</strong><small>{modelLabel}</small></span>
        </button>
        <div className="account">
          <span className="avatar" aria-hidden="true">{username.slice(0, 1).toUpperCase()}</span>
          <span className="account-name" title={`Signed in as ${username}`}>{username}</span>
          <button type="button" className="icon-only" onClick={onSignOut} disabled={signingOut} aria-label="Sign out" title="Sign out">
            <LogOutIcon />
          </button>
        </div>
      </div>
    </header>
  )
}
