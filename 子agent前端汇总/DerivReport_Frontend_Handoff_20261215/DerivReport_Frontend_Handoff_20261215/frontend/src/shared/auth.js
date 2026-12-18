// 前端统一鉴权：token 存 localStorage，所有请求自动带 Authorization
export function getToken() {
  return localStorage.getItem('dr_token') || ''
}

export function setToken(token) {
  localStorage.setItem('dr_token', token)
}

export function getPrincipal() {
  try {
    return JSON.parse(localStorage.getItem('dr_principal') || 'null')
  } catch (err) {
    return null
  }
}

export function setPrincipal(principal) {
  localStorage.setItem('dr_principal', JSON.stringify(principal || {}))
}

export function clearAuth() {
  localStorage.removeItem('dr_token')
  localStorage.removeItem('dr_principal')
}

export function authHeaders(extra = {}) {
  const token = getToken()
  return token ? { ...extra, Authorization: `Bearer ${token}` } : { ...extra }
}

export function redirectToLogin() {
  const next = window.location.pathname + window.location.search
  window.location.href = `/login?next=${encodeURIComponent(next)}`
}

export function handleUnauthorized(status) {
  if (status === 401) {
    redirectToLogin()
    return true
  }
  return false
}
