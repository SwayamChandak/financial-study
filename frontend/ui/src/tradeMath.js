import { inr } from './format'

export const ORDER_TYPES = [
  {
    value: 'MARKET', label: 'Market', feature: 'delivery_orders',
    description: 'Buys or sells straight away at the current price. Outside market hours it fills at the last close.',
  },
  {
    value: 'LIMIT', label: 'Limit', feature: 'advanced_orders',
    description: 'Fills only at your limit price or better. Buys fill at or below it, sells at or above it. Stays pending until price reaches it.',
  },
  {
    value: 'SL', label: 'SL', feature: 'advanced_orders',
    description: 'Stop-loss limit. Waits until price reaches the trigger, then becomes a limit order at your limit price. Use it to cap a loss without accepting any price.',
  },
  {
    value: 'SL_M', label: 'SL-M', feature: 'advanced_orders',
    description: 'Stop-loss market. Waits until price reaches the trigger, then becomes a market order and fills at the next available price. In a fast move the fill can be well away from the trigger.',
  },
]

export const PRODUCTS = [
  { value: 'CNC', label: 'CNC (Delivery)', feature: 'delivery_orders' },
  { value: 'MIS', label: 'MIS (Intraday)', feature: 'intraday_short' },
]

const MIS_CUTOFF_MINUTES = 15 * 60 + 20

export function featureMap(capabilities) {
  const map = {}
  for (const feature of capabilities?.features ?? []) map[feature.key] = feature
  return map
}

export function isUnlocked(capabilities, key) {
  return Boolean(featureMap(capabilities)[key]?.unlocked)
}

export function lockHint(feature) {
  const requires = feature?.requires
  if (!requires) return 'Not available yet'
  const where = `Module ${requires.module}, Chapter ${requires.chapter}`
  return `Unlocks after ${where}${requires.title ? `: ${requires.title}` : ''}`
}

export function selectable(capabilities, key) {
  const feature = featureMap(capabilities)[key]
  if (feature?.unlocked) return { enabled: true, hint: '' }
  return { enabled: false, hint: lockHint(feature) }
}

export function unlockedKeys(capabilities) {
  return (capabilities?.features ?? []).filter(feature => feature.unlocked).map(feature => feature.key)
}

export function newlyUnlocked(previousKeys, capabilities) {
  if (!previousKeys) return []
  const known = new Set(previousKeys)
  return (capabilities?.features ?? []).filter(feature => feature.unlocked && !known.has(feature.key))
}

export function unlockNotice(features) {
  const labels = features.map(feature => feature.label)
  if (!labels.length) return ''
  const list = labels.length === 1
    ? labels[0]
    : `${labels.slice(0, -1).join(', ')} and ${labels.at(-1)}`
  return `New in Paper trade: ${list}.`
}

export function parseNumber(text) {
  if (typeof text === 'number') return Number.isFinite(text) ? text : null
  if (typeof text !== 'string' || !text.trim()) return null
  const value = Number(text)
  return Number.isFinite(value) ? value : null
}

export function wholeQuantity(text) {
  const value = parseNumber(text)
  return value !== null && Number.isInteger(value) && value >= 1 ? value : null
}

export function shortSymbol(symbol) {
  return String(symbol ?? '').replace(/\.(NS|BO)$/i, '')
}

export function orderTypeLabel(orderType) {
  return ORDER_TYPES.find(type => type.value === orderType)?.label ?? orderType
}

export function referencePrice({ orderType, quotePrice, limitPrice, triggerPrice }) {
  const limit = parseNumber(limitPrice)
  const trigger = parseNumber(triggerPrice)
  if ((orderType === 'LIMIT' || orderType === 'SL') && limit > 0) return limit
  if (orderType === 'SL_M' && trigger > 0) return trigger
  return parseNumber(quotePrice)
}

export function estimateOrderValue(order) {
  const quantity = wholeQuantity(order.quantity)
  const price = referencePrice(order)
  if (!quantity || !price || price <= 0) return null
  return quantity * price
}

export function closesOpposite(side, position) {
  if (!position) return false
  return (side === 'SELL' && position.direction === 'LONG') || (side === 'BUY' && position.direction === 'SHORT')
}

export function cashNeeded({ side, product, quantity, price, position }) {
  const shares = wholeQuantity(quantity)
  if (!shares || !(price > 0)) return null
  if (side === 'SELL' && product === 'CNC') return 0
  const closing = closesOpposite(side, position) ? Math.min(shares, position.quantity) : 0
  return (shares - closing) * price
}

export function cashShare(needed, available) {
  if (needed == null || !(available > 0)) return null
  return (needed / available) * 100
}

export function rewardToRisk({ side, entry, stopLoss, target }) {
  const e = parseNumber(entry)
  const stop = parseNumber(stopLoss)
  const goal = parseNumber(target)
  if (!(e > 0) || !(stop > 0) || !(goal > 0)) return null
  const risk = side === 'BUY' ? e - stop : stop - e
  const reward = side === 'BUY' ? goal - e : e - goal
  if (risk <= 0 || reward <= 0) return null
  return { risk, reward, ratio: reward / risk }
}

export function afterMisCutoff(now = new Date()) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(now)
  const hour = Number(parts.find(part => part.type === 'hour')?.value)
  const minute = Number(parts.find(part => part.type === 'minute')?.value)
  return hour * 60 + minute >= MIS_CUTOFF_MINUTES
}

export function marketBanner(quote) {
  if (!quote) return null
  if (quote.market_open) {
    return { tone: 'open', text: 'Market is open. Prices are delayed by about 15 minutes.' }
  }
  const price = quote.price > 0 ? ` (${inr(quote.price)})` : ''
  return {
    tone: 'closed',
    text: `Market is closed. Market orders fill at the last close${price} and are marked after hours. Intraday (MIS) orders are unavailable until the market opens.`,
  }
}

export function blockingProblem(form) {
  if (!form.symbol) return 'Search for a stock first.'
  if (!wholeQuantity(form.quantity)) return 'Enter a whole number of shares (1 or more).'
  const limit = parseNumber(form.limitPrice)
  const trigger = parseNumber(form.triggerPrice)
  if ((form.orderType === 'LIMIT' || form.orderType === 'SL') && !(limit > 0)) return 'Enter a limit price above zero.'
  if ((form.orderType === 'SL' || form.orderType === 'SL_M') && !(trigger > 0)) return 'Enter a trigger price above zero.'
  return null
}

export function orderHints({ form, quotePrice, marketOpen, heldQuantity = 0, closing = false, now = new Date() }) {
  const hints = []
  const { side, orderType, product } = form
  const price = parseNumber(quotePrice)
  const trigger = parseNumber(form.triggerPrice)
  const limit = parseNumber(form.limitPrice)
  const entry = referencePrice({ orderType, quotePrice, limitPrice: form.limitPrice, triggerPrice: form.triggerPrice })
  const stop = parseNumber(form.stopLoss)
  const target = parseNumber(form.target)

  if ((orderType === 'SL' || orderType === 'SL_M') && trigger > 0 && price > 0) {
    if (side === 'BUY' && trigger <= price) hints.push('A buy stop trigger must be above the current price.')
    if (side === 'SELL' && trigger >= price) hints.push('A sell stop trigger must be below the current price.')
  }
  if (orderType === 'SL' && trigger > 0 && limit > 0) {
    if (side === 'BUY' && limit < trigger) hints.push('For a buy SL order the limit price must be at or above the trigger.')
    if (side === 'SELL' && limit > trigger) hints.push('For a sell SL order the limit price must be at or below the trigger.')
  }
  if (!closing && entry > 0) {
    if (stop > 0 && ((side === 'BUY' && stop >= entry) || (side === 'SELL' && stop <= entry))) {
      hints.push(`Stop-loss must be ${side === 'BUY' ? 'below' : 'above'} your entry price.`)
    }
    if (target > 0 && ((side === 'BUY' && target <= entry) || (side === 'SELL' && target >= entry))) {
      hints.push(`Target must be ${side === 'BUY' ? 'above' : 'below'} your entry price.`)
    }
  }
  if (closing && (stop > 0 || target > 0)) {
    hints.push('Stop-loss and target apply only when opening a position.')
  }
  if (side === 'SELL' && product === 'CNC') {
    const shares = wholeQuantity(form.quantity)
    if (heldQuantity <= 0) hints.push('Delivery (CNC) orders can only sell shares you hold. Use Intraday (MIS) to sell first.')
    else if (shares && shares > heldQuantity) hints.push(`You hold ${heldQuantity} shares; delivery orders cannot sell more than that.`)
  }
  if (product === 'MIS') {
    if (marketOpen === false) hints.push('Intraday orders are accepted only while the market is open.')
    else if (afterMisCutoff(now)) hints.push('Intraday orders are not accepted after 3:20 pm IST.')
    else hints.push('Open intraday positions are squared off automatically at 3:20 pm IST.')
  }
  return hints
}

export function buildOrderPayload(form, clientOrderId) {
  const payload = {
    client_order_id: clientOrderId,
    symbol: form.symbol,
    side: form.side,
    order_type: form.orderType,
    product: form.product,
    quantity: wholeQuantity(form.quantity),
  }
  if (form.orderType === 'LIMIT' || form.orderType === 'SL') payload.limit_price = parseNumber(form.limitPrice)
  if (form.orderType === 'SL' || form.orderType === 'SL_M') payload.trigger_price = parseNumber(form.triggerPrice)
  const stop = parseNumber(form.stopLoss)
  const target = parseNumber(form.target)
  if (stop > 0) payload.stop_loss_price = stop
  if (target > 0) payload.target_price = target
  return payload
}

export function submissionKey(payload) {
  const { client_order_id: _ignored, ...rest } = payload
  return JSON.stringify(Object.keys(rest).sort().map(key => [key, rest[key]]))
}

export function newClientOrderId() {
  const cryptoApi = globalThis.crypto
  if (cryptoApi?.randomUUID) return cryptoApi.randomUUID()
  return `ord-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

export function submitLabel({ side, quantity, symbol }) {
  if (!symbol) return 'Place order'
  const verb = side === 'SELL' ? 'Sell' : 'Buy'
  const shares = wholeQuantity(quantity)
  return `${verb}${shares ? ` ${shares}` : ''} ${shortSymbol(symbol)}`
}

export function closeOrderFor(position) {
  return {
    symbol: position.symbol,
    side: position.direction === 'SHORT' ? 'BUY' : 'SELL',
    order_type: 'MARKET',
    product: position.product,
    quantity: position.quantity,
  }
}

export function findOpenPosition(positions, symbol, product) {
  return (positions ?? []).find(position => position.symbol === symbol && position.product === product) ?? null
}

export function chapterLabel(issue) {
  if (!issue?.module || !issue?.chapter) return ''
  const where = `Module ${issue.module} · Chapter ${issue.chapter}`
  return issue.chapter_title ? `${where} — ${issue.chapter_title}` : where
}

export function sortOrders(orders) {
  const rank = status => (status === 'PENDING' ? 0 : 1)
  return [...orders].sort((a, b) => rank(a.status) - rank(b.status)
    || String(b.placed_at).localeCompare(String(a.placed_at)))
}
