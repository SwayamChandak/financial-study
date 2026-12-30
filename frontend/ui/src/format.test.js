import { describe, expect, it } from 'vitest'
import { dateTime, duration, inr, inrWhole, istDateTime, money, percent, pnlClass, rangeChange, signedInr, signedPercent } from './format'

describe('market formatters', () => {
  it('keeps the Market Explorer number format', () => {
    expect(money.format(1234.5)).toBe('1,234.50')
    expect(money.format(1000000)).toBe('10,00,000.00')
  })

  it('formats timestamps in IST', () => {
    expect(dateTime.format(new Date('2025-01-02T10:00:00Z'))).toMatch(/3:30/)
  })
})

describe('inr', () => {
  it('prefixes the rupee sign with en-IN grouping', () => {
    expect(inr(1000000)).toBe('₹10,00,000.00')
    expect(inr(1234.5)).toBe('₹1,234.50')
  })

  it('shows negatives with a leading minus and never -0', () => {
    expect(inr(-250.1)).toBe('-₹250.10')
    expect(inr(-0.001)).toBe('₹0.00')
  })

  it('returns a dash for missing values', () => {
    expect(inr(null)).toBe('—')
    expect(inr(undefined)).toBe('—')
    expect(inr(NaN)).toBe('—')
  })

  it('formats whole rupees', () => {
    expect(inrWhole(1000000)).toBe('₹10,00,000')
  })
})

describe('signed values', () => {
  it('adds plus and minus signs', () => {
    expect(signedInr(1500)).toBe('+₹1,500.00')
    expect(signedInr(-1500)).toBe('-₹1,500.00')
    expect(signedInr(0)).toBe('₹0.00')
    expect(signedPercent(2.345)).toBe('+2.35%')
    expect(signedPercent(-0.5)).toBe('-0.50%')
    expect(signedPercent(0)).toBe('0.00%')
    expect(signedPercent(null)).toBe('—')
  })

  it('formats plain percentages', () => {
    expect(percent(12.3456)).toBe('12.35%')
    expect(percent(12.3456, 1)).toBe('12.3%')
    expect(percent(undefined)).toBe('—')
  })

  it('maps profit and loss to classes', () => {
    expect(pnlClass(10)).toBe('trade-gain')
    expect(pnlClass(-10)).toBe('trade-loss')
    expect(pnlClass(0)).toBe('trade-flat')
    expect(pnlClass(0.001)).toBe('trade-flat')
    expect(pnlClass(null)).toBe('trade-flat')
  })
})

describe('duration', () => {
  it('uses the two largest units', () => {
    expect(duration(45)).toBe('45s')
    expect(duration(300)).toBe('5m')
    expect(duration(8100)).toBe('2h 15m')
    expect(duration(7200)).toBe('2h')
    expect(duration(90000)).toBe('1d 1h')
    expect(duration(86400 * 3)).toBe('3d')
  })

  it('handles missing or negative values', () => {
    expect(duration(null)).toBe('—')
    expect(duration(-5)).toBe('—')
    expect(duration(0)).toBe('0s')
  })
})

describe('istDateTime', () => {
  it('converts ISO strings and epoch seconds to IST', () => {
    expect(istDateTime('2025-01-02T10:00:00Z')).toMatch(/3:30/)
    expect(istDateTime('2025-01-02T10:00:00+00:00')).toMatch(/3:30/)
    expect(istDateTime(1735812000)).toMatch(/Jan 2025/)
  })

  it('treats timestamps without a zone as UTC', () => {
    expect(istDateTime('2025-01-02T10:00:00')).toMatch(/3:30/)
  })

  it('returns a dash for missing or invalid input', () => {
    expect(istDateTime(null)).toBe('—')
    expect(istDateTime('')).toBe('—')
    expect(istDateTime('garbage')).toBe('—')
  })
})

describe('rangeChange', () => {
  it('measures from the first open to the latest price', () => {
    expect(rangeChange([{ open: 200 }, { open: 210 }], 250)).toBe(25)
    expect(rangeChange([{ open: 200 }], 150)).toBe(-25)
  })

  it('returns null when there is nothing to compare', () => {
    expect(rangeChange([], 100)).toBeNull()
    expect(rangeChange([{ open: 0 }], 100)).toBeNull()
    expect(rangeChange([{ open: 100 }], null)).toBeNull()
  })
})
