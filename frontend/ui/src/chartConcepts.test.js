import { describe, expect, it } from 'vitest'
import {
  candlePatternsIn,
  chartLinksIn,
  conceptConfig,
  detectConcepts,
  filterCandlePatterns,
} from './chartConcepts'

describe('detectConcepts', () => {
  it('matches moving average wording', () => {
    expect(detectConcepts('A 50-day moving average smooths price.')).toEqual(['moving_average'])
    expect(detectConcepts('Watch the SMA crossover.')).toEqual(['moving_average'])
  })

  it('does not match MACD-only passages as moving averages', () => {
    expect(detectConcepts('The moving average convergence divergence (MACD) line.')).toEqual([])
  })

  it('matches relative strength index as RSI only', () => {
    expect(detectConcepts('The relative strength index is 14 periods.')).toEqual(['rsi'])
  })

  it('matches RSI abbreviation', () => {
    expect(detectConcepts('An RSI above 70 is overbought.')).toEqual(['rsi'])
  })

  it('does not match bare support', () => {
    expect(detectConcepts('The company gives customer support by phone.')).toEqual([])
  })

  it('matches support and resistance levels', () => {
    expect(detectConcepts('Identify support levels and resistance zones.')).toEqual(['support_resistance'])
  })

  it('matches beta as relative strength', () => {
    expect(detectConcepts('A stock with beta above 1 moves more than the market.')).toEqual(['relative_strength'])
  })

  it('matches doji and spinning top candlestick wording', () => {
    expect(detectConcepts('A doji shows the open and close are equal.')).toEqual(['candlestick'])
    expect(detectConcepts('Spinning tops signal indecision.')).toEqual(['candlestick'])
    expect(detectConcepts('A spinning top candle.')).toEqual(['candlestick'])
  })

  it('matches the other book candlestick patterns', () => {
    expect(detectConcepts('A hammer after a fall is bullish.')).toEqual(['candlestick'])
    expect(detectConcepts('A bullish engulfing pattern reverses the trend.')).toEqual(['candlestick'])
    expect(detectConcepts('Watch for a morning star.')).toEqual(['candlestick'])
    expect(detectConcepts('A dark cloud cover follows an uptrend.')).toEqual(['candlestick'])
  })

  it('never attaches the panel-only correlation concept to messages', () => {
    expect(detectConcepts('Low correlation helps diversification.')).toEqual([])
  })

  it('returns at most two concepts in registry order', () => {
    expect(detectConcepts('RSI, a moving average, support levels and beta.')).toEqual([
      'moving_average',
      'support_resistance',
    ])
  })

  it('returns an empty list for plain text', () => {
    expect(detectConcepts('Stocks are shares of a company.')).toEqual([])
    expect(detectConcepts('')).toEqual([])
    expect(detectConcepts(undefined)).toEqual([])
  })
})

describe('candlePatternsIn', () => {
  it('returns only the pattern named in the text', () => {
    expect(candlePatternsIn('A doji shows indecision.')).toEqual(['doji'])
    expect(candlePatternsIn('An engulfing pattern after a fall.')).toEqual(['engulfing'])
  })

  it('returns matched patterns in list order', () => {
    expect(candlePatternsIn('A hammer, then a doji.')).toEqual(['doji', 'hammer'])
  })
})

describe('chartLinksIn', () => {
  it('gives one link per candlestick pattern named in the text, capped at two', () => {
    const links = chartLinksIn('A doji, a hammer and a morning star.')
    expect(links.map(link => link.candlePattern)).toEqual(['doji', 'hammer'])
    expect(links.every(link => link.overlay === 'candles')).toBe(true)
  })

  it('keeps the two-link cap across concepts', () => {
    const links = chartLinksIn('RSI, a moving average, support levels and beta.')
    expect(links.map(link => link.concept)).toEqual(['moving_average', 'support_resistance'])
  })

  it('returns no links for plain text', () => {
    expect(chartLinksIn('Stocks are shares of a company.')).toEqual([])
  })
})

describe('filterCandlePatterns', () => {
  const patterns = [
    { time: 1, kind: 'bullish_engulfing', price: 10 },
    { time: 2, kind: 'doji', price: 11 },
    { time: 3, kind: 'bearish_engulfing', price: 12 },
  ]

  it('keeps both bullish and bearish kinds for a grouped pattern', () => {
    expect(filterCandlePatterns(patterns, 'engulfing').map(p => p.time)).toEqual([1, 3])
  })

  it('keeps only the chosen single-kind pattern', () => {
    expect(filterCandlePatterns(patterns, 'doji')).toEqual([patterns[1]])
  })

  it('returns everything for all patterns', () => {
    expect(filterCandlePatterns(patterns, 'all')).toEqual(patterns)
  })
})

describe('conceptConfig', () => {
  it('starts the candlestick concept with all patterns selected', () => {
    expect(conceptConfig('candlestick')).toMatchObject({ overlay: 'candles', candlePattern: 'all' })
  })

  it('seeds the default stock and benchmark for a concept', () => {
    expect(conceptConfig('rsi')).toEqual({
      concept: 'rsi',
      symbol: 'RELIANCE.NS',
      benchmark: '^NSEI',
      range: '1y',
      overlay: 'rsi',
    })
  })

  it('returns null for an unknown concept', () => {
    expect(conceptConfig('macd')).toBeNull()
  })
})
