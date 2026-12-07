const API_URL = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

async function request(path, body) {
  const controller = new AbortController()
  const timeout = setTimeout(() => controller.abort(), path === '/wrapped' ? 190_000 : 45_000)
  let response
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal: controller.signal,
    })
  } catch (error) {
    if (error?.name === 'AbortError') throw new Error('Сервер отвечает слишком долго. Попробуй ещё раз.')
    throw new Error('Не удалось связаться с сервером. Проверь интернет и попробуй ещё раз.')
  } finally {
    clearTimeout(timeout)
  }
  let payload = {}
  try { payload = await response.json() } catch { throw new Error('Сервер вернул непонятный ответ. Попробуй ещё раз.') }
  if (!response.ok) throw new Error(payload.error || 'Что-то пошло не так')
  return payload
}

export const pulseApi = {
  start: (credentials) => request('/auth/start', credentials),
  code: (flowId, code) => request('/auth/code', { flowId, code }),
  wrapped: (authToken, settings) => request('/wrapped', { authToken, ...settings }),
  logout: (token) => request('/logout', { token }).catch(() => null),
}
