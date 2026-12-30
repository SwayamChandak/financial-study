// Made-up prices used to teach how a candle is read. Not market data.
const SCALE = 12
const SHAPES = [
  // open, high, low, close
  [100, 104, 98, 103], [103, 106, 101, 105], [105, 107, 100, 101], [101, 103, 95, 96],
  [96, 98, 90, 92], [92, 94.4, 82, 94], [94, 101, 93.6, 100.4], [100.4, 103, 97, 101],
  [101, 105, 99.5, 101.3], [101.3, 109, 100.8, 108.4], [108.4, 112, 107, 110], [110, 119, 109.4, 112],
  [112, 113, 104, 105], [105, 107, 101, 103], [103, 105.2, 94, 105], [105, 110.6, 104.6, 110.2],
  [110.2, 114, 108, 113], [113, 117, 111, 112.8], [112.8, 121, 112.2, 120.4], [120.4, 124, 118, 122],
  [122, 131, 121, 124], [124, 124.5, 115.6, 116.2], [116.2, 119, 113, 118], [118, 126, 117.4, 125.2],
  [125.2, 129, 123, 127.5], [127.5, 134, 127, 133.4],
]

export const CANDLES = SHAPES.map(([open, high, low, close]) => ({
  open: open * SCALE, high: high * SCALE, low: low * SCALE, close: close * SCALE,
}))

export function describeCandle({ open, high, low, close }) {
  const range = high - low
  const body = Math.abs(close - open)
  const upper = high - Math.max(open, close)
  const lower = Math.min(open, close) - low
  const up = close >= open
  if (!range || body / range < 0.1) {
    return { title: 'Doji', text: 'It opened and closed at almost the same price. Neither side won.' }
  }
  if (lower >= body * 2 && lower > upper * 2) {
    return { title: 'Long lower wick', text: 'The price fell, then buyers pushed it back up before the close.' }
  }
  if (upper >= body * 2 && upper > lower * 2) {
    return { title: 'Long upper wick', text: 'The price rose, then sellers pushed it back down before the close.' }
  }
  if (body / range > 0.8) {
    return up
      ? { title: 'Strong up candle', text: 'It closed near its high. Buyers led for most of the session.' }
      : { title: 'Strong down candle', text: 'It closed near its low. Sellers led for most of the session.' }
  }
  return up
    ? { title: 'Up candle', text: 'It closed above where it opened.' }
    : { title: 'Down candle', text: 'It closed below where it opened.' }
}

export function movingAverage(candles, period) {
  return candles.map((_, index) => {
    if (index < period - 1) return null
    const span = candles.slice(index - period + 1, index + 1)
    return span.reduce((sum, candle) => sum + candle.close, 0) / period
  })
}

/** Nudges label positions apart so that none sit closer than `gap`, keeping their order. */
export function spreadLabels(positions, gap, min, max) {
  const order = positions.map((_, index) => index).sort((a, b) => positions[a] - positions[b])
  const placed = [...positions]
  let floor = min
  for (const index of order) {
    placed[index] = Math.max(placed[index], floor)
    floor = placed[index] + gap
  }
  let ceiling = max
  for (const index of order.reverse()) {
    placed[index] = Math.min(placed[index], ceiling)
    ceiling = placed[index] - gap
  }
  return placed
}
