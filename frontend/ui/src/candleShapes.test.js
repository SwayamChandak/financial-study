import { describe, expect, it } from 'vitest'
import { CANDLES, describeCandle, movingAverage, spreadLabels } from './candleShapes'

describe('CANDLES', () => {
  it('keeps the high and low outside the body', () => {
    for (const { open, high, low, close } of CANDLES) {
      expect(high).toBeGreaterThanOrEqual(Math.max(open, close))
      expect(low).toBeLessThanOrEqual(Math.min(open, close))
    }
  })
})

describe('describeCandle', () => {
  const title = (open, high, low, close) => describeCandle({ open, high, low, close }).title

  it('names the shapes the course teaches', () => {
    expect(title(100, 110, 90, 100.5)).toBe('Doji')
    expect(title(100, 102.5, 90, 102)).toBe('Long lower wick')
    expect(title(100, 112, 99.5, 102)).toBe('Long upper wick')
    expect(title(100, 110.5, 99.5, 110)).toBe('Strong up candle')
    expect(title(110, 110.5, 99.5, 100)).toBe('Strong down candle')
    expect(title(100, 108, 97, 105)).toBe('Up candle')
    expect(title(105, 108, 97, 100)).toBe('Down candle')
  })

  it('treats a candle with no range as a doji', () => {
    expect(title(100, 100, 100, 100)).toBe('Doji')
  })
})

describe('movingAverage', () => {
  it('starts once there are enough closes', () => {
    expect(movingAverage([{ close: 1 }, { close: 2 }, { close: 6 }], 2)).toEqual([null, 1.5, 4])
  })
})

describe('spreadLabels', () => {
  it('leaves labels alone when they already fit', () => {
    expect(spreadLabels([10, 40, 80], 14, 0, 100)).toEqual([10, 40, 80])
  })

  it('separates labels that collide and keeps their order', () => {
    expect(spreadLabels([50, 51, 10], 14, 0, 100)).toEqual([50, 64, 10])
  })

  it('stays inside the bounds', () => {
    expect(spreadLabels([98, 99], 14, 0, 100)).toEqual([86, 100])
  })
})
