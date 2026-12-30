import { useState } from 'react'
import { api } from './api'
import { shortSymbol } from './tradeMath'

export function exchangeLabel(symbol) {
  if (symbol.startsWith('^')) return 'Index'
  return symbol.endsWith('.NS') ? 'NSE' : 'BSE'
}

export function StockRow({ stock, selected, onSelect }) {
  const isIndex = stock.symbol.startsWith('^')
  return (
    <button type="button" className="market-stock" aria-current={selected === stock.symbol || undefined} onClick={() => onSelect(stock)}>
      <strong>{isIndex ? stock.name : shortSymbol(stock.symbol)}</strong>
      <span>{isIndex ? stock.symbol : `${exchangeLabel(stock.symbol)} · ${stock.name}`}</span>
    </button>
  )
}

export default function SymbolSearch({ onSelect, selected, id = 'market-search', label = 'Find a stock' }) {
  const [query, setQuery] = useState('')
  const [exchange, setExchange] = useState('NS')
  const [results, setResults] = useState(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState('')

  async function search(event) {
    event.preventDefault()
    if (!query.trim() || searching) return
    setSearching(true)
    setSearchError('')
    setResults(null)
    try {
      const stocks = await api(`/api/market/search?q=${encodeURIComponent(query.trim())}`)
      setResults(stocks.filter(stock => stock.symbol.endsWith(`.${exchange}`)))
    } catch (error) {
      setSearchError(error.message)
    } finally {
      setSearching(false)
    }
  }

  return (
    <>
      <form onSubmit={search}>
        <label htmlFor={id}>{label}</label>
        <input id={id} type="search" value={query} onChange={event => setQuery(event.target.value)} placeholder="Company or symbol" maxLength={80} disabled={searching} />
        <div className="market-search-row">
          <select aria-label="Exchange" value={exchange} onChange={event => { setExchange(event.target.value); setResults(null) }} disabled={searching}>
            <option value="NS">NSE</option><option value="BO">BSE</option>
          </select>
          <button type="submit" className="btn" disabled={searching || !query.trim()}>
            {searching ? 'Searching...' : 'Search'}
          </button>
        </div>
      </form>
      {searchError && <p className="market-error" role="alert">{searchError}</p>}
      {results && (
        <div className="market-list"><h3>Search results</h3>
          {results.length === 0 && <p className="market-muted">No stocks found on this exchange.</p>}
          {results.map(stock => <StockRow key={stock.symbol} stock={stock} selected={selected} onSelect={onSelect} />)}
        </div>
      )}
    </>
  )
}
