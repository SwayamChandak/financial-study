import { describe, expect, it } from 'vitest'
import { credentialsProblem, passwordProblem, usernameProblem } from './authRules'

describe('usernameProblem', () => {
  it('accepts 3-32 letters, digits and underscores', () => {
    expect(usernameProblem('abc')).toBe('')
    expect(usernameProblem('Swayam_01')).toBe('')
    expect(usernameProblem('a'.repeat(32))).toBe('')
  })

  it('rejects bad length and characters', () => {
    expect(usernameProblem('ab')).not.toBe('')
    expect(usernameProblem('a'.repeat(33))).not.toBe('')
    expect(usernameProblem('has space')).not.toBe('')
    expect(usernameProblem('dash-name')).not.toBe('')
    expect(usernameProblem('')).not.toBe('')
  })
})

describe('passwordProblem', () => {
  it('enforces 8-128 characters', () => {
    expect(passwordProblem('1234567')).not.toBe('')
    expect(passwordProblem('12345678')).toBe('')
    expect(passwordProblem('x'.repeat(128))).toBe('')
    expect(passwordProblem('x'.repeat(129))).not.toBe('')
  })
})

describe('credentialsProblem', () => {
  it('applies format rules only when creating an account', () => {
    expect(credentialsProblem('login', 'ab', 'short')).toBe('')
    expect(credentialsProblem('register', 'ab', 'longenough')).toMatch(/Username/)
    expect(credentialsProblem('register', 'abc', 'short')).toMatch(/Password/)
    expect(credentialsProblem('register', 'abc', 'longenough')).toBe('')
  })

  it('requires both fields to sign in', () => {
    expect(credentialsProblem('login', '', 'x')).toMatch(/username/)
    expect(credentialsProblem('login', 'abc', '')).toMatch(/password/)
  })
})
