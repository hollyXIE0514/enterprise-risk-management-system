import { authHeaders, handleUnauthorized } from '../shared/auth'

const params = new URLSearchParams(window.location.search)
const fromPath = window.location.pathname.split('/').filter(Boolean).pop()
export const taskId = params.get('task') || fromPath || ''

async function request(path, options = {}) {
  const res = await fetch(path, {
    ...options,
    headers: authHeaders({ 'Content-Type': 'application/json', ...(options.headers || {}) }),
  })
  if (handleUnauthorized(res.status)) {
    throw new Error('401 未登录，正在跳转登录页')
  }
  const text = await res.text()
  if (!res.ok) {
    let detail = text
    try {
      detail = JSON.parse(text).detail || text
    } catch (err) {
      /* 非 JSON 错误 */
    }
    throw new Error(`${res.status} ${detail}`.slice(0, 300))
  }
  try {
    return JSON.parse(text)
  } catch (err) {
    return text
  }
}

const base = () => `/api/tasks/${taskId}`

export const api = {
  draft: () => request(`${base()}/draft`),
  guard: () => request(`${base()}/edit-report`),
  catalog: () => request(`${base()}/catalog`),
  lock: (owner) => request(`${base()}/lock?owner=${encodeURIComponent(owner)}`, { method: 'POST' }),
  unlock: (owner) => request(`${base()}/lock?owner=${encodeURIComponent(owner)}`, { method: 'DELETE' }),
  save: (body) => request(`${base()}/draft`, { method: 'PUT', body: JSON.stringify(body) }),
  autosave: (body) =>
    request(`${base()}/draft/autosave`, { method: 'PUT', body: JSON.stringify(body) }),
  preview: () => request(`${base()}/draft/preview`, { method: 'POST' }),
  history: () => request(`${base()}/draft/history`),
  historyItem: (rev) => request(`${base()}/draft/history/${encodeURIComponent(rev)}`),
  pdf: (version = '') => `${base()}/draft-pdf${version ? `?v=${encodeURIComponent(version)}` : ''}`,
  downloadPdf: () => `${base()}/draft-pdf?download=1`,
}
