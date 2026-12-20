import { useState } from 'react'
import { api } from './api'

export default function SymbolSearch({ onSelect, id = 'market-search', label = 'Find a stock' }) {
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
        <div className="market-search-row">
          <input id={id} value={query} onChange={event => setQuery(event.target.value)} placeholder="Company or symbol" maxLength={80} disabled={searching} />
          <select aria-label="Exchange" value={exchange} onChange={event => { setExchange(event.target.value); setResults(null) }} disabled={searching}>
            <option value="NS">NSE</option><option value="BO">BSE</option>
          </select>
        </div>
        <button type="submit" className="market-button market-search-button" disabled={searching || !query.trim()}>
          {searching ? 'Searching...' : 'Search'}
        </button>
      </form>
      {searchError && <p className="market-error" role="alert">{searchError}</p>}
      {results && (
        <div className="market-list"><h3>Search results</h3>
          {results.length === 0 && <p className="market-muted">No stocks found on this exchange.</p>}
          {results.map(stock => <button key={stock.symbol} type="button" className="market-stock" onClick={() => onSelect(stock)}>
            <strong>{stock.symbol}</strong><span>{stock.name}</span>
          </button>)}
        </div>
      )}
    </>
  )
}
