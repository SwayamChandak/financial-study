export const DEFAULT_SYMBOL = 'RELIANCE.NS'
export const DEFAULT_BENCHMARK = '^NSEI'

export const INDICES = [
  { symbol: '^NSEI', name: 'Nifty 50' },
  { symbol: '^BSESN', name: 'Sensex' },
  { symbol: '^NSEBANK', name: 'Bank Nifty' },
  { symbol: '^CNXIT', name: 'Nifty IT' },
  { symbol: '^CNXAUTO', name: 'Nifty Auto' },
  { symbol: '^CNXPHARMA', name: 'Nifty Pharma' },
  { symbol: '^CNXFMCG', name: 'Nifty FMCG' },
]

export const CANDLE_PATTERNS = [
  { id: 'doji', label: 'Doji', kinds: ['doji'], pattern: /\bdoji(s)?\b/i },
  { id: 'spinning_top', label: 'Spinning top', kinds: ['spinning_top'], pattern: /spinning tops?/i },
  { id: 'marubozu', label: 'Marubozu', kinds: ['bullish_marubozu', 'bearish_marubozu'], pattern: /marubozu/i },
  { id: 'hammer', label: 'Hammer', kinds: ['hammer'], pattern: /\bhammers?\b/i },
  { id: 'hanging_man', label: 'Hanging man', kinds: ['hanging_man'], pattern: /hanging man/i },
  { id: 'shooting_star', label: 'Shooting star', kinds: ['shooting_star'], pattern: /shooting star/i },
  { id: 'engulfing', label: 'Engulfing', kinds: ['bullish_engulfing', 'bearish_engulfing'], pattern: /engulfing/i },
  { id: 'harami', label: 'Harami', kinds: ['bullish_harami', 'bearish_harami'], pattern: /harami/i },
  { id: 'piercing', label: 'Piercing pattern', kinds: ['piercing'], pattern: /piercing pattern/i },
  { id: 'dark_cloud_cover', label: 'Dark cloud cover', kinds: ['dark_cloud_cover'], pattern: /dark cloud cover/i },
  { id: 'morning_star', label: 'Morning star', kinds: ['morning_star'], pattern: /morning star/i },
  { id: 'evening_star', label: 'Evening star', kinds: ['evening_star'], pattern: /evening star/i },
]

const CANDLESTICK_PATTERN = new RegExp(CANDLE_PATTERNS.map(item => item.pattern.source).join('|'), 'i')

export const CONCEPTS = [
  {
    id: 'moving_average',
    label: 'Moving averages',
    pattern: /moving averages?(?! convergence)|\bSMA\b|\b(20|50)[- ]day average/i,
    caption: 'A moving average smooths out daily noise. When the 20-day line crosses the 50-day line, short-term momentum has shifted.',
    range: '1y',
    overlay: 'sma',
    inMessages: true,
  },
  {
    id: 'support_resistance',
    label: 'Support and resistance',
    pattern: /support (level|zone)s?|resistance (level|zone)s?|support and resistance/i,
    caption: 'Support is a price floor where buyers tend to step in. Resistance is a ceiling where sellers tend to appear. The dashed lines mark levels the price has repeatedly tested.',
    range: '1y',
    overlay: 'levels',
    inMessages: true,
  },
  {
    id: 'rsi',
    label: 'RSI',
    pattern: /\bRSI\b|relative strength index/i,
    caption: 'The Relative Strength Index (14 days) measures how fast price has moved. Readings above 70 suggest overbought conditions, and below 30 suggest oversold.',
    range: '1y',
    overlay: 'rsi',
    inMessages: true,
  },
  {
    id: 'candlestick',
    label: 'Candlestick patterns',
    pattern: CANDLESTICK_PATTERN,
    caption: 'Candlestick patterns summarise a day or a few days of trading in one shape. Markers show where each pattern appears; green arrows are bullish, red arrows bearish, and yellow or purple dots indicate indecision.',
    range: '1y',
    overlay: 'candles',
    inMessages: true,
  },
  {
    id: 'relative_strength',
    label: 'Stock vs index',
    pattern: /relative strength(?! index)|\bbeta\b/i,
    caption: 'Both lines start at 100. When the stock line is above the index line, the stock has outperformed the market over this period. Beta measures how strongly the stock moves with the index.',
    range: '1y',
    overlay: 'compare',
    inMessages: true,
  },
  {
    id: 'correlation',
    label: 'Correlation',
    pattern: /correlation|diversification/i,
    caption: 'Correlation measures how closely two stocks move together, from -1 to +1. Low correlation between holdings can reduce portfolio risk.',
    range: '1y',
    overlay: 'correlation',
    inMessages: false,
  },
]

export function conceptById(id) {
  return CONCEPTS.find(concept => concept.id === id) ?? null
}

export function conceptConfig(id) {
  const concept = conceptById(id)
  if (!concept) return null
  return {
    concept: concept.id,
    symbol: DEFAULT_SYMBOL,
    benchmark: DEFAULT_BENCHMARK,
    range: concept.range,
    overlay: concept.overlay,
    ...(concept.id === 'candlestick' ? { candlePattern: 'all' } : {}),
  }
}

export function candlePatternsIn(text) {
  if (!text) return []
  return CANDLE_PATTERNS.filter(item => item.pattern.test(text)).map(item => item.id)
}

export function chartLinksIn(text) {
  if (!text) return []
  const links = []
  for (const concept of CONCEPTS) {
    if (links.length === 2) break
    if (!concept.inMessages || !concept.pattern.test(text)) continue
    if (concept.id === 'candlestick') {
      for (const candlePattern of candlePatternsIn(text)) {
        if (links.length === 2) break
        links.push({ ...conceptConfig('candlestick'), candlePattern })
      }
    } else {
      links.push(conceptConfig(concept.id))
    }
  }
  return links
}

export function filterCandlePatterns(patterns, candlePattern) {
  const item = CANDLE_PATTERNS.find(entry => entry.id === candlePattern)
  if (!item) return patterns
  return patterns.filter(pattern => item.kinds.includes(pattern.kind))
}

export function detectConcepts(text) {
  if (!text) return []
  return CONCEPTS
    .filter(concept => concept.inMessages && concept.pattern.test(text))
    .slice(0, 2)
    .map(concept => concept.id)
}
