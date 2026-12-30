import { useEffect, useState } from 'react'
import NumberFlow from '@number-flow/react'
import { motion } from 'motion/react'
import { SETTLE } from './motion'

const TRANSFORM = { duration: 520, easing: 'cubic-bezier(.2, .9, .2, 1)' }
const OPACITY = { duration: 240, easing: 'ease-out' }
const TWO = { minimumFractionDigits: 2, maximumFractionDigits: 2 }
const RUPEES = { style: 'currency', currency: 'INR', ...TWO }

/** A number whose digits roll to the next value when it changes. */
export function RollingNumber({ value, format = TWO, suffix }) {
  if (typeof value !== 'number' || !Number.isFinite(value)) return '—'
  return <NumberFlow value={value} locales="en-IN" format={format} suffix={suffix} transformTiming={TRANSFORM} opacityTiming={OPACITY} />
}

export function Rupees({ value, signed = false }) {
  return <RollingNumber value={value} format={signed ? { ...RUPEES, signDisplay: 'exceptZero' } : RUPEES} />
}

export function Percent({ value, signed = false }) {
  return <RollingNumber value={value} format={signed ? { ...TWO, signDisplay: 'exceptZero' } : TWO} suffix="%" />
}

/** Result ring: the arc and the number travel together from zero to the final score. */
export function ScoreRing({ percentage, passed }) {
  const [shown, setShown] = useState(0)
  useEffect(() => { setShown(percentage) }, [percentage])
  return (
    <div className={`score-ring ${passed ? 'pass' : 'fail'}`} aria-hidden="true">
      <svg viewBox="0 0 96 96">
        <circle className="score-ring-track" cx="48" cy="48" r="42" />
        {percentage > 0 && (
          <motion.circle
            className="score-ring-arc" cx="48" cy="48" r="42" transform="rotate(-90 48 48)"
            initial={{ pathLength: 0 }} animate={{ pathLength: percentage / 100 }} transition={{ ...SETTLE, duration: 0.9 }}
          />
        )}
      </svg>
      <span><RollingNumber value={shown} format={{ maximumFractionDigits: 0 }} suffix="%" /></span>
    </div>
  )
}
