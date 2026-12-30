import { useEffect, useMemo, useRef, useState } from 'react'
import { motion } from 'motion/react'
import { CANDLES, describeCandle, movingAverage, spreadLabels } from './candleShapes'
import { money } from './format'
import { PILL } from './motion'
import { RollingNumber } from './Rolling'

const HEIGHT = 250
const PAD = 14
const LABEL_WIDTH = 52
const FIRST = 5
const LAST = CANDLES.length - 1
const PARTS = [['high', 'High'], ['open', 'Open'], ['close', 'Close'], ['low', 'Low']]
const PRICES = [['open', 'Open'], ['high', 'High'], ['low', 'Low'], ['close', 'Close']]
const AVERAGE = movingAverage(CANDLES, 5)
const WHOLE = { maximumFractionDigits: 0 }

function clampIndex(index) {
  return Math.min(LAST, Math.max(0, index))
}

/** An interactive example chart: point at a candle and it explains itself. */
export default function CandleStudy() {
  const box = useRef(null)
  const [width, setWidth] = useState(0)
  const [picked, setPicked] = useState(FIRST)

  useEffect(() => {
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)))
    observer.observe(box.current)
    return () => observer.disconnect()
  }, [])

  const scene = useMemo(() => {
    if (!width) return null
    const top = Math.max(...CANDLES.map(candle => candle.high))
    const bottom = Math.min(...CANDLES.map(candle => candle.low))
    const y = price => PAD + ((top - price) / (top - bottom)) * (HEIGHT - PAD * 2)
    const step = (width - LABEL_WIDTH) / CANDLES.length
    const x = index => step * (index + 0.5)
    const points = AVERAGE.map((value, index) => (value == null ? null : `${x(index).toFixed(1)},${y(value).toFixed(1)}`)).filter(Boolean)
    return { x, y, step, body: Math.max(4, Math.min(16, step * 0.58)), average: `M${points.join('L')}` }
  }, [width])

  const candle = CANDLES[picked]
  const { title, text } = describeCandle(candle)
  const labels = scene ? spreadLabels(PARTS.map(([key]) => scene.y(candle[key])), 15, 10, HEIGHT - 6) : []

  function pickAt(event) {
    if (!scene) return
    const { left } = box.current.getBoundingClientRect()
    setPicked(clampIndex(Math.floor((event.clientX - left) / scene.step)))
  }

  function onKeyDown(event) {
    const keys = { ArrowRight: picked + 1, ArrowUp: picked + 1, ArrowLeft: picked - 1, ArrowDown: picked - 1, Home: 0, End: LAST }
    if (!(event.key in keys)) return
    event.preventDefault()
    setPicked(clampIndex(keys[event.key]))
  }

  return (
    <figure className="study">
      <div
        ref={box}
        className="study-chart"
        style={{ height: HEIGHT }}
        role="slider"
        tabIndex={0}
        aria-label="Example candlestick chart. Choose a candle to read it."
        aria-valuemin={1}
        aria-valuemax={CANDLES.length}
        aria-valuenow={picked + 1}
        aria-valuetext={`Candle ${picked + 1}. ${title}. ${text} ${PRICES.map(([key, label]) => `${label} ${money.format(candle[key])}`).join(', ')}.`}
        onPointerMove={pickAt}
        onPointerDown={pickAt}
        onKeyDown={onKeyDown}
      >
        {scene && (
          <svg width={width} height={HEIGHT} aria-hidden="true">
            <motion.rect
              className="study-band" y={0} width={scene.step} height={HEIGHT} rx={6}
              initial={false} animate={{ x: scene.x(picked) - scene.step / 2 }} transition={PILL}
            />
            <path className="study-average" d={scene.average} pathLength={1} />
            {CANDLES.map((item, index) => {
              const top = scene.y(Math.max(item.open, item.close))
              const bottom = scene.y(Math.min(item.open, item.close))
              return (
                <g key={index} className={`study-candle ${item.close >= item.open ? 'up' : 'down'}`} style={{ '--i': index }}>
                  <line x1={scene.x(index)} x2={scene.x(index)} y1={scene.y(item.high)} y2={scene.y(item.low)} />
                  <rect x={scene.x(index) - scene.body / 2} y={top} width={scene.body} height={Math.max(1.5, bottom - top)} rx={1.5} />
                </g>
              )
            })}
            <g className="study-anatomy">
              {PARTS.map(([key, label], index) => (
                <g key={key}>
                  <motion.g initial={false} animate={{ x: scene.x(picked) + scene.body / 2 + 3, y: scene.y(candle[key]) }} transition={PILL}>
                    <line x2={width} />
                  </motion.g>
                  <motion.g initial={false} animate={{ y: labels[index] }} transition={PILL}>
                    <rect x={width - LABEL_WIDTH + 8} y={-8} width={LABEL_WIDTH} height={16} />
                    <text x={width} textAnchor="end" dy="0.35em">{label}</text>
                  </motion.g>
                </g>
              ))}
            </g>
          </svg>
        )}
      </div>
      <figcaption>
        <div className="study-reading">
          <strong>{title}</strong>
          <p>{text}</p>
        </div>
        <dl className="study-prices">
          {PRICES.map(([key, label]) => (
            <div key={key}><dt>{label}</dt><dd><RollingNumber value={candle[key]} format={WHOLE} /></dd></div>
          ))}
        </dl>
        <p className="study-note">Example prices. Move across the chart to read each candle.</p>
      </figcaption>
    </figure>
  )
}
