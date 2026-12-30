import { useCallback, useEffect, useRef, useState } from 'react'
import { Skeleton } from './controls'
import { inr, istDateTime, signedInr, pnlClass } from './format'
import { trade } from './tradeApi'
import { featureMap, orderTypeLabel, parseNumber, shortSymbol, sortOrders, wholeQuantity } from './tradeMath'
import { Badge, LockedPanel, Table, productBadge, statusBadge } from './tradeUi'

function priceText(order) {
  const parts = []
  if (order.trigger_price != null) parts.push(`Trigger ${inr(order.trigger_price)}`)
  if (order.limit_price != null) parts.push(`Limit ${inr(order.limit_price)}`)
  if (order.stop_loss_price != null) parts.push(`Stop ${inr(order.stop_loss_price)}`)
  if (order.target_price != null) parts.push(`Target ${inr(order.target_price)}`)
  return parts.length ? parts.map(part => <div key={part}>{part}</div>) : <span className="trade-muted">Market</span>
}

function EditRow({ order, onSaved, onDiscard }) {
  const [quantity, setQuantity] = useState(String(order.quantity))
  const [limit, setLimit] = useState(order.limit_price == null ? '' : String(order.limit_price))
  const [trigger, setTrigger] = useState(order.trigger_price == null ? '' : String(order.trigger_price))
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const hasLimit = order.order_type === 'LIMIT' || order.order_type === 'SL'
  const hasTrigger = order.order_type === 'SL' || order.order_type === 'SL_M'

  async function save(event) {
    event.preventDefault()
    if (busy) return
    const body = {}
    if (wholeQuantity(quantity) !== order.quantity) body.quantity = wholeQuantity(quantity)
    if (hasLimit && parseNumber(limit) !== order.limit_price) body.limit_price = parseNumber(limit)
    if (hasTrigger && parseNumber(trigger) !== order.trigger_price) body.trigger_price = parseNumber(trigger)
    if (!Object.keys(body).length) { onDiscard(); return }
    if ((body.quantity === null) || (body.limit_price === null) || (body.trigger_price === null)) {
      setError('Enter a valid whole quantity and positive prices.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await trade(`/orders/${order.id}`, { method: 'PATCH', body })
      await onSaved()
    } catch (err) {
      setError(err.message)
      setBusy(false)
    }
  }

  const id = `trade-edit-${order.id}`
  return (
    <tr className="trade-edit-row">
      <td colSpan={9}>
        <form className="trade-edit" onSubmit={save} noValidate>
          <div className="trade-field"><label htmlFor={`${id}-qty`}>Quantity</label>
            <input id={`${id}-qty`} type="number" inputMode="numeric" min="1" step="1" value={quantity} onChange={event => setQuantity(event.target.value)} /></div>
          {hasTrigger && <div className="trade-field"><label htmlFor={`${id}-trigger`}>Trigger price</label>
            <input id={`${id}-trigger`} type="number" inputMode="decimal" min="0" step="0.05" value={trigger} onChange={event => setTrigger(event.target.value)} /></div>}
          {hasLimit && <div className="trade-field"><label htmlFor={`${id}-limit`}>Limit price</label>
            <input id={`${id}-limit`} type="number" inputMode="decimal" min="0" step="0.05" value={limit} onChange={event => setLimit(event.target.value)} /></div>}
          <div className="trade-edit-actions">
            <button type="submit" className="btn btn-primary" disabled={busy}>{busy ? 'Saving...' : 'Save changes'}</button>
            <button type="button" className="btn" onClick={onDiscard} disabled={busy}>Discard</button>
          </div>
          {error && <p className="trade-error trade-edit-error" role="alert">{error}</p>}
        </form>
      </td>
    </tr>
  )
}

function OrderBook({ orders, fresh, onChanged }) {
  const [editing, setEditing] = useState(null)
  const [cancelling, setCancelling] = useState(null)
  const [error, setError] = useState('')

  async function cancel(order) {
    if (cancelling) return
    setCancelling(order.id)
    setError('')
    try {
      await trade(`/orders/${order.id}`, { method: 'DELETE' })
      await onChanged()
    } catch (err) {
      setError(`${shortSymbol(order.symbol)}: ${err.message}`)
    } finally {
      setCancelling(null)
    }
  }

  return (
    <section className="trade-section" aria-labelledby="trade-orders-title">
      <h3 id="trade-orders-title">Order book</h3>
      {error && <p className="trade-error" role="alert">{error}</p>}
      {orders.length === 0 ? <p className="trade-muted">No orders yet.</p> : (
        <Table label="Order book">
          <thead><tr>
            <th>Placed (IST)</th><th className="trade-symbol">Symbol</th><th>Side</th><th>Type</th><th>Qty</th><th className="trade-plan">Prices</th><th>Status</th><th>Filled at</th><th><span className="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>{orders.flatMap(order => {
            const pending = order.status === 'PENDING'
            const rows = [(
              <tr key={order.id} className={fresh.has(order.id) ? 'is-new' : undefined}>
                <td>{istDateTime(order.placed_at)}</td>
                <td className="trade-symbol"><strong>{shortSymbol(order.symbol)}</strong></td>
                <td><Badge kind={order.side === 'BUY' ? 'buy' : 'sell'}>{order.side}</Badge></td>
                <td><span className="trade-badges">{orderTypeLabel(order.order_type)}{productBadge(order.product)}</span></td>
                <td>{order.quantity}</td>
                <td className="trade-plan">{priceText(order)}</td>
                <td>{statusBadge(order.status)}{order.after_hours && <small>After hours</small>}</td>
                <td>{order.filled_price == null ? '—' : inr(order.filled_price)}</td>
                <td className="trade-actions">
                  {pending && order.order_type !== 'MARKET' && (
                    <>
                      <button type="button" className="btn" onClick={() => setEditing(editing === order.id ? null : order.id)}
                        aria-expanded={editing === order.id} aria-label={`Modify ${shortSymbol(order.symbol)} order`}>Modify</button>
                      <button type="button" className="btn btn-danger" onClick={() => cancel(order)} disabled={cancelling !== null}
                        aria-label={`Cancel ${shortSymbol(order.symbol)} order`}>{cancelling === order.id ? 'Cancelling...' : 'Cancel'}</button>
                    </>
                  )}
                </td>
              </tr>
            )]
            if (pending && editing === order.id) {
              rows.push(<EditRow key={`${order.id}-edit`} order={order}
                onDiscard={() => setEditing(null)}
                onSaved={async () => { setEditing(null); await onChanged() }} />)
            }
            return rows
          })}</tbody>
        </Table>
      )}
    </section>
  )
}

function TradeBook({ fills }) {
  return (
    <section className="trade-section" aria-labelledby="trade-fills-title">
      <h3 id="trade-fills-title">Trade book</h3>
      {fills.length === 0 ? <p className="trade-muted">Executed trades appear here.</p> : (
        <Table label="Trade book">
          <thead><tr>
            <th>Time (IST)</th><th className="trade-symbol">Symbol</th><th>Side</th><th>Product</th><th>Qty</th><th>Price</th><th>Realised P&L</th>
          </tr></thead>
          <tbody>{fills.map(fill => (
            <tr key={fill.id}>
              <td>{istDateTime(fill.filled_at)}{fill.after_hours && <small>After hours</small>}</td>
              <td className="trade-symbol"><strong>{shortSymbol(fill.symbol)}</strong></td>
              <td><Badge kind={fill.side === 'BUY' ? 'buy' : 'sell'}>{fill.side}</Badge></td>
              <td>{productBadge(fill.product)}</td>
              <td>{fill.quantity}</td>
              <td>{inr(fill.price)}</td>
              <td className={fill.realized_pnl == null ? '' : pnlClass(fill.realized_pnl)}>{fill.realized_pnl == null ? '—' : signedInr(fill.realized_pnl)}</td>
            </tr>
          ))}</tbody>
        </Table>
      )}
    </section>
  )
}

export default function OrdersTab({ capabilities, version, onChanged }) {
  const feature = featureMap(capabilities).advanced_orders
  const unlocked = Boolean(feature?.unlocked)
  const [data, setData] = useState(null)
  const known = useRef(null)
  const [error, setError] = useState('')

  const load = useCallback(async signal => {
    try {
      const [orders, fills] = await Promise.all([trade('/orders', { signal }), trade('/fills', { signal })])
      // Mark orders that were not here last time, so a new one stands out when this tab opens.
      const fresh = new Set(known.current ? orders.map(order => order.id).filter(id => !known.current.has(id)) : [])
      known.current = new Set(orders.map(order => order.id))
      setData({ orders: sortOrders(orders), fills, fresh })
      setError('')
    } catch (err) {
      if (err.name !== 'AbortError') setError(err.message)
    }
  }, [])

  useEffect(() => {
    if (!unlocked) return undefined
    const controller = new AbortController()
    load(controller.signal)
    return () => controller.abort()
  }, [unlocked, version, load])

  if (!unlocked) {
    return (
      <LockedPanel title="Order book and trade book are locked" feature={feature}>
        This is where you will track limit and stop orders, modify or cancel the ones that are still waiting, and see every trade that was executed.
      </LockedPanel>
    )
  }

  async function changed() {
    await onChanged()
  }

  return (
    <>
      {error && <p className="trade-error" role="alert">{error}</p>}
      {!data && !error && <Skeleton className="skeleton-rows" count={5} label="Loading orders..." />}
      {data && (
        <>
          <OrderBook orders={data.orders} fresh={data.fresh} onChanged={changed} />
          <TradeBook fills={data.fills} />
        </>
      )}
    </>
  )
}
