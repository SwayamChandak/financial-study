import { useEffect, useRef, useState } from 'react'
import { CandlestickSeries, ColorType, createChart, LineSeries } from 'lightweight-charts'

const RANGES = [
  ['1d', '1D'], ['5d', '5D'], ['1mo', '1M'], ['6mo', '6M'], ['1y', '1Y'],
]
const dateTime = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short',
})
const money = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })

async function request(path, options = {}) {
  const response = await fetch(`/api/market${path}`, options)
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.detail || `Request failed (${response.status})`)
  }
  return response.status === 204 ? null : response.json()
}

function PriceChart({ candles, type, range }) {
  const container = useRef(null)
  const chartRef = useRef(null)
  const seriesRef = useRef(null)
  const lastView = useRef('')

  useEffect(() => {
    const chart = createChart(container.current, {
      autoSize: true,
      layout: { background: { type: ColorType.Solid, color: '#10151c' }, textColor: '#c4cfdb', attributionLogo: true },
      grid: { vertLines: { color: '#1e2935' }, horzLines: { color: '#1e2935' } },
      rightPriceScale: { borderColor: '#344150' },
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
      <div className="market-chart-actions" aria-label="Chart zoom controls">
        <button type="button" onClick={() => zoom(0.7)} aria-label="Zoom in on chart">+</button>
        <button type="button" onClick={() => zoom(1.4)} aria-label="Zoom out on chart">−</button>
        <button type="button" onClick={() => chartRef.current?.timeScale().fitContent()}>Reset zoom</button>
      </div>
    </>
  )
}

export default function MarketPanel({ onClose }) {
  const dialog = useRef(null)
  const [query, setQuery] = useState('')
  const [exchange, setExchange] = useState('NS')
  const [results, setResults] = useState(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState('')
  const [watchlist, setWatchlist] = useState([])
  const [watchError, setWatchError] = useState('')
  const [watchBusy, setWatchBusy] = useState(false)
  const [selected, setSelected] = useState(null)
  const [range, setRange] = useState('1d')
  const [type, setType] = useState('candlestick')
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

  const saved = selected && watchlist.some(item => item.symbol === selected.symbol)
  const rows = data ? [...data.candles].reverse() : []
  const pages = Math.ceil(rows.length / 25)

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
              <div className="market-quote">
                <div><p className="market-eyebrow">{selected.symbol.endsWith('.NS') ? 'NSE' : 'BSE'} · {selected.symbol}</p>
                  <h3>{selected.name}</h3>
                  {data && <p className="market-price">{data.currency} {money.format(data.price)}</p>}
                  {data?.market_time && <p className="market-muted">Last market update: {dateTime.format(new Date(data.market_time * 1000))} IST</p>}
                </div>
                <div className="market-quote-actions">
                  <button type="button" className="market-button" onClick={() => toggleWatch(selected)} disabled={watchBusy}>{saved ? 'Remove from watchlist' : 'Add to watchlist'}</button>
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
              {chartError && <p className="market-error" role="alert">{chartError}</p>}
              {loading && !data && <p className="market-muted" role="status">Loading price history...</p>}
              {data && <>
                <p className="market-muted">Interval: {data.interval} · Hover or use the controls to explore</p>
                <PriceChart key={selected.symbol} candles={data.candles} type={type} range={range} />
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
