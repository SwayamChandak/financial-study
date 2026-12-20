import { describe, expect, it } from 'vitest'
import {
  afterMisCutoff, blockingProblem, buildOrderPayload, cashNeeded, cashShare, chapterLabel, closeOrderFor,
  estimateOrderValue, featureMap, findOpenPosition, isUnlocked, lockHint, marketBanner, newClientOrderId,
  newlyUnlocked, orderHints, rewardToRisk, selectable, shortSymbol, sortOrders, submissionKey, submitLabel,
  unlockNotice, unlockedKeys, wholeQuantity,
} from './tradeMath'

const capabilities = {
  completed_through: [1, 6],
  features: [
    { key: 'delivery_orders', label: 'Market orders and delivery', unlocked: true, requires: { module: 1, chapter: 6, title: 'Orders' } },
    { key: 'advanced_orders', label: 'Limit, SL and SL-M orders', unlocked: false, requires: { module: 1, chapter: 9, title: 'The Trading Terminal' } },
    { key: 'intraday_short', label: 'Intraday and short selling', unlocked: false, requires: { module: 1, chapter: 9, title: 'The Trading Terminal' } },
  ],
}
const buyForm = { symbol: 'RELIANCE.NS', side: 'BUY', orderType: 'MARKET', product: 'CNC', quantity: '10', limitPrice: '', triggerPrice: '', stopLoss: '', target: '' }
const hintsFor = (changes, extra = {}) => orderHints({ form: { ...buyForm, ...changes }, quotePrice: 100, marketOpen: true, now: new Date('2025-01-02T06:00:00Z'), ...extra })

describe('capabilities', () => {
  it('maps and checks features by key', () => {
    expect(Object.keys(featureMap(capabilities))).toHaveLength(3)
    expect(isUnlocked(capabilities, 'delivery_orders')).toBe(true)
    expect(isUnlocked(capabilities, 'advanced_orders')).toBe(false)
    expect(isUnlocked(capabilities, 'unknown')).toBe(false)
    expect(isUnlocked(null, 'delivery_orders')).toBe(false)
  })

  it('builds lock hints from requirements', () => {
    expect(lockHint(capabilities.features[1])).toBe('Unlocks after Module 1, Chapter 9: The Trading Terminal')
    expect(lockHint({ requires: { module: 2, chapter: 18 } })).toBe('Unlocks after Module 2, Chapter 18')
    expect(lockHint(undefined)).toBe('Not available yet')
  })

  it('reports whether a feature is selectable', () => {
    expect(selectable(capabilities, 'delivery_orders')).toEqual({ enabled: true, hint: '' })
    expect(selectable(capabilities, 'advanced_orders')).toEqual({
      enabled: false, hint: 'Unlocks after Module 1, Chapter 9: The Trading Terminal',
    })
  })

  it('detects newly unlocked features', () => {
    const next = { features: capabilities.features.map(f => ({ ...f, unlocked: true })) }
    expect(unlockedKeys(capabilities)).toEqual(['delivery_orders'])
    expect(newlyUnlocked(null, next)).toEqual([])
    expect(newlyUnlocked(['delivery_orders'], next).map(f => f.key)).toEqual(['advanced_orders', 'intraday_short'])
    expect(newlyUnlocked(['delivery_orders'], capabilities)).toEqual([])
  })

  it('writes the unlock notice', () => {
    expect(unlockNotice([])).toBe('')
    expect(unlockNotice([{ label: 'Limit, SL and SL-M orders' }])).toBe('New in Paper trade: Limit, SL and SL-M orders.')
    expect(unlockNotice([{ label: 'A' }, { label: 'B' }, { label: 'C' }])).toBe('New in Paper trade: A, B and C.')
  })
})

describe('order maths', () => {
  it('parses whole quantities only', () => {
    expect(wholeQuantity('10')).toBe(10)
    expect(wholeQuantity('0')).toBeNull()
    expect(wholeQuantity('2.5')).toBeNull()
    expect(wholeQuantity('')).toBeNull()
  })

  it('estimates order value from the right reference price', () => {
    const base = { quantity: '10', quotePrice: 100 }
    expect(estimateOrderValue({ ...base, orderType: 'MARKET' })).toBe(1000)
    expect(estimateOrderValue({ ...base, orderType: 'LIMIT', limitPrice: '95' })).toBe(950)
    expect(estimateOrderValue({ ...base, orderType: 'SL_M', triggerPrice: '105' })).toBe(1050)
    expect(estimateOrderValue({ ...base, orderType: 'LIMIT', limitPrice: '' })).toBe(1000)
    expect(estimateOrderValue({ ...base, quantity: '', orderType: 'MARKET' })).toBeNull()
  })

  it('works out cash needed', () => {
    expect(cashNeeded({ side: 'BUY', product: 'CNC', quantity: '10', price: 100 })).toBe(1000)
    expect(cashNeeded({ side: 'SELL', product: 'CNC', quantity: '10', price: 100 })).toBe(0)
    expect(cashNeeded({ side: 'SELL', product: 'MIS', quantity: '10', price: 100 })).toBe(1000)
    const shortPosition = { direction: 'SHORT', quantity: 4 }
    expect(cashNeeded({ side: 'BUY', product: 'MIS', quantity: '10', price: 100, position: shortPosition })).toBe(600)
    expect(cashNeeded({ side: 'BUY', product: 'MIS', quantity: '3', price: 100, position: shortPosition })).toBe(0)
    expect(cashNeeded({ side: 'BUY', product: 'CNC', quantity: '', price: 100 })).toBeNull()
  })

  it('computes the share of available cash', () => {
    expect(cashShare(250, 1000)).toBe(25)
    expect(cashShare(null, 1000)).toBeNull()
    expect(cashShare(100, 0)).toBeNull()
  })
})

describe('rewardToRisk', () => {
  it('handles long plans', () => {
    expect(rewardToRisk({ side: 'BUY', entry: 100, stopLoss: '95', target: '115' })).toEqual({ risk: 5, reward: 15, ratio: 3 })
  })

  it('handles short plans', () => {
    expect(rewardToRisk({ side: 'SELL', entry: 100, stopLoss: '105', target: '90' })).toEqual({ risk: 5, reward: 10, ratio: 2 })
  })

  it('returns null for missing or inverted plans', () => {
    expect(rewardToRisk({ side: 'BUY', entry: 100, stopLoss: '', target: '115' })).toBeNull()
    expect(rewardToRisk({ side: 'BUY', entry: 100, stopLoss: '105', target: '115' })).toBeNull()
    expect(rewardToRisk({ side: 'SELL', entry: 100, stopLoss: '95', target: '90' })).toBeNull()
  })
})

describe('validation', () => {
  it('only blocks on empty or zero fields', () => {
    expect(blockingProblem({ ...buyForm, symbol: '' })).toMatch(/stock/)
    expect(blockingProblem({ ...buyForm, quantity: '0' })).toMatch(/whole number/)
    expect(blockingProblem({ ...buyForm, orderType: 'LIMIT' })).toMatch(/limit price/)
    expect(blockingProblem({ ...buyForm, orderType: 'SL', limitPrice: '99' })).toMatch(/trigger/)
    expect(blockingProblem({ ...buyForm, orderType: 'SL_M', triggerPrice: '101' })).toBeNull()
    expect(blockingProblem(buyForm)).toBeNull()
  })

  it('hints at stop trigger direction', () => {
    expect(hintsFor({ orderType: 'SL_M', triggerPrice: '95' })).toContain('A buy stop trigger must be above the current price.')
    expect(hintsFor({ orderType: 'SL_M', side: 'SELL', product: 'MIS', triggerPrice: '105' }).join(' ')).toMatch(/sell stop trigger must be below/)
    expect(hintsFor({ orderType: 'SL_M', triggerPrice: '105' }).join(' ')).not.toMatch(/stop trigger/)
  })

  it('hints at SL limit versus trigger', () => {
    expect(hintsFor({ orderType: 'SL', triggerPrice: '105', limitPrice: '104' }).join(' ')).toMatch(/at or above the trigger/)
    expect(hintsFor({ orderType: 'SL', side: 'SELL', product: 'MIS', triggerPrice: '95', limitPrice: '96' }).join(' ')).toMatch(/at or below the trigger/)
  })

  it('hints at stop-loss and target sides', () => {
    expect(hintsFor({ stopLoss: '105' }).join(' ')).toMatch(/below your entry/)
    expect(hintsFor({ target: '90' }).join(' ')).toMatch(/above your entry/)
    expect(hintsFor({ side: 'SELL', product: 'MIS', stopLoss: '95' }).join(' ')).toMatch(/above your entry/)
    expect(hintsFor({ stopLoss: '95', target: '110' }).join(' ')).not.toMatch(/entry/)
    expect(hintsFor({ stopLoss: '95' }, { closing: true }).join(' ')).toMatch(/only when opening/)
  })

  it('explains delivery selling and intraday timing', () => {
    expect(hintsFor({ side: 'SELL' }).join(' ')).toMatch(/only sell shares you hold/)
    expect(hintsFor({ side: 'SELL', quantity: '20' }, { heldQuantity: 5 }).join(' ')).toMatch(/hold 5 shares/)
    expect(hintsFor({ side: 'SELL', quantity: '5' }, { heldQuantity: 5 })).toEqual([])
    expect(hintsFor({ product: 'MIS' }, { marketOpen: false }).join(' ')).toMatch(/only while the market is open/)
    expect(hintsFor({ product: 'MIS' }, { now: new Date('2025-01-02T10:00:00Z') }).join(' ')).toMatch(/not accepted after 3:20/)
    expect(hintsFor({ product: 'MIS' }).join(' ')).toMatch(/squared off/)
  })

  it('knows the intraday cutoff in IST', () => {
    expect(afterMisCutoff(new Date('2025-01-02T09:49:00Z'))).toBe(false)
    expect(afterMisCutoff(new Date('2025-01-02T09:50:00Z'))).toBe(true)
  })
})

describe('order building', () => {
  it('builds payloads for each order type', () => {
    expect(buildOrderPayload(buyForm, 'abcdefgh')).toEqual({
      client_order_id: 'abcdefgh', symbol: 'RELIANCE.NS', side: 'BUY', order_type: 'MARKET', product: 'CNC', quantity: 10,
    })
    const sl = buildOrderPayload({ ...buyForm, orderType: 'SL', triggerPrice: '105', limitPrice: '106', stopLoss: '99', target: '120' }, 'abcdefgh')
    expect(sl).toMatchObject({ order_type: 'SL', trigger_price: 105, limit_price: 106, stop_loss_price: 99, target_price: 120 })
    const limit = buildOrderPayload({ ...buyForm, orderType: 'LIMIT', limitPrice: '99', triggerPrice: '5' }, 'abcdefgh')
    expect(limit.limit_price).toBe(99)
    expect(limit).not.toHaveProperty('trigger_price')
  })

  it('keys a submission independently of its id', () => {
    const a = buildOrderPayload(buyForm, 'id-one-aaa')
    const b = buildOrderPayload(buyForm, 'id-two-bbb')
    const c = buildOrderPayload({ ...buyForm, quantity: '11' }, 'id-one-aaa')
    expect(submissionKey(a)).toBe(submissionKey(b))
    expect(submissionKey(a)).not.toBe(submissionKey(c))
  })

  it('generates ids of at least eight characters', () => {
    const first = newClientOrderId()
    expect(first.length).toBeGreaterThanOrEqual(8)
    expect(newClientOrderId()).not.toBe(first)
  })

  it('labels the submit button', () => {
    expect(submitLabel({ side: 'BUY', quantity: '10', symbol: 'RELIANCE.NS' })).toBe('Buy 10 RELIANCE')
    expect(submitLabel({ side: 'SELL', quantity: '', symbol: 'TCS.BO' })).toBe('Sell TCS')
    expect(submitLabel({ side: 'BUY', quantity: '1', symbol: '' })).toBe('Place order')
    expect(shortSymbol('TCS.BO')).toBe('TCS')
  })

  it('builds the opposite market order to close a position', () => {
    expect(closeOrderFor({ symbol: 'TCS.NS', direction: 'LONG', product: 'CNC', quantity: 3 })).toEqual({
      symbol: 'TCS.NS', side: 'SELL', order_type: 'MARKET', product: 'CNC', quantity: 3,
    })
    expect(closeOrderFor({ symbol: 'TCS.NS', direction: 'SHORT', product: 'MIS', quantity: 2 }).side).toBe('BUY')
  })

  it('finds an open position by symbol and product', () => {
    const positions = [{ symbol: 'A.NS', product: 'CNC' }, { symbol: 'A.NS', product: 'MIS' }]
    expect(findOpenPosition(positions, 'A.NS', 'MIS')).toBe(positions[1])
    expect(findOpenPosition(positions, 'B.NS', 'MIS')).toBeNull()
  })
})

describe('display helpers', () => {
  it('describes the market state', () => {
    expect(marketBanner(null)).toBeNull()
    expect(marketBanner({ market_open: true, price: 10 }).tone).toBe('open')
    const closed = marketBanner({ market_open: false, price: 1234.5 })
    expect(closed.tone).toBe('closed')
    expect(closed.text).toContain('₹1,234.50')
    expect(closed.text).toMatch(/Intraday \(MIS\) orders are unavailable/)
  })

  it('labels chapters', () => {
    expect(chapterLabel({ module: 1, chapter: 9, chapter_title: 'The Trading Terminal' })).toBe('Module 1 · Chapter 9 — The Trading Terminal')
    expect(chapterLabel({ module: 2, chapter: 3 })).toBe('Module 2 · Chapter 3')
    expect(chapterLabel({})).toBe('')
  })

  it('puts pending orders first, newest first', () => {
    const sorted = sortOrders([
      { id: 1, status: 'FILLED', placed_at: '2025-01-03' },
      { id: 2, status: 'PENDING', placed_at: '2025-01-01' },
      { id: 3, status: 'PENDING', placed_at: '2025-01-02' },
      { id: 4, status: 'CANCELLED', placed_at: '2025-01-04' },
    ])
    expect(sorted.map(order => order.id)).toEqual([3, 2, 4, 1])
  })
})
