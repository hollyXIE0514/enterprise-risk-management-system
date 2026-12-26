import { authHeaders, handleUnauthorized } from './shared/auth'

const BASE = ''

async function request(path, options = {}) {
  const res = await fetch(BASE + path, {
    headers: authHeaders({ 'Content-Type': 'application/json' }),
    ...options,
    headers: authHeaders({ 'Content-Type': 'application/json', ...(options.headers || {}) }),
  })
  if (handleUnauthorized(res.status)) {
    throw new Error('401 未登录，正在跳转登录页')
  }
  if (!res.ok) {
    const text = await res.text()
    throw new Error(text || `HTTP ${res.status}`)
  }
  return res
}

export async function submitTask(payload) {
  return (
    await request('/api/tasks', { method: 'POST', body: JSON.stringify(payload) })
  ).json()
}

export async function listTasks() {
  return (await request('/api/tasks')).json()
}

export async function getTask(id) {
  return (await request(`/api/tasks/${encodeURIComponent(id)}`)).json()
}

export async function getReport(id) {
  return await (await request(`/api/tasks/${encodeURIComponent(id)}/report`)).text()
}

export async function getChapters(edition = 'detailed') {
  return (await request(`/api/chapters?edition=${encodeURIComponent(edition)}`)).json()
}

export async function listBundles() {
  return (await request('/api/bundles')).json()
}

export async function getReportSpec(edition = 'detailed') {
  return (await request(`/api/report-spec?edition=${encodeURIComponent(edition)}`)).json()
}

export async function retryTask(id) {
  return (
    await request(`/api/tasks/${encodeURIComponent(id)}/retry`, { method: 'POST' })
  ).json()
}

export async function getReviews(id) {
  return (await request(`/api/tasks/${encodeURIComponent(id)}/reviews`)).json()
}

export async function getVersions(id) {
  return (await request(`/api/tasks/${encodeURIComponent(id)}/versions`)).json()
}

export async function getVerification(id) {
  try {
    return (await request(`/api/tasks/${encodeURIComponent(id)}/verification`)).json()
  } catch {
    return null
  }
}

export async function getDiff(id, a, b) {
  return (await request(`/api/tasks/${encodeURIComponent(id)}/diff?a=${a}&b=${b}`)).json()
}

export async function review(id, decision, feedback = '', targets = [], reviewer = '审核员') {
  return (
    await request(`/api/tasks/${encodeURIComponent(id)}/review?decision=${decision}`, {
      method: 'POST',
      body: JSON.stringify({ feedback, targets, reviewer }),
    })
  ).json()
}
