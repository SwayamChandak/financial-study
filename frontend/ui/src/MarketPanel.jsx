import { useEffect, useMemo, useRef, useState } from 'react'
import { CandlestickSeries, ColorType, createChart, createSeriesMarkers, LineSeries, LineStyle } from 'lightweight-charts'
import { CANDLE_PATTERNS, DEFAULT_BENCHMARK, INDICES, conceptById, filterCandlePatterns } from './chartConcepts'

const RANGES = [
  ['1d', '1D'], ['5d', '5D'], ['1mo', '1M'], ['6mo', '6M'], ['1y', '1Y'], ['2y', '2Y'], ['5y', '5Y'],
]
const OVERLAY_GROUPS = [
  { label: 'Indicators', options: [['sma', 'Moving averages'], ['levels', 'Support & resistance'], ['rsi', 'RSI']] },
  { label: 'Candlestick patterns', options: [['candles', 'Candlestick patterns']] },
  { label: 'Comparison', options: [['compare', 'vs index'], ['correlation', 'Correlation']] },
]
const DAILY_OVERLAYS = new Set(['sma', 'rsi', 'levels', 'candles', 'compare'])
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
const dateTime = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
})
const money = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
const chartColors = {
  layout: { background: { type: ColorType.Solid, color: '#10151c' }, textColor: '#c4cfdb', attributionLogo: true, fontFamily: '"IBM Plex Sans", system-ui, sans-serif' },
  grid: { vertLines: { color: '#1e2935' }, horzLines: { color: '#1e2935' } },
  rightPriceScale: { borderColor: '#344150' },
}

async function request(path, options = {}) {
  const response = await fetch(`/api/market${path}`, options)
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.detail || `Request failed (${response.status})`)
  }
  return response.status === 204 ? null : response.json()
}

function isIntraday(range) {
  return range === '1d' || range === '5d'
}

function exchangeLabel(symbol) {
  if (symbol.startsWith('^')) return 'Index'
  return symbol.endsWith('.NS') ? 'NSE' : 'BSE'
}

function markersFor(points) {
  return [...points].sort((a, b) => a.time - b.time)
}

function PriceChart({ candles, type, range, overlay }) {
  const container = useRef(null)
  const rsiContainer = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
  const lastView = useRef('')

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
      <div className="market-chart" ref={container} role="img" aria-label={`${type} stock price chart. Price data is also available in the table below.`} />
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

function CompareChart({ data }) {
  const container = useRef(null)

  useEffect(() => {
    if (!data.time.length) return undefined
    const chart = createChart(container.current, {
      autoSize: true,
      ...chartColors,
      timeScale: { borderColor: '#344150' },
      localization: { timeFormatter: time => dateTime.format(new Date(time * 1000)) },
    })
    const stock = chart.addSeries(LineSeries, { color: '#f5c518', lineWidth: 2, title: 'Stock' })
    const index = chart.addSeries(LineSeries, { color: '#4a9eff', lineWidth: 2, title: 'Index' })
    stock.setData(data.time.map((time, i) => ({ time, value: data.stock[i] })))
    index.setData(data.time.map((time, i) => ({ time, value: data.benchmark[i] })))
    chart.timeScale().fitContent()
    return () => chart.remove()
  }, [data])

  if (!data.time.length) return <p className="market-muted">Not enough overlapping daily data to compare these two.</p>
  return <div className="market-chart market-compare-chart" ref={container} role="img" aria-label="Stock and index rebased to 100 at the start of the period." />
}

function Scatter({ x, y, labelX, labelY }) {
  const width = 320
  const height = 220
  const pad = 28
  const count = Math.min(x.length, y.length)
  if (!count) return null
  const bound = Math.max(0.0001, x.reduce((m, v) => Math.max(m, Math.abs(v)), 0), y.reduce((m, v) => Math.max(m, Math.abs(v)), 0))
  const sx = value => pad + ((value + bound) / (2 * bound)) * (width - 2 * pad)
  const sy = value => height - pad - ((value + bound) / (2 * bound)) * (height - 2 * pad)
  return (
    <svg className="market-scatter" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Scatter plot of daily returns: ${labelX} against ${labelY}`}>
      <line x1={sx(0)} y1={pad} x2={sx(0)} y2={height - pad} stroke="#344150" />
      <line x1={pad} y1={sy(0)} x2={width - pad} y2={sy(0)} stroke="#344150" />
      {Array.from({ length: count }, (_, i) => (
        <circle key={i} cx={sx(x[i])} cy={sy(y[i])} r="2.5" fill="#4a9eff" fillOpacity="0.6" />
      ))}
      <text x={width / 2} y={height - 6} textAnchor="middle" fontSize="11" fill="#c4cfdb">{labelX} daily return</text>
      <text x={8} y={pad - 10} fontSize="11" fill="#c4cfdb">{labelY}</text>
    </svg>
  )
}

function CorrelationPanel({ defaultA, defaultB }) {
  const [a, setA] = useState(defaultA)
  const [b, setB] = useState(defaultB)
  const [range, setRange] = useState('1y')
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  async function compute(event) {
    event.preventDefault()
    if (busy) return
    setBusy(true)
    setError('')
    setResult(null)
    try {
      const params = new URLSearchParams({ a: a.trim().toUpperCase(), b: b.trim().toUpperCase(), range })
      setResult(await request(`/correlation?${params}`))
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="market-correlation" aria-label="Correlation between two symbols">
      <form className="market-correlation-form" onSubmit={compute}>
        <label>First symbol<input value={a} onChange={event => setA(event.target.value)} maxLength={32} placeholder="RELIANCE.NS" /></label>
        <label>Second symbol<input value={b} onChange={event => setB(event.target.value)} maxLength={32} placeholder="^NSEI" /></label>
        <label>Range<select value={range} onChange={event => setRange(event.target.value)}>
          <option value="1y">1 year</option><option value="2y">2 years</option><option value="5y">5 years</option>
        </select></label>
        <button type="submit" className="market-button" disabled={busy || !a.trim() || !b.trim()}>{busy ? 'Computing...' : 'Compute correlation'}</button>
      </form>
      {error && <p className="market-error" role="alert">{error}</p>}
      {result && (
        <div className="market-correlation-result">
          <p className="market-stat">{result.pearson == null
            ? 'Not enough overlapping data to compute correlation.'
            : <>Correlation r = <strong>{result.pearson.toFixed(2)}</strong> over {result.n} sessions</>}</p>
          <Scatter x={result.returns_a} y={result.returns_b} labelX={result.a} labelY={result.b} />
        </div>
      )}
    </section>
  )
}

export default function MarketPanel({ initialConfig, onClose }) {
  const dialog = useRef(null)
  const [query, setQuery] = useState('')
  const [exchange, setExchange] = useState('NS')
  const [results, setResults] = useState(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [watchlist, setWatchlist] = useState([])
  const [watchError, setWatchError] = useState('')
  const [watchBusy, setWatchBusy] = useState(false)
  const [selected, setSelected] = useState(() => (initialConfig?.symbol ? { symbol: initialConfig.symbol, name: initialConfig.symbol } : null))
  const [range, setRange] = useState(initialConfig?.range ?? '1d')
  const [type, setType] = useState('candlestick')
  const [overlay, setOverlay] = useState(initialConfig?.overlay ?? 'none')
  const [candlePattern, setCandlePattern] = useState(initialConfig?.candlePattern ?? 'all')
  const [benchmark, setBenchmark] = useState(initialConfig?.benchmark ?? DEFAULT_BENCHMARK)
  const [concept] = useState(initialConfig?.concept ?? null)
  const [overlayData, setOverlayData] = useState(null)
  const [overlayError, setOverlayError] = useState('')
  const [overlayLoading, setOverlayLoading] = useState(false)
  const [data, setData] = useState(null)
  const [chartError, setChartError] = useState('')
  const [loading, setLoading] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [page, setPage] = useState(0)

  useEffect(() => {
    dialog.current.showModal()
    const controller = new AbortController()
    request('/watchlist', { signal: controller.signal })
      .then(setWatchlist)
      .catch(error => { if (error.name !== 'AbortError') setWatchError(error.message) })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!selected) return undefined
    const controller = new AbortController()
    let timer
    setLoading(true)
    setChartError('')
    request(`/chart/${encodeURIComponent(selected.symbol)}?range=${range}`, { signal: controller.signal })
      .then(setData)
      .catch(error => { if (error.name !== 'AbortError') setChartError(error.message) })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false)
          timer = setTimeout(() => setRefresh(value => value + 1), 300000)
        }
      })
    return () => { controller.abort(); clearTimeout(timer) }
  }, [selected, range, refresh])

  useEffect(() => {
    setOverlayData(null)
    setOverlayError('')
    if (!selected || !DAILY_OVERLAYS.has(overlay) || isIntraday(range)) {
      setOverlayLoading(false)
      return undefined
    }
    const controller = new AbortController()
    setOverlayLoading(true)
    const path = overlay === 'compare'
      ? `/compare?symbol=${encodeURIComponent(selected.symbol)}&benchmark=${encodeURIComponent(benchmark)}&range=${range}`
      : `/study/${encodeURIComponent(selected.symbol)}?indicator=${overlay}&range=${range}`
    request(path, { signal: controller.signal })
      .then(response => setOverlayData(overlay === 'compare' ? { type: 'compare', ...response } : response.overlay))
      .catch(error => { if (error.name !== 'AbortError') setOverlayError(error.message) })
      .finally(() => { if (!controller.signal.aborted) setOverlayLoading(false) })
    return () => controller.abort()
  }, [selected, range, overlay, benchmark, refresh])

  async function search(event) {
    event.preventDefault()
    if (!query.trim() || searching) return
    setSearching(true)
    setSearchError('')
    setResults(null)
    try {
      const stocks = await request(`/search?q=${encodeURIComponent(query.trim())}`)
      setResults(stocks.filter(stock => stock.symbol.endsWith(`.${exchange}`)))
    } catch (error) {
      setSearchError(error.message)
    } finally {
      setSearching(false)
    }
  }

  function selectStock(stock) {
    setData(null)
    setChartError('')
    setPage(0)
    setSelected(stock)
  }

  function selectOverlay(value) {
    if (DAILY_OVERLAYS.has(value) && isIntraday(range)) {
      setData(null)
      setPage(0)
      setRange('1y')
    }
    setOverlay(value)
  }

  async function toggleWatch(stock) {
    if (watchBusy) return
    setWatchBusy(true)
    setWatchError('')
    try {
      const exists = watchlist.some(item => item.symbol === stock.symbol)
      await request(`/watchlist/${encodeURIComponent(stock.symbol)}`, exists
        ? { method: 'DELETE' }
        : { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: stock.name }) })
      setWatchlist(await request('/watchlist'))
    } catch (error) {
      setWatchError(error.message)
    } finally {
      setWatchBusy(false)
    }
  }

  const isIndex = selected?.symbol.startsWith('^')
  const saved = selected && !isIndex && watchlist.some(item => item.symbol === selected.symbol)
  const rows = data ? [...data.candles].reverse() : []
  const pages = Math.ceil(rows.length / 25)
  const intraday = isIntraday(range)
  const rawPriceOverlay = overlayData && overlayData.type !== 'compare' ? overlayData : null
  const priceOverlay = useMemo(() => (
    rawPriceOverlay?.type === 'candles'
      ? { ...rawPriceOverlay, patterns: filterCandlePatterns(rawPriceOverlay.patterns, candlePattern) }
      : rawPriceOverlay
  ), [rawPriceOverlay, candlePattern])
  const compareData = overlayData?.type === 'compare' ? overlayData : null
  const caption = concept ? conceptById(concept) : null

  return (
    <dialog ref={dialog} className="market-dialog" aria-labelledby="market-title" onCancel={event => { event.preventDefault(); onClose() }}>
      <div className="market-header">
        <div><p className="market-eyebrow">MARKET EXPLORER</p><h2 id="market-title">Stock prices</h2></div>
        <button className="market-button" type="button" onClick={onClose}>Close</button>
      </div>
      <p className="market-disclaimer">Yahoo Finance data may be delayed or unavailable. Not for trading decisions. Times shown in IST.</p>
      <div className="market-layout">
        <aside className="market-sidebar" aria-label="Find and save stocks">
          <form onSubmit={search}>
            <label htmlFor="market-search">Find a stock</label>
            <div className="market-search-row">
              <input id="market-search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Company or symbol" maxLength={80} disabled={searching} />
              <select aria-label="Exchange" value={exchange} onChange={event => { setExchange(event.target.value); setResults(null) }} disabled={searching}>
                <option value="NS">NSE</option><option value="BO">BSE</option>
              </select>
            </div>
            <button type="submit" className="market-button market-search-button" disabled={searching || !query.trim()}>
              {searching ? 'Searching...' : 'Search'}
            </button>
          </form>
          {searchError && <p className="market-error" role="alert">{searchError}</p>}
          {results && (
            <div className="market-list"><h3>Search results</h3>
              {results.length === 0 && <p className="market-muted">No stocks found on this exchange.</p>}
              {results.map(stock => <button key={stock.symbol} type="button" className="market-stock" onClick={() => selectStock(stock)}>
                <strong>{stock.symbol}</strong><span>{stock.name}</span>
              </button>)}
            </div>
          )}
          <div className="market-list"><h3>Indices</h3>
            {INDICES.map(index => <button key={index.symbol} type="button" className="market-stock" onClick={() => selectStock(index)}>
              <strong>{index.symbol}</strong><span>{index.name}</span>
            </button>)}
          </div>
          <div className="market-list"><h3>Watchlist</h3>
            {watchError && <p className="market-error" role="alert">{watchError}</p>}
            {!watchlist.length && !watchError && <p className="market-muted">Your watchlist is empty. Search for a stock to add it.</p>}
            {watchlist.map(stock => <button key={stock.symbol} type="button" className="market-stock" onClick={() => selectStock(stock)}>
              <strong>{stock.symbol}</strong><span>{stock.name}</span>
            </button>)}
          </div>
        </aside>
        <section className="market-main" aria-label="Stock price details" aria-busy={loading}>
          {!selected ? <div className="market-empty"><h3>Explore a stock</h3><p>Search NSE or BSE to see prices and historical charts.</p></div> : (
            <>
              {caption && <p className="market-concept"><strong>{caption.label}.</strong> {caption.caption}</p>}
              <div className="market-quote">
                <div><p className="market-eyebrow">{exchangeLabel(selected.symbol)} · {selected.symbol}</p>
                  <h3>{data?.name || selected.name}</h3>
                  {data && <p className="market-price">{data.currency} {money.format(data.price)}</p>}
                  {data?.market_time && <p className="market-muted">Last market update: {dateTime.format(new Date(data.market_time * 1000))} IST</p>}
                </div>
                <div className="market-quote-actions">
                  {!isIndex && <button type="button" className="market-button" onClick={() => toggleWatch(selected)} disabled={watchBusy}>{saved ? 'Remove from watchlist' : 'Add to watchlist'}</button>}
                  <button type="button" className="market-button" onClick={() => setRefresh(value => value + 1)} disabled={loading}>{loading ? 'Refreshing...' : 'Refresh price'}</button>
                </div>
              </div>
              <p className="market-muted">Refreshes every 5 minutes while open.</p>
              <div className="market-controls">
                <div className="market-toggle" role="group" aria-label="Chart time range">
                  {RANGES.map(([value, label]) => <button key={value} type="button" aria-pressed={range === value} onClick={() => { if (value !== range) { setData(null); setPage(0); setRange(value) } }}>{label}</button>)}
                </div>
                <div className="market-toggle" role="group" aria-label="Chart type">
                  <button type="button" aria-pressed={type === 'candlestick'} onClick={() => setType('candlestick')}>Candles</button>
                  <button type="button" aria-pressed={type === 'line'} onClick={() => setType('line')}>Line</button>
                </div>
              </div>
              <div className="market-controls">
                <label className="market-benchmark">Overlay
                  <select value={overlay} onChange={event => selectOverlay(event.target.value)}>
                    <option value="none">Plain</option>
                    {OVERLAY_GROUPS.map(group => (
                      <optgroup key={group.label} label={group.label}>
                        {group.options.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                      </optgroup>
                    ))}
                  </select>
                </label>
                {overlay === 'compare' && (
                  <label className="market-benchmark">Compare against
                    <select value={benchmark} onChange={event => setBenchmark(event.target.value)}>
                      {INDICES.map(index => <option key={index.symbol} value={index.symbol}>{index.name}</option>)}
                    </select>
                  </label>
                )}
                {overlay === 'candles' && (
                  <label className="market-benchmark">Candlestick pattern
                    <select value={candlePattern} onChange={event => setCandlePattern(event.target.value)}>
                      <option value="all">All patterns</option>
                      {CANDLE_PATTERNS.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
                    </select>
                  </label>
                )}
              </div>
              {DAILY_OVERLAYS.has(overlay) && intraday && <p className="market-muted" role="status">Indicators and comparisons use daily data. Choose 1M or longer.</p>}
              {chartError && <p className="market-error" role="alert">{chartError}</p>}
              {overlayError && <p className="market-error" role="alert">{overlayError}</p>}
              {loading && !data && <p className="market-muted" role="status">Loading price history...</p>}
              {data && <>
                <p className="market-muted">Interval: {data.interval} · Hover or use the controls to explore</p>
                {overlay === 'correlation' ? (
                  <CorrelationPanel key={selected.symbol} defaultA={selected.symbol} defaultB={benchmark} />
                ) : overlay === 'compare' ? (
                  overlayLoading && !compareData ? <p className="market-muted" role="status">Loading comparison...</p> : compareData && (
                    <>
                      <CompareChart data={compareData} />
                      <p className="market-stat">
                        {compareData.beta == null ? 'Beta: not enough data (needs at least 30 shared sessions).' : <>Beta: <strong>{compareData.beta.toFixed(2)}</strong></>}
                        {' · '}{compareData.n} shared sessions
                        {compareData.relative_strength.length > 0 && <> · Relative strength: <strong>{compareData.relative_strength.at(-1).toFixed(1)}</strong> (above 100 means it has outperformed)</>}
                      </p>
                    </>
                  )
                ) : (
                  <>
                    {overlayLoading && DAILY_OVERLAYS.has(overlay) && !priceOverlay && !intraday && <p className="market-muted" role="status">Loading overlay...</p>}
                    <PriceChart key={selected.symbol} candles={data.candles} type={type} range={range} overlay={priceOverlay} />
                  </>
                )}
                <details className="market-data"><summary>View price data as a table</summary>
                  <div className="market-table-wrap"><table><thead><tr><th>Time (IST)</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th></tr></thead>
                    <tbody>{rows.slice(page * 25, (page + 1) * 25).map(row => <tr key={row.time}><td>{dateTime.format(new Date(row.time * 1000))}</td><td>{money.format(row.open)}</td><td>{money.format(row.high)}</td><td>{money.format(row.low)}</td><td>{money.format(row.close)}</td><td>{row.volume == null ? '—' : row.volume.toLocaleString('en-IN')}</td></tr>)}</tbody>
                  </table></div>
                  <div className="market-table-pages"><button type="button" onClick={() => setPage(page - 1)} disabled={page === 0}>Previous</button><span>Page {page + 1} of {pages}</span><button type="button" onClick={() => setPage(page + 1)} disabled={page + 1 >= pages}>Next</button></div>
                </details>
                <p className="market-attribution">Charts by <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView</a></p>
              </>}
            </>
          )}
        </section>
      </div>
    </dialog>
  )
}
