import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from './api'
import { inr, istDateTime, percent } from './format'
import { motion } from 'motion/react'
import { Skeleton, SwapLabel, Toggle } from './controls'
import { CheckIcon } from './icons'
import PriceChart from './PriceChart'
import { RollingNumber, Rupees } from './Rolling'
import SymbolSearch from './SymbolSearch'
import { placeOrder, trade } from './tradeApi'
import {
  ORDER_TYPES, PRODUCTS, blockingProblem, buildOrderPayload, cashNeeded, cashShare, closesOpposite,
  estimateOrderValue, featureMap, findOpenPosition, lockHint, marketBanner, orderHints, referencePrice,
  rewardToRisk, selectable, shortSymbol, submitLabel,
} from './tradeMath'
import { COLORS } from './theme'
import { LockedPanel, Segmented } from './tradeUi'

const RANGES = [['1mo', '1M'], ['6mo', '6M'], ['1y', '1Y']]
const EMPTY_FORM = { side: 'BUY', orderType: 'MARKET', product: 'CNC', quantity: '', limitPrice: '', triggerPrice: '', stopLoss: '', target: '' }
const LINE_COLORS = { limit: COLORS.info, trigger: COLORS.brand, stop: COLORS.loss, target: COLORS.gain }

function priceLinesFor(form) {
  const lines = []
  const add = (value, key, title) => { const price = Number(value); if (value !== '' && price > 0) lines.push({ price, color: LINE_COLORS[key], title }) }
  if (form.orderType === 'LIMIT' || form.orderType === 'SL') add(form.limitPrice, 'limit', 'Limit')
  if (form.orderType === 'SL' || form.orderType === 'SL_M') add(form.triggerPrice, 'trigger', 'Trigger')
  add(form.stopLoss, 'stop', 'Stop-loss')
  add(form.target, 'target', 'Target')
  return lines
}

function NumberField({ id, label, value, onChange, help, disabled, step = '0.05', min = '0' }) {
  const helpId = `${id}-help`
  return (
    <div className="trade-field">
      <label htmlFor={id}>{label}</label>
      <input id={id} type="number" inputMode="decimal" min={min} step={step} value={value} disabled={disabled}
        onChange={event => onChange(event.target.value)} aria-describedby={help ? helpId : undefined} />
      {help && <p id={helpId} className="trade-help">{help}</p>}
    </div>
  )
}

function QuoteHeader({ selected, quote, quoteError, quoteLoading, onRefresh }) {
  const banner = marketBanner(quote)
  return (
    <div className="trade-quote" aria-busy={quoteLoading}>
      <div>
        <h3>{quote?.name || selected.name}<span className="market-symbol">{selected.symbol}</span></h3>
        {quote && <p className="market-price"><Rupees value={quote.price} /></p>}
        {quote?.market_time && <p className="trade-muted">Last price: {istDateTime(quote.market_time)} IST</p>}
      </div>
      <button type="button" className="btn" onClick={onRefresh} disabled={quoteLoading}>{quoteLoading ? 'Refreshing...' : 'Refresh price'}</button>
      {quoteLoading && !quote && <Skeleton className="skeleton-price trade-quote-wide" label="Loading price..." />}
      {quoteError && <p className="trade-error trade-quote-wide" role="alert">{quoteError}</p>}
      {banner && <p className={`trade-banner trade-banner-${banner.tone}`} role="status">{banner.text}</p>}
    </div>
  )
}

function TicketChart({ symbol, form }) {
  const [range, setRange] = useState('6mo')
  const [data, setData] = useState(null)
  const [error, setError] = useState('')
  const lines = priceLinesFor(form)

  useEffect(() => {
    const controller = new AbortController()
    setData(null)
    setError('')
    api(`/api/market/chart/${encodeURIComponent(symbol)}?range=${range}`, { signal: controller.signal })
      .then(setData)
      .catch(err => { if (err.name !== 'AbortError') setError(err.message) })
    return () => controller.abort()
  }, [symbol, range])

  return (
    <section className="trade-chart" aria-label="Price chart">
      <Toggle label="Chart time range" options={RANGES} value={range} onChange={setRange} />
      {error && <p className="trade-error" role="alert">{error}</p>}
      {!data && !error && <Skeleton className="skeleton-chart" label="Loading chart..." />}
      {data && (
        <PriceChart key={symbol} candles={data.candles} type="candlestick" range={range} overlay={null} priceLines={lines}
          label={`Candlestick chart of ${shortSymbol(symbol)}. Dashed lines mark the prices you have typed into the order form.`} />
      )}
    </section>
  )
}

function Result({ order }) {
  const verb = order.side === 'BUY' ? 'Bought' : 'Sold'
  const name = shortSymbol(order.symbol)
  return (
    <motion.div
      className={`trade-result trade-result-${order.status.toLowerCase()}`}
      role="status"
      initial={{ opacity: 0, y: 12, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ type: 'spring', duration: 0.45, bounce: 0.2 }}
    >
      {order.status === 'FILLED' && <span className="result-mark"><CheckIcon size={16} /></span>}
      <div>
      {order.status === 'FILLED' && <p><strong>Filled.</strong> {verb} {order.quantity} {name} at {inr(order.filled_price)}.{order.after_hours && ' Filled after hours at the last close.'}</p>}
      {order.status === 'PENDING' && <p><strong>Pending.</strong> {order.side === 'BUY' ? 'Buy' : 'Sell'} {order.quantity} {name} order placed.{order.reserved > 0 && ` ${inr(order.reserved)} is reserved until it fills or you cancel it.`} It is checked against price history when you next open the app.</p>}
      {order.status === 'CANCELLED' && <p><strong>Cancelled.</strong> The order for {order.quantity} {name} was cancelled.</p>}
      {order.note && <p className="trade-muted">{order.note}</p>}
      </div>
    </motion.div>
  )
}

export default function TicketTab({ capabilities, account, openPositions, onPlaced }) {
  const features = featureMap(capabilities)
  const [selected, setSelected] = useState(null)
  const [quote, setQuote] = useState(null)
  const [quoteError, setQuoteError] = useState('')
  const [quoteLoading, setQuoteLoading] = useState(false)
  const [quoteTick, setQuoteTick] = useState(0)
  const [form, setForm] = useState(EMPTY_FORM)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [result, setResult] = useState(null)
  const idRef = useRef(null)

  useEffect(() => {
    if (!selected) return undefined
    const controller = new AbortController()
    setQuoteLoading(true)
    setQuoteError('')
    trade(`/quote/${encodeURIComponent(selected.symbol)}`, { signal: controller.signal })
      .then(setQuote)
      .catch(err => { if (err.name !== 'AbortError') setQuoteError(err.message) })
      .finally(() => { if (!controller.signal.aborted) setQuoteLoading(false) })
    return () => controller.abort()
  }, [selected, quoteTick])

  const typeOptions = useMemo(() => ORDER_TYPES.map(type => {
    const state = selectable(capabilities, type.feature)
    return { value: type.value, label: type.label, disabled: !state.enabled, hint: state.hint }
  }), [capabilities])
  const productOptions = useMemo(() => PRODUCTS.map(product => {
    const state = selectable(capabilities, product.feature)
    return { value: product.value, label: product.label, disabled: !state.enabled, hint: state.hint }
  }), [capabilities])

  if (!features.delivery_orders?.unlocked) {
    return (
      <LockedPanel title="Trading is locked" feature={features.delivery_orders}>
        Keep going with Start teaching and Next chapter. Once you have covered how orders work, you can place your first paper trade.
      </LockedPanel>
    )
  }

  const set = (name, value) => { setForm(prev => ({ ...prev, [name]: value })); setResult(null); setError('') }
  const advanced = features.advanced_orders?.unlocked
  const rrrUnlocked = features.target_rrr?.unlocked
  const symbol = selected?.symbol ?? ''
  const quotePrice = quote ? quote.price : null
  const position = findOpenPosition(openPositions, symbol, form.product)
  const closing = closesOpposite(form.side, position)
  const heldQuantity = position?.direction === 'LONG' ? position.quantity : 0
  const full = { ...form, symbol }
  const price = referencePrice({ orderType: form.orderType, quotePrice, limitPrice: form.limitPrice, triggerPrice: form.triggerPrice })
  const value = estimateOrderValue({ ...form, quotePrice })
  const needed = cashNeeded({ side: form.side, product: form.product, quantity: form.quantity, price, position })
  const share = cashShare(needed, account.available_cash)
  const problem = blockingProblem(full)
  const hints = orderHints({ form: full, quotePrice, marketOpen: quote?.market_open, heldQuantity, closing })
  const plan = rrrUnlocked ? rewardToRisk({ side: form.side, entry: price, stopLoss: form.stopLoss, target: form.target }) : null
  const productHint = productOptions.filter(option => option.disabled).map(option => `${option.label}: ${option.hint}`).join('. ')
  const typeLocked = typeOptions.find(option => option.disabled)
  const typeHint = typeLocked ? `Limit, SL and SL-M orders: ${typeLocked.hint}` : ''

  function choose(stock) {
    setSelected(stock)
    setQuote(null)
    setResult(null)
    setError('')
    idRef.current = null
  }

  async function submit(event) {
    event.preventDefault()
    if (sending || problem) return
    setSending(true)
    setError('')
    setResult(null)
    try {
      const order = await placeOrder(buildOrderPayload(full), idRef)
      setResult(order)
      setForm(prev => ({ ...prev, quantity: '', limitPrice: '', triggerPrice: '', stopLoss: '', target: '' }))
      onPlaced()
      setQuoteTick(tick => tick + 1)
    } catch (err) {
      setError(err.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="trade-ticket">
      <aside className="trade-ticket-search" aria-label="Find a stock">
        <SymbolSearch id="trade-search" onSelect={choose} selected={selected?.symbol} />
      </aside>
      <div className="trade-ticket-main">
        {!selected ? (
          <div className="market-empty"><h3>Choose a stock</h3><p>Search NSE or BSE for the stock you want to trade.</p></div>
        ) : (
          <>
            <QuoteHeader selected={selected} quote={quote} quoteError={quoteError} quoteLoading={quoteLoading} onRefresh={() => setQuoteTick(tick => tick + 1)} />
            <form className="trade-form" onSubmit={submit} noValidate>
              <Segmented legend="Side" name="trade-side" value={form.side} onChange={value => set('side', value)}
                options={[{ value: 'BUY', label: 'Buy', tone: 'buy' }, { value: 'SELL', label: 'Sell', tone: 'sell' }]} />
              <Segmented legend="Order type" name="trade-type" value={form.orderType} onChange={value => set('orderType', value)}
                options={typeOptions} hint={typeHint} hintId="trade-type-hint" />
              <p className="trade-help" id="trade-type-desc" aria-live="polite">
                {ORDER_TYPES.find(type => type.value === form.orderType)?.description}
              </p>
              <Segmented legend="Product" name="trade-product" value={form.product} onChange={value => set('product', value)}
                options={productOptions} hint={productHint} hintId="trade-product-hint" />
              <div className="trade-fields">
                <NumberField id="trade-qty" label="Quantity (shares)" value={form.quantity} step="1" min="1" onChange={value => set('quantity', value)}
                  help={heldQuantity > 0 ? `You hold ${heldQuantity} shares (${form.product}).` : 'Whole shares only.'} />
                {(form.orderType === 'SL' || form.orderType === 'SL_M') && (
                  <NumberField id="trade-trigger" label="Trigger price" value={form.triggerPrice} onChange={value => set('triggerPrice', value)}
                    help={form.side === 'BUY' ? 'Must be above the current price.' : 'Must be below the current price.'} />
                )}
                {(form.orderType === 'LIMIT' || form.orderType === 'SL') && (
                  <NumberField id="trade-limit" label="Limit price" value={form.limitPrice} onChange={value => set('limitPrice', value)}
                    help={form.orderType === 'SL'
                      ? (form.side === 'BUY' ? 'At or above the trigger price.' : 'At or below the trigger price.')
                      : 'Fills at this price or better.'} />
                )}
                <NumberField id="trade-stop" label="Stop-loss price (optional)" value={form.stopLoss} disabled={!advanced} onChange={value => set('stopLoss', value)}
                  help={advanced ? `${form.side === 'BUY' ? 'Below' : 'Above'} your entry. Only when opening a position.` : lockHint(features.advanced_orders)} />
                <NumberField id="trade-target" label="Target price (optional)" value={form.target} disabled={!rrrUnlocked} onChange={value => set('target', value)}
                  help={rrrUnlocked ? `${form.side === 'BUY' ? 'Above' : 'Below'} your entry. Only when opening a position.` : lockHint(features.target_rrr)} />
              </div>
              {plan && (
                <p className="trade-rrr" role="status">
                  Risk {inr(plan.risk)} · Reward {inr(plan.reward)} per share · Reward-to-risk <strong><RollingNumber value={plan.ratio} /> : 1</strong>
                </p>
              )}
              <dl className="trade-summary" aria-label="Order summary">
                <div><dt>Estimated value</dt><dd><Rupees value={value} /></dd></div>
                <div><dt>Cash needed</dt><dd><Rupees value={needed} />{share != null && share > 0 && <small> ({percent(share, 1)} of available)</small>}</dd></div>
                <div><dt>Available cash</dt><dd><Rupees value={account.available_cash} /></dd></div>
              </dl>
              {hints.length > 0 && <ul className="trade-hints" aria-label="Order tips">{hints.map(hint => <li key={hint}>{hint}</li>)}</ul>}
              {error && <p className="trade-error" role="alert">{error}</p>}
              {result && <Result order={result} />}
              <div className="trade-submit-row">
                <button type="submit" className={`btn btn-primary btn-large trade-submit-${form.side.toLowerCase()}`} disabled={sending || Boolean(problem)}>
                  <SwapLabel id={`${form.side}-${sending}`}>{sending ? 'Placing order...' : submitLabel({ side: form.side, quantity: form.quantity, symbol })}</SwapLabel>
                </button>
                {problem && <p className="trade-muted" id="trade-problem">{problem}</p>}
              </div>
            </form>
            <TicketChart symbol={symbol} form={full} />
          </>
        )}
      </div>
    </div>
  )
}
