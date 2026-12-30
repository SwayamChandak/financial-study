import { useCallback, useEffect, useRef, useState } from 'react'
import { Skeleton, Tabs } from './controls'
import Dialog from './Dialog'
import { LockIcon } from './icons'
import OrdersTab from './OrdersTab'
import PortfolioTab from './PortfolioTab'
import ReviewView from './ReviewView'
import TicketTab from './TicketTab'
import { panelLanded } from './motion'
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
  const alive = useRef(true)
  const [tab, setTab] = useState('portfolio')
  const [visited, setVisited] = useState({ portfolio: true })
  const [direction, setDirection] = useState(0)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [version, setVersion] = useState(0)
  const [review, setReview] = useState(null)

  const load = useCallback(async (silent = false) => {
    const landed = silent ? null : panelLanded()
    if (!silent) setLoading(true)
    setError('')
    try {
      const [capabilities, account, openPositions] = await Promise.all([
        trade('/capabilities'), trade('/account'), trade('/positions?status=open'),
      ])
      await landed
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
    load()
    return () => { alive.current = false }
  }, [load])

  const refresh = useCallback(() => load(true), [load])

  function selectTab(id) {
    const place = key => TABS.findIndex(item => item.id === key)
    setDirection(Math.sign(place(id) - place(tab)))
    setTab(id)
    setVisited(prev => ({ ...prev, [id]: true }))
  }

  function closeReview() {
    setReview(null)
    setTimeout(() => document.getElementById(`trade-tab-${tab}`)?.focus(), 0)
  }

  return (
    <Dialog
      className="trade-dialog"
      titleId="trade-title"
      title="Paper trading"
      subtitle="Prices are delayed. Virtual money, not for real trading decisions."
      onClose={onClose}
      header={data && !review && <Tabs tabs={TABS} value={tab} onChange={selectTab} idPrefix="trade" label="Paper trading sections" />}
    >
      {loading && !data && <Skeleton className="skeleton-cards" count={6} label="Loading your paper trading account..." />}
      {error && (
        <div className="trade-error-box" role="alert">
          <p className="trade-error">{error}</p>
          <button type="button" className="btn" onClick={() => load()} disabled={loading}>{loading ? 'Retrying...' : 'Try again'}</button>
        </div>
      )}

      {data && (
        <>
          {review && <ReviewView key={review.id} position={review} onBack={closeReview} />}
          <div hidden={Boolean(review)}>
            {TABS.map(item => visited[item.id] && (
              <div key={item.id} id={`trade-panel-${item.id}`} role="tabpanel" aria-labelledby={`trade-tab-${item.id}`} hidden={tab !== item.id} className="slide-in" style={{ '--dir': direction }}>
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
    </Dialog>
  )
}
