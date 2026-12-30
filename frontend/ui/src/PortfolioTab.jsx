import { useEffect, useRef, useState } from 'react'
import { inr, istDateTime, duration, percent, pnlClass, signedInr, signedPercent } from './format'
import { Percent, Rupees } from './Rolling'
import { placeOrder, trade } from './tradeApi'
import { closeOrderFor, featureMap, lockHint, shortSymbol } from './tradeMath'
import { Table, directionBadge, productBadge } from './tradeUi'

function Card({ label, value, valueClass = '', main = false, children }) {
  return (
    <div className={`trade-card${main ? ' trade-card-main' : ''}`}>
      <dt>{label}</dt>
      <dd className={valueClass}>{value}</dd>
      {children && <p className="trade-card-sub">{children}</p>}
    </div>
  )
}

function Summary({ account, returnsHint }) {
  const { returns } = account
  return (
    <dl className="trade-cards">
      <Card main label="Equity" value={<Rupees value={account.equity} />}>Started with {inr(account.starting_capital)}</Card>
      <Card label="Available cash" value={<Rupees value={account.available_cash} />}>
        Cash {inr(account.cash)}{account.reserved > 0 && <> · {inr(account.reserved)} reserved for pending orders</>}
      </Card>
      <Card main label="Total P&L" value={<Rupees value={account.total_pnl} signed />} valueClass={pnlClass(account.total_pnl)}>
        Unrealised {signedInr(account.unrealized_pnl)} · Realised {signedInr(account.realized_pnl)}
      </Card>
      <Card label="Open positions" value={String(account.open_positions)}>
        Market value {inr(account.market_value)} · Invested {inr(account.invested)}
      </Card>
      <Card label="Return" value={<Percent value={returns?.absolute_pct} signed />} valueClass={returns ? pnlClass(returns.absolute_pct) : ''}>
        {returns ? `Over ${returns.days} day${returns.days === 1 ? '' : 's'}` : returnsHint}
      </Card>
      <Card label="CAGR" value={<Percent value={returns?.cagr_pct} signed />} valueClass={returns?.cagr_pct == null ? '' : pnlClass(returns.cagr_pct)}>
        {returns ? (returns.cagr_pct == null ? 'CAGR shows after 30 days' : 'Annualised growth rate') : returnsHint}
      </Card>
    </dl>
  )
}

function Benchmark({ account, hint }) {
  const { returns, benchmark } = account
  if (!benchmark || !returns) {
    return (
      <section className="trade-section" aria-labelledby="trade-bench-title">
        <h3 id="trade-bench-title">Nifty 50 comparison</h3>
        <p className="trade-muted">{hint}</p>
      </section>
    )
  }
  const mine = returns.absolute_pct
  const index = benchmark.return_pct
  const scale = Math.max(Math.abs(mine), Math.abs(index), 0.01)
  const gap = mine - index
  const rows = [['You', mine], [benchmark.name || 'Nifty 50', index]]
  return (
    <section className="trade-section" aria-labelledby="trade-bench-title">
      <h3 id="trade-bench-title">Nifty 50 comparison</h3>
      <ul className="trade-bars">
        {rows.map(([name, value]) => (
          <li key={name}>
            <span className="trade-bar-name">{name}</span>
            <span className="trade-bar-track" aria-hidden="true">
              <span className={`trade-bar ${value < 0 ? 'trade-bar-neg' : ''}`} style={{ '--p': Math.max(0.02, Math.abs(value) / scale) }} />
            </span>
            <span className={`trade-bar-value ${pnlClass(value)}`}>{signedPercent(value)}</span>
          </li>
        ))}
      </ul>
      <p className="trade-muted">
        {Math.abs(gap) < 0.005 ? 'In line with the index' : `${percent(Math.abs(gap))} ${gap > 0 ? 'ahead of' : 'behind'} the index`} since you started.
      </p>
    </section>
  )
}

function Plan({ position }) {
  const parts = []
  if (position.stop_loss_price != null) parts.push(`Stop ${inr(position.stop_loss_price)}`)
  if (position.target_price != null) parts.push(`Target ${inr(position.target_price)}`)
  if (position.reward_to_risk != null) parts.push(`RRR ${position.reward_to_risk.toFixed(2)}`)
  return parts.length ? parts.map(part => <div key={part}>{part}</div>) : <span className="trade-muted">—</span>
}

function OpenPositions({ positions, onClosed }) {
  const [confirming, setConfirming] = useState(null)
  const [busy, setBusy] = useState(null)
  const [message, setMessage] = useState(null)
  const ids = useRef({})

  async function close(position) {
    if (busy) return
    setBusy(position.id)
    setMessage(null)
    ids.current[position.id] ??= { current: null }
    try {
      const order = await placeOrder(closeOrderFor(position), ids.current[position.id])
      delete ids.current[position.id]
      setConfirming(null)
      setMessage({ kind: 'ok', text: order.status === 'FILLED'
        ? `${shortSymbol(position.symbol)} closed at ${inr(order.filled_price)}.`
        : `Close order for ${shortSymbol(position.symbol)} placed (${order.status.toLowerCase()}).` })
      onClosed()
    } catch (error) {
      setMessage({ kind: 'error', text: `${shortSymbol(position.symbol)}: ${error.message}` })
    } finally {
      setBusy(null)
    }
  }

  return (
    <section className="trade-section" aria-labelledby="trade-open-title">
      <h3 id="trade-open-title">Open positions</h3>
      {message && <p className={message.kind === 'ok' ? 'trade-success' : 'trade-error'} role={message.kind === 'ok' ? 'status' : 'alert'}>{message.text}</p>}
      {positions.length === 0 ? <p className="trade-muted">No open positions. Place an order on the Trade tab.</p> : (
        <Table label="Open positions">
          <thead><tr>
            <th>Symbol</th><th>Type</th><th>Qty</th><th>Avg price</th><th>LTP</th><th>Unrealised P&L</th><th className="trade-plan">Stop / target</th><th><span className="sr-only">Actions</span></th>
          </tr></thead>
          <tbody>{positions.map(position => (
            <tr key={position.id}>
              <td className="trade-symbol"><strong>{shortSymbol(position.symbol)}</strong><span>{position.name}</span></td>
              <td><span className="trade-badges">{productBadge(position.product)}{directionBadge(position.direction)}</span></td>
              <td>{position.quantity}</td>
              <td>{inr(position.avg_entry)}</td>
              <td>{inr(position.ltp)}</td>
              <td className={pnlClass(position.unrealized_pnl)}>{signedInr(position.unrealized_pnl)}<small>{signedPercent(position.unrealized_pct)}</small></td>
              <td className="trade-plan"><Plan position={position} /></td>
              <td className="trade-actions">
                {confirming === position.id ? (
                  <>
                    <button type="button" className="btn btn-danger" onClick={() => close(position)} disabled={busy !== null}>
                      {busy === position.id ? 'Closing...' : `Confirm: ${position.direction === 'SHORT' ? 'buy' : 'sell'} ${position.quantity}`}
                    </button>
                    <button type="button" className="btn" onClick={() => setConfirming(null)} disabled={busy !== null}>Keep</button>
                  </>
                ) : (
                  <button type="button" className="btn" onClick={() => { setMessage(null); setConfirming(position.id) }} disabled={busy !== null}
                    aria-label={`Close ${shortSymbol(position.symbol)} position`}>Close position</button>
                )}
              </td>
            </tr>
          ))}</tbody>
        </Table>
      )}
    </section>
  )
}

function History({ version, onReview }) {
  const [rows, setRows] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    trade('/positions?status=closed', { signal: controller.signal })
      .then(list => { setRows(list); setError('') })
      .catch(err => { if (err.name !== 'AbortError') setError(err.message) })
    return () => controller.abort()
  }, [version])

  return (
    <section className="trade-section" aria-labelledby="trade-history-title">
      <h3 id="trade-history-title">Trade history</h3>
      {error && <p className="trade-error" role="alert">{error}</p>}
      {!rows && !error && <p className="trade-muted" role="status">Loading trade history...</p>}
      {rows?.length === 0 && <p className="trade-muted">Closed trades appear here, and you can ask for an AI review of each one.</p>}
      {rows?.length > 0 && (
        <Table label="Closed positions">
          <thead><tr>
            <th>Symbol</th><th>Type</th><th>Qty</th><th>Entry</th><th>Exit</th><th>Realised P&L</th><th>Held</th><th>Closed (IST)</th><th><span className="sr-only">Review</span></th>
          </tr></thead>
          <tbody>{rows.map(position => (
            <tr key={position.id}>
              <td className="trade-symbol"><strong>{shortSymbol(position.symbol)}</strong><span>{position.name}</span></td>
              <td><span className="trade-badges">{productBadge(position.product)}{directionBadge(position.direction)}</span></td>
              <td>{position.quantity}</td>
              <td>{inr(position.avg_entry)}</td>
              <td>{inr(position.avg_exit)}</td>
              <td className={pnlClass(position.realized_pnl)}>{signedInr(position.realized_pnl)}</td>
              <td>{duration(position.held_seconds)}</td>
              <td>{istDateTime(position.closed_at)}</td>
              <td className="trade-actions">
                <button type="button" className="btn" onClick={() => onReview(position)} aria-label={`Review ${shortSymbol(position.symbol)} trade`}>Review</button>
              </td>
            </tr>
          ))}</tbody>
        </Table>
      )}
    </section>
  )
}

export default function PortfolioTab({ capabilities, account, openPositions, version, onChanged, onReview }) {
  const features = featureMap(capabilities)
  return (
    <>
      {account.stale_symbols?.length > 0 && (
        <p className="trade-warning" role="status">
          Latest prices for {account.stale_symbols.map(shortSymbol).join(', ')} could not be fetched, so some values may be out of date.
        </p>
      )}
      <Summary account={account} returnsHint={lockHint(features.delivery_orders)} />
      <Benchmark
        account={account}
        hint={features.benchmark?.unlocked
          ? 'Benchmark data is not available yet. It appears once you have a return to compare.'
          : `Compare your return with the Nifty 50. ${lockHint(features.benchmark)}.`}
      />
      <OpenPositions positions={openPositions} onClosed={onChanged} />
      <History version={version} onReview={onReview} />
    </>
  )
}
