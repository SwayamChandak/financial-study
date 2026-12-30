import { useId } from 'react'
import { Pill } from './controls'
import { LockIcon } from './icons'
import { lockHint } from './tradeMath'

export function Badge({ kind, children }) {
  return <span className={`trade-badge trade-badge-${kind}`}>{children}</span>
}

export function directionBadge(direction) {
  return <Badge kind={direction === 'SHORT' ? 'short' : 'long'}>{direction}</Badge>
}

export function productBadge(product) {
  return <Badge kind={product === 'MIS' ? 'mis' : 'cnc'}>{product}</Badge>
}

export function statusBadge(status) {
  return <Badge kind={String(status).toLowerCase()}>{status}</Badge>
}

export function LockedPanel({ title, feature, children }) {
  return (
    <div className="trade-locked">
      <LockIcon size={22} />
      <div>
        <h3>{title}</h3>
        <p>{children}</p>
        <p className="trade-locked-hint">{lockHint(feature)}.</p>
      </div>
    </div>
  )
}

export function Segmented({ legend, name, value, onChange, options, hint, hintId }) {
  const pill = useId()
  return (
    <fieldset className="trade-field trade-seg-field">
      <legend>{legend}</legend>
      <div className="trade-seg">
        {options.map(option => (
          <label key={option.value} className="trade-seg-item" title={option.disabled ? option.hint : undefined}>
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={value === option.value}
              disabled={option.disabled}
              onChange={() => onChange(option.value)}
              aria-describedby={hint ? hintId : undefined}
            />
            {value === option.value && <Pill id={pill} className={option.tone ? `pill-${option.tone}` : ''} />}
            <span className="trade-seg-face">
              {option.disabled && <LockIcon size={13} />}
              {option.label}
            </span>
          </label>
        ))}
      </div>
      {hint && <p id={hintId} className="trade-help">{hint}</p>}
    </fieldset>
  )
}

export function Table({ label, children }) {
  return (
    <div className="trade-table-wrap" tabIndex={0} role="region" aria-label={label}>
      <table>{children}</table>
    </div>
  )
}
