import { useEffect, useRef } from 'react'
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, LineSeries, LineStyle } from 'lightweight-charts'
import { dateTime } from './format'

const BULLISH = { position: 'belowBar', shape: 'arrowUp', color: '#61d39b' }
const BEARISH = { position: 'aboveBar', shape: 'arrowDown', color: '#ff8585' }
const NEUTRAL = { position: 'aboveBar', shape: 'circle', color: '#f5c518' }
const PATTERN_STYLES = {
  bullish_marubozu: { ...BULLISH, label: 'Bullish marubozu' },
  bearish_marubozu: { ...BEARISH, label: 'Bearish marubozu' },
  doji: { ...NEUTRAL, label: 'Doji' },
  spinning_top: { ...NEUTRAL, color: '#c586ff', label: 'Spinning top' },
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
const SMA_COLORS = { 20: '#f5c518', 50: '#4a9eff' }
export const chartColors = {
  layout: { background: { type: ColorType.Solid, color: '#10151c' }, textColor: '#c4cfdb', attributionLogo: true, fontFamily: '"IBM Plex Sans", system-ui, sans-serif' },
  grid: { vertLines: { color: '#1e2935' }, horzLines: { color: '#1e2935' } },
  rightPriceScale: { borderColor: '#344150' },
}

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
        borderColor: '#344150',
        timeVisible: range === '1d' || range === '5d',
        tickMarkFormatter: time => {
          if (typeof time !== 'number') return ''
          return new Intl.DateTimeFormat('en-IN', {
            timeZone: 'Asia/Kolkata', month: 'short', day: 'numeric',
            ...(range === '1d' || range === '5d' ? { hour: '2-digit', minute: '2-digit' } : {}),
          }).format(new Date(time * 1000))
        },
      },
      localization: { timeFormatter: time => dateTime.format(new Date(time * 1000)) },
    })
    const series = type === 'candlestick'
      ? chart.addSeries(CandlestickSeries, { upColor: '#61d39b', downColor: '#ff8585', borderVisible: true, wickUpColor: '#61d39b', wickDownColor: '#ff8585' })
      : chart.addSeries(LineSeries, { color: '#f5c518', lineWidth: 2 })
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
          color: SMA_COLORS[period] ?? '#c4cfdb', lineWidth: 2,
          priceLineVisible: false, lastValueVisible: false, title: `SMA ${period}`,
        })
        line.setData(overlay.series[String(period)] ?? [])
        added.push(line)
      }
      markers = createSeriesMarkers(series, markersFor(overlay.crosses.map(cross => ({
        time: cross.time,
        position: cross.kind === 'golden' ? 'belowBar' : 'aboveBar',
        shape: cross.kind === 'golden' ? 'arrowUp' : 'arrowDown',
        color: cross.kind === 'golden' ? '#61d39b' : '#ff8585',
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
          price: level.price, color: support ? '#61d39b' : '#ff8585', lineWidth: 1,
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
      timeScale: { borderColor: '#344150', visible: true },
    })
    const line = rsi.addSeries(LineSeries, {
      color: '#c586ff', lineWidth: 2, title: `RSI ${overlay.period}`,
      priceFormat: { type: 'price', precision: 1, minMove: 0.1 },
      autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
    })
    line.setData(overlay.series)
    line.createPriceLine({ price: 70, color: '#ff8585', lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '70' })
    line.createPriceLine({ price: 30, color: '#61d39b', lineWidth: 1, lineStyle: LineStyle.Dashed, axisLabelVisible: true, title: '30' })
    createSeriesMarkers(line, markersFor(overlay.signals.map(signal => ({
      time: signal.time,
      position: signal.kind === 'overbought' ? 'aboveBar' : 'belowBar',
      shape: 'circle',
      color: signal.kind === 'overbought' ? '#ff8585' : '#61d39b',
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
      <div className="market-chart" ref={container} role="img" aria-label={label ?? `${type} stock price chart. Price data is also available in the table below.`} />
      {overlay?.type === 'rsi' && (
        <div className="market-rsi" ref={rsiContainer} role="img" aria-label="Relative Strength Index chart with 70 and 30 levels. Values are not listed in the table." />
      )}
      <div className="market-chart-actions" aria-label="Chart zoom controls">
        <button type="button" onClick={() => zoom(0.7)} aria-label="Zoom in on chart">+</button>
        <button type="button" onClick={() => zoom(1.4)} aria-label="Zoom out on chart">−</button>
        <button type="button" onClick={() => chartRef.current?.timeScale().fitContent()}>Reset zoom</button>
      </div>
    </>
  )
}
