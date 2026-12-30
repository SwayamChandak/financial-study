import { useEffect, useRef } from 'react'
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, LineSeries, LineStyle, TickMarkType } from 'lightweight-charts'
import { dateTime } from './format'
import { COLORS, FONT } from './theme'

const BULLISH = { position: 'belowBar', shape: 'arrowUp', color: COLORS.gain }
const BEARISH = { position: 'aboveBar', shape: 'arrowDown', color: COLORS.loss }
const NEUTRAL = { position: 'aboveBar', shape: 'circle', color: COLORS.brand }
const PATTERN_STYLES = {
  bullish_marubozu: { ...BULLISH, label: 'Bullish marubozu' },
  bearish_marubozu: { ...BEARISH, label: 'Bearish marubozu' },
  doji: { ...NEUTRAL, label: 'Doji' },
  spinning_top: { ...NEUTRAL, color: COLORS.violet, label: 'Spinning top' },
  hammer: { ...BULLISH, label: 'Hammer' },
  hanging_man: { ...BEARISH, label: 'Hanging man' },
  shooting_star: { ...BEARISH, label: 'Shooting star' },
  bullish_engulfing: { ...BULLISH, label: 'Bullish engulfing' },
  bearish_engulfing: { ...BEARISH, label: 'Bearish engulfing' },
  bullish_harami: { ...BULLISH, label: 'Bullish harami' },
  bearish_harami: { ...BEARISH, label: 'Bearish harami' },
  piercing: { ...BULLISH, label: 'Piercing pattern' },
  dark_cloud_cover: { ...BEARISH, label: 'Dark cloud cover' },
  morning_star: { ...BULLISH, label: 'Morning star' },
  evening_star: { ...BEARISH, label: 'Evening star' },
}
const SMA_COLORS = { 20: COLORS.brand, 50: COLORS.info }
export const chartColors = {
  layout: { background: { type: ColorType.Solid, color: COLORS.surface }, textColor: COLORS.text, attributionLogo: true, fontFamily: FONT },
  grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
  rightPriceScale: { borderColor: COLORS.axis },
}

const tickDay = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric' })
const tickTime = new Intl.DateTimeFormat('en-IN', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hour12: false })


function markersFor(points) {
  return [...points].sort((a, b) => a.time - b.time)
}

export default function PriceChart({ candles, type, range, overlay, priceLines, label }) {
  const container = useRef(null)
  const rsiContainer = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
  const lastView = useRef('')
  const linesKey = JSON.stringify(priceLines ?? [])

  useEffect(() => {
    const chart = createChart(container.current, {
      autoSize: true,
      ...chartColors,
      timeScale: {
        borderColor: COLORS.axis,
        timeVisible: range === '1d' || range === '5d',
        tickMarkFormatter: (time, mark) => {
          if (typeof time !== 'number') return ''
          const format = mark === TickMarkType.Time || mark === TickMarkType.TimeWithSeconds ? tickTime : tickDay
          return format.format(new Date(time * 1000))
        },
      },
      localization: { timeFormatter: time => dateTime.format(new Date(time * 1000)) },
    })
    const series = type === 'candlestick'
      ? chart.addSeries(CandlestickSeries, { upColor: COLORS.gain, downColor: COLORS.loss, borderVisible: false, wickUpColor: COLORS.gain, wickDownColor: COLORS.loss })
      : chart.addSeries(LineSeries, { color: COLORS.brand, lineWidth: 2 })
    chartRef.current = chart
    seriesRef.current = series
    lastView.current = ''
    return () => { chart.remove(); chartRef.current = null; seriesRef.current = null }
  }, [type, range])

  useEffect(() => {
    if (!seriesRef.current) return
    seriesRef.current.setData(type === 'line'
      ? candles.map(candle => ({ time: candle.time, value: candle.close }))
      : candles.map(({ time, open, high, low, close }) => ({ time, open, high, low, close })))
    const view = `${type}:${range}`
    if (lastView.current !== view) {
      chartRef.current.timeScale().fitContent()
      lastView.current = view
    }
  }, [candles, type, range])

  useEffect(() => {
    const chart = chartRef.current
    const series = seriesRef.current
    if (!chart || !series || !overlay) return undefined
    const added = []
    const lines = []
    let markers = null
    if (overlay.type === 'sma') {
      for (const period of overlay.periods) {
        const line = chart.addSeries(LineSeries, {
          color: SMA_COLORS[period] ?? COLORS.text, lineWidth: 2,
          priceLineVisible: false, lastValueVisible: false, title: `SMA ${period}`,
        })
        line.setData(overlay.series[String(period)] ?? [])
        added.push(line)
      }
      markers = createSeriesMarkers(series, markersFor(overlay.crosses.map(cross => ({
        time: cross.time,
        position: cross.kind === 'golden' ? 'belowBar' : 'aboveBar',
        shape: cross.kind === 'golden' ? 'arrowUp' : 'arrowDown',
        color: cross.kind === 'golden' ? COLORS.gain : COLORS.loss,
        text: cross.kind === 'golden' ? 'Golden cross' : 'Death cross',
      }))))
    }
    if (overlay.type === 'candles') {
      markers = createSeriesMarkers(series, markersFor(overlay.patterns.map(pattern => {
        const style = PATTERN_STYLES[pattern.kind]
        return { time: pattern.time, position: style.position, shape: style.shape, color: style.color, text: style.label }
      })))
    }
    if (overlay.type === 'levels') {
      for (const level of overlay.levels) {
        const support = level.kind === 'support'
        lines.push(series.createPriceLine({
          price: level.price, color: support ? COLORS.gain : COLORS.loss, lineWidth: 1,
          lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: support ? 'Support' : 'Resistance',
        }))
      }
    }
    return () => {
      if (chartRef.current !== chart) return
      added.forEach(line => chart.removeSeries(line))
      lines.forEach(line => series.removePriceLine(line))
      markers?.detach()
    }
  }, [overlay, type, range])

  useEffect(() => {
    const series = seriesRef.current
    const wanted = JSON.parse(linesKey)
    if (!series || !wanted.length) return undefined
    const created = wanted.map(line => series.createPriceLine({
      price: line.price, color: line.color, lineWidth: 1, lineStyle: LineStyle.Dashed,
      axisLabelVisible: true, title: line.title,
    }))
    return () => {
      if (seriesRef.current !== series) return
      created.forEach(line => series.removePriceLine(line))
    }
  }, [linesKey, type, range])

  useEffect(() => {
    const base = chartRef.current
    if (!base || !rsiContainer.current || overlay?.type !== 'rsi') return undefined
    const rsi = createChart(rsiContainer.current, {
      autoSize: true,
      ...chartColors,
      timeScale: { borderColor: COLORS.axis, visible: true },
    })
    const line = rsi.addSeries(LineSeries, {
      color: COLORS.violet, lineWidth: 2, title: `RSI ${overlay.period}`,
      priceFormat: { type: 'price', precision: 1, minMove: 0.1 },
      autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
    })
    line.setData(overlay.series)
    line.createPriceLine({ price: 70, color: COLORS.loss, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '70' })
    line.createPriceLine({ price: 30, color: COLORS.gain, lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '30' })
    createSeriesMarkers(line, markersFor(overlay.signals.map(signal => ({
      time: signal.time,
      position: signal.kind === 'overbought' ? 'aboveBar' : 'belowBar',
      shape: 'circle',
      color: signal.kind === 'overbought' ? COLORS.loss : COLORS.gain,
      text: signal.kind === 'overbought' ? 'Overbought' : 'Oversold',
    }))))

    let syncing = false
    const onBaseRange = range => {
      if (syncing || !range) return
      syncing = true
      rsi.timeScale().setVisibleRange(range)
      syncing = false
    }
    const onRsiRange = range => {
      if (syncing || !range) return
      syncing = true
      base.timeScale().setVisibleRange(range)
      syncing = false
    }
    const initial = base.timeScale().getVisibleRange()
    if (initial) rsi.timeScale().setVisibleRange(initial)
    base.timeScale().subscribeVisibleTimeRangeChange(onBaseRange)
    rsi.timeScale().subscribeVisibleTimeRangeChange(onRsiRange)
    return () => {
      if (chartRef.current === base) base.timeScale().unsubscribeVisibleTimeRangeChange(onBaseRange)
      rsi.remove()
    }
  }, [overlay, type, range])

  function zoom(factor) {
    const scale = chartRef.current?.timeScale()
    const visible = scale?.getVisibleLogicalRange()
    if (!visible) return
    const center = (visible.from + visible.to) / 2
    const half = Math.max(2, (visible.to - visible.from) * factor / 2)
    scale.setVisibleLogicalRange({ from: center - half, to: center + half })
  }

  return (
    <>
      <div key={`${type}-${range}`} className="market-chart" ref={container} role="img" aria-label={label ?? `${type} stock price chart. Price data is also available in the table below.`} />
      {overlay?.type === 'rsi' && (
        <div className="market-rsi" ref={rsiContainer} role="img" aria-label="Relative Strength Index chart with 70 and 30 levels. Values are not listed in the table." />
      )}
      <div className="market-chart-actions" role="group" aria-label="Chart zoom controls">
        <button type="button" className="btn" onClick={() => zoom(0.7)} aria-label="Zoom in on chart">+</button>
        <button type="button" className="btn" onClick={() => zoom(1.4)} aria-label="Zoom out on chart">−</button>
        <button type="button" className="btn" onClick={() => chartRef.current?.timeScale().fitContent()}>Reset zoom</button>
      </div>
    </>
  )
}
