import { api } from './api'
import { newClientOrderId, submissionKey } from './tradeMath'

export function trade(path, options = {}) {
  return api(`/api/trade${path}`, options)
}

export async function placeOrder(payload, idRef) {
  const key = submissionKey(payload)
  if (!idRef.current || idRef.current.key !== key) idRef.current = { key, id: newClientOrderId() }
  const order = await trade('/orders', { method: 'POST', body: { ...payload, client_order_id: idRef.current.id } })
  idRef.current = null
  return order
}
