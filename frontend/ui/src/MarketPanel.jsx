import { useEffect, useMemo, useRef, useState } from 'react'
import { createChart, LineSeries } from 'lightweight-charts'
import { CANDLE_PATTERNS, DEFAULT_BENCHMARK, INDICES, conceptById, filterCandlePatterns } from './chartConcepts'
import { api } from './api'
import PriceChart, { chartColors } from './PriceChart'
import SymbolSearch, { StockRow, exchangeLabel } from './SymbolSearch'
import { Loading, Skeleton, Toggle } from './controls'
import Dialog from './Dialog'
import { dateTime, money, pnlClass, rangeChange } from './format'
import { Percent, RollingNumber } from './Rolling'
import { COLORS } from './theme'

const TYPES = [['candlestick', 'Candles'], ['line', 'Line']]
const RANGES = [
  ['1d', '1D'], ['5d', '5D'], ['1mo', '1M'], ['6mo', '6M'], ['1y', '1Y'], ['2y', '2Y'], ['5y', '5Y'],
]
const OVERLAY_GROUPS = [
  { label: 'Indicators', options: [['sma', 'Moving averages'], ['levels', 'Support & resistance'], ['rsi', 'RSI']] },
  { label: 'Candlestick patterns', options: [['candles', 'Candlestick patterns']] },
  { label: 'Comparison', options: [['compare', 'vs index'], ['correlation', 'Correlation']] },
]
const DAILY_OVERLAYS = new Set(['sma', 'rsi', 'levels', 'candles', 'compare'])

function request(path, options = {}) {
  return api(`/api/market${path}`, options)
}

function isIntraday(range) {
  return range === '1d' || range === '5d'
}

// An index level is a number of points, not an amount of money.
function priceFormat(currency, isIndex) {
  const digits = { minimumFractionDigits: 2, maximumFractionDigits: 2 }
  return currency && !isIndex ? { style: 'currency', currency, ...digits } : digits
}

function CompareChart({ data }) {
  const container = useRef(null)

  useEffect(() => {
    if (!data.time.length) return undefined
    const chart = createChart(container.current, {
      autoSize: true,
      ...chartColors,
      timeScale: { borderColor: COLORS.axis },
      localization: { timeFormatter: time => dateTime.format(new Date(time * 1000)) },
    })
    const stock = chart.addSeries(LineSeries, { color: COLORS.brand, lineWidth: 2, title: 'Stock' })
    const index = chart.addSeries(LineSeries, { color: COLORS.info, lineWidth: 2, title: 'Index' })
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
      <line x1={sx(0)} y1={pad} x2={sx(0)} y2={height - pad} stroke={COLORS.axis} />
      <line x1={pad} y1={sy(0)} x2={width - pad} y2={sy(0)} stroke={COLORS.axis} />
      {Array.from({ length: count }, (_, i) => (
        <circle key={i} cx={sx(x[i])} cy={sy(y[i])} r="2.5" fill={COLORS.info} fillOpacity="0.6" />
      ))}
      <text x={width / 2} y={height - 6} textAnchor="middle" fontSize="11" fill={COLORS.text}>{labelX} daily return</text>
      <text x={8} y={pad - 10} fontSize="11" fill={COLORS.text}>{labelY}</text>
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
        <button type="submit" className="btn" disabled={busy || !a.trim() || !b.trim()}>{busy ? 'Computing...' : 'Compute correlation'}</button>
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

  function selectStock(stock) {
    setData(null)
    setChartError('')
    setPage(0)
    setSelected(stock)
  }

  function selectRange(value) {
    setData(null)
    setPage(0)
    setRange(value)
  }

  function selectOverlay(value) {
    if (DAILY_OVERLAYS.has(value) && isIntraday(range)) selectRange('1y')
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
  const change = data ? rangeChange(data.candles, data.price) : null
  const rangeText = range === '1d' ? 'since the open' : `over ${RANGES.find(([value]) => value === range)[1]}`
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
    <Dialog
      className="market-dialog"
      titleId="market-title"
      title="Stock prices"
      subtitle="Yahoo Finance data may be delayed or unavailable. Not for trading decisions. Times shown in IST."
      onClose={onClose}
    >
      <div className="market-layout">
        <aside className="market-sidebar" aria-label="Find and save stocks">
          <SymbolSearch onSelect={selectStock} selected={selected?.symbol} />
          <div className="market-list"><h3>Indices</h3>
            {INDICES.map(index => <StockRow key={index.symbol} stock={index} selected={selected?.symbol} onSelect={selectStock} />)}
          </div>
          <div className="market-list"><h3>Watchlist</h3>
            {watchError && <p className="market-error" role="alert">{watchError}</p>}
            {!watchlist.length && !watchError && <p className="market-muted">Your watchlist is empty. Search for a stock to add it.</p>}
            {watchlist.map(stock => <StockRow key={stock.symbol} stock={stock} selected={selected?.symbol} onSelect={selectStock} />)}
          </div>
        </aside>
        <section className="market-main" aria-label="Stock price details" aria-busy={loading}>
          {!selected ? <div className="market-empty"><h3>Explore a stock</h3><p>Pick an index or a saved stock, or search NSE and BSE to see prices and historical charts.</p></div> : (
            <>
              {caption && <p className="market-concept"><strong>{caption.label}.</strong> {caption.caption}</p>}
              <div className="market-quote">
                <div>
                  <h3>{data?.name || selected.name}<span className="market-symbol">{exchangeLabel(selected.symbol)} · {selected.symbol}</span></h3>
                  {data ? (
                    <p className="market-price">
                      <RollingNumber value={data.price} format={priceFormat(data.currency, isIndex)} />
                      {change != null && (
                        <span className={`market-change ${pnlClass(change)}`}>
                          <Percent value={change} signed /><small>{rangeText}</small>
                        </span>
                      )}
                    </p>
                  ) : loading && <Skeleton className="skeleton-price" label="Loading price..." />}
                  {data?.market_time && <p className="market-muted">Last market update: {dateTime.format(new Date(data.market_time * 1000))} IST. Refreshes every 5 minutes while open.</p>}
                </div>
                <div className="market-quote-actions">
                  {!isIndex && <button type="button" className="btn" onClick={() => toggleWatch(selected)} disabled={watchBusy}>{saved ? 'Remove from watchlist' : 'Add to watchlist'}</button>}
                  <button type="button" className="btn" onClick={() => setRefresh(value => value + 1)} disabled={loading}>{loading ? 'Refreshing...' : 'Refresh price'}</button>
                </div>
              </div>
              <div className="market-controls">
                <Toggle label="Chart time range" options={RANGES} value={range} onChange={selectRange} />
                <Toggle label="Chart type" options={TYPES} value={type} onChange={setType} />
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
              {loading && !data && <Skeleton className="skeleton-chart" label="Loading price history..." />}
              {data && <>
                <p className="market-muted">Interval: {data.interval} · Hover or use the controls to explore</p>
                {overlay === 'correlation' ? (
                  <CorrelationPanel key={selected.symbol} defaultA={selected.symbol} defaultB={benchmark} />
                ) : overlay === 'compare' ? (
                  overlayLoading && !compareData ? <Loading>Loading comparison...</Loading> : compareData && (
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
                    {overlayLoading && DAILY_OVERLAYS.has(overlay) && !priceOverlay && !intraday && <Loading>Loading overlay...</Loading>}
                    <PriceChart key={selected.symbol} candles={data.candles} type={type} range={range} overlay={priceOverlay} />
                  </>
                )}
                <details className="market-data"><summary>View price data as a table</summary>
                  <div className="market-table-wrap"><table><thead><tr><th>Time (IST)</th><th>Open</th><th>High</th><th>Low</th><th>Close</th><th>Volume</th></tr></thead>
                    <tbody>{rows.slice(page * 25, (page + 1) * 25).map(row => <tr key={row.time}><td>{dateTime.format(new Date(row.time * 1000))}</td><td>{money.format(row.open)}</td><td>{money.format(row.high)}</td><td>{money.format(row.low)}</td><td>{money.format(row.close)}</td><td>{row.volume == null ? '—' : row.volume.toLocaleString('en-IN')}</td></tr>)}</tbody>
                  </table></div>
                  <div className="market-table-pages"><button type="button" className="btn" onClick={() => setPage(page - 1)} disabled={page === 0}>Previous</button><span>Page {page + 1} of {pages}</span><button type="button" className="btn" onClick={() => setPage(page + 1)} disabled={page + 1 >= pages}>Next</button></div>
                </details>
                <p className="market-attribution">Charts by <a href="https://www.tradingview.com/" target="_blank" rel="noreferrer">TradingView</a></p>
              </>}
            </>
          )}
        </section>
      </div>
    </Dialog>
  )
}
