import { useId } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { EASE_OUT, PILL } from './motion'

/** The highlight that slides between options in a group. */
export function Pill({ id, className = '' }) {
  return <motion.span layoutId={id} className={`pill ${className}`} style={{ borderRadius: 8 }} transition={PILL} aria-hidden="true" />
}

export function Toggle({ label, options, value, onChange, className = '' }) {
  const id = useId()
  return (
    <div className={`toggle ${className}`} role="group" aria-label={label}>
      {options.map(([key, text]) => (
        <button key={key} type="button" aria-pressed={value === key} onClick={() => { if (key !== value) onChange(key) }}>
          {value === key && <Pill id={id} />}
          <span>{text}</span>
        </button>
      ))}
    </div>
  )
}

export function Tabs({ tabs, value, onChange, idPrefix, label }) {
  const pill = useId()

  function select(id, focus = false) {
    onChange(id)
    if (focus) document.getElementById(`${idPrefix}-tab-${id}`)?.focus()
  }

  function onKeyDown(event) {
    const index = tabs.findIndex(item => item.id === value)
    const keys = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }
    if (!(event.key in keys)) return
    event.preventDefault()
    select(tabs[(keys[event.key] + tabs.length) % tabs.length].id, true)
  }

  return (
    <div className="toggle tabs" role="tablist" aria-label={label} onKeyDown={onKeyDown}>
      {tabs.map(item => (
        <button
          key={item.id}
          id={`${idPrefix}-tab-${item.id}`}
          type="button"
          role="tab"
          aria-selected={value === item.id}
          aria-controls={`${idPrefix}-panel-${item.id}`}
          tabIndex={value === item.id ? 0 : -1}
          onClick={() => select(item.id)}
        >
          {value === item.id && <Pill id={pill} />}
          <span>{item.label}</span>
        </button>
      ))}
    </div>
  )
}

/** Rolls one label out and the next one in when `id` changes, for example Buy to Placing order. */
export function SwapLabel({ id, children }) {
  return (
    <span className="swap">
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={id}
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -10 }}
          transition={{ duration: 0.2, ease: EASE_OUT }}
        >{children}</motion.span>
      </AnimatePresence>
    </span>
  )
}

/** Three small candles that trade up and down while something loads. */
export function CandleLoader() {
  return <span className="candle-loader" aria-hidden="true"><i /><i /><i /></span>
}

export function Loading({ children, className = '' }) {
  return <p className={`loading-line ${className}`} role="status"><CandleLoader />{children}</p>
}

export function Skeleton({ label, className = '', count = 1 }) {
  return (
    <div className={`skeletons ${className}`} role="status">
      <span className="sr-only">{label}</span>
      {Array.from({ length: count }, (_, index) => <span key={index} className="skeleton" aria-hidden="true" />)}
    </div>
  )
}
