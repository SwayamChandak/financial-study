import { useCallback, useEffect, useRef, useState } from 'react'
import { LockIcon } from './icons'
import OrdersTab from './OrdersTab'
import PortfolioTab from './PortfolioTab'
import ReviewView from './ReviewView'
import TicketTab from './TicketTab'
import { trade } from './tradeApi'

const TABS = [
  { id: 'portfolio', label: 'Portfolio' },
  { id: 'ticket', label: 'Trade' },
  { id: 'orders', label: 'Orders & trades' },
]

function LaterStrip({ items }) {
  if (!items?.length) return null
  return (
    <ul className="trade-later" aria-label="Coming in later modules">
      {items.map(item => (
        <li key={item.key} title={item.message}>
          <LockIcon size={13} />
          <strong>{item.label}</strong>
          <span>{item.message || 'Unlocks in a later module.'}</span>
        </li>
      ))}
    </ul>
  )
}

export default function TradePanel({ onClose }) {
  const dialog = useRef(null)
  const alive = useRef(true)
  const [tab, setTab] = useState('portfolio')
  const [visited, setVisited] = useState({ portfolio: true })
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  const [review, setReview] = useState(null)

  const load = useCallback(async (silent = false) => {
    if (!silent) setLoading(true)
    setError('')
    try {
      const [capabilities, account, openPositions] = await Promise.all([
        trade('/capabilities'), trade('/account'), trade('/positions?status=open'),
      ])
      if (!alive.current) return
      setData({ capabilities, account, openPositions })
      setVersion(value => value + 1)
    } catch (err) {
      if (alive.current) setError(err.message)
    } finally {
      if (alive.current) setLoading(false)
    }
  }, [])

  useEffect(() => {
    alive.current = true
    dialog.current.showModal()
    load()
    return () => { alive.current = false }
  }, [load])

  const refresh = useCallback(() => load(true), [load])

  function selectTab(id, focus = false) {
    setTab(id)
    setVisited(prev => ({ ...prev, [id]: true }))
    if (focus) document.getElementById(`trade-tab-${id}`)?.focus()
  }

  function onTabKeyDown(event) {
    const index = TABS.findIndex(item => item.id === tab)
    const keys = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: TABS.length - 1 }
    if (!(event.key in keys)) return
    event.preventDefault()
    selectTab(TABS[(keys[event.key] + TABS.length) % TABS.length].id, true)
  }

  function closeReview() {
    setReview(null)
    setTimeout(() => document.getElementById(`trade-tab-${tab}`)?.focus(), 0)
  }

  return (
    <dialog ref={dialog} className="trade-dialog" aria-labelledby="trade-title" onCancel={event => { event.preventDefault(); onClose() }}>
      <div className="trade-header">
        <div>
          <p className="trade-eyebrow">Prices are delayed. Virtual money — not for real trading decisions.</p>
          <h2 id="trade-title">Paper trading</h2>
        </div>
        <button className="trade-btn" type="button" onClick={onClose}>Close</button>
      </div>

      {loading && !data && <p className="trade-muted trade-loading" role="status">Loading your paper trading account...</p>}
      {error && (
        <div className="trade-error-box" role="alert">
          <p className="trade-error">{error}</p>
          <button type="button" className="trade-btn" onClick={() => load()} disabled={loading}>{loading ? 'Retrying...' : 'Try again'}</button>
        </div>
      )}

      {data && (
        <>
          {review && <ReviewView key={review.id} position={review} onBack={closeReview} />}
          <div hidden={Boolean(review)}>
            <div className="trade-tabs" role="tablist" aria-label="Paper trading sections" onKeyDown={onTabKeyDown}>
              {TABS.map(item => (
                <button
                  key={item.id}
                  id={`trade-tab-${item.id}`}
                  type="button"
                  role="tab"
                  aria-selected={tab === item.id}
                  aria-controls={`trade-panel-${item.id}`}
                  tabIndex={tab === item.id ? 0 : -1}
                  onClick={() => selectTab(item.id)}
                >{item.label}</button>
              ))}
            </div>
            {TABS.map(item => visited[item.id] && (
              <div key={item.id} id={`trade-panel-${item.id}`} role="tabpanel" aria-labelledby={`trade-tab-${item.id}`} hidden={tab !== item.id} className="trade-tabpanel">
                {item.id === 'portfolio' && (
                  <PortfolioTab capabilities={data.capabilities} account={data.account} openPositions={data.openPositions}
                    version={version} onChanged={refresh} onReview={setReview} />
                )}
                {item.id === 'ticket' && (
                  <TicketTab capabilities={data.capabilities} account={data.account} openPositions={data.openPositions} onPlaced={refresh} />
                )}
                {item.id === 'orders' && <OrdersTab capabilities={data.capabilities} version={version} onChanged={refresh} />}
              </div>
            ))}
            <LaterStrip items={data.capabilities.locked_later} />
          </div>
        </>
      )}
    </dialog>
  )
}
