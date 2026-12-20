export const USERNAME_HELP = '3-32 letters, numbers or underscores.'
export const PASSWORD_HELP = 'At least 8 characters.'

const USERNAME_PATTERN = /^[A-Za-z0-9_]{3,32}$/

export function usernameProblem(username) {
  return USERNAME_PATTERN.test(username) ? '' : `Username must be ${USERNAME_HELP.toLowerCase()}`
}

export function passwordProblem(password) {
  if (password.length < 8) return 'Password must be at least 8 characters.'
  if (password.length > 128) return 'Password must be 128 characters or fewer.'
  return ''
}

export function credentialsProblem(mode, username, password) {
  if (mode === 'register') return usernameProblem(username) || passwordProblem(password)
  if (!username) return 'Enter your username.'
  if (!password) return 'Enter your password.'
  return ''
}
