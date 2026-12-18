import './workbench.css'

const portal = 'http://127.0.0.1:8790'
const [prefix, page, stamp] = window.name.split(':')
const integrated = window.parent !== window && prefix === 'riskdesk' &&
  ['reports', 'edit', 'review', 'verify', 'ai'].includes(page)
export const taskMode = integrated && page !== 'reports' && page !== 'ai' && /^\d{8}-\d{6}-\d{6}$/.test(stamp)
export function switchPage(destination, block = '') {
  if (!taskMode) return false
  parent.postMessage({type:'desk-report', page:destination, stamp, block}, portal)
  return true
}

if (integrated) {
  document.documentElement.classList.add('desk-report')
  if (taskMode) document.documentElement.classList.add('task-report')
  // Keep the native document mounted while navigating to other stages.
  window.addEventListener('message', ({source,origin,data}) => {
    if (source !== parent || origin !== portal || data?.type !== 'desk-activate' || data.stamp !== stamp) return
    if (taskMode && location.pathname.startsWith('/editor/') && /^blk-[\w.-]+$/.test(data.target)) {
      history.replaceState(null, '', '#' + data.target)
      window.dispatchEvent(new HashChangeEvent('hashchange'))
    }
    if (data.returning) {
      if (['/login','/static/login.html'].includes(location.pathname) && localStorage.getItem('dr_token')) {
        const next = new URLSearchParams(location.search).get('next')
        if (next?.startsWith('/desk/' + stamp)) location.replace(next)
      } else window.dispatchEvent(new Event('desk-refresh'))
    }
  })
  if (taskMode) document.addEventListener('click', e => {
    const link = e.target.closest('a[href]')
    if (!link || e.defaultPrevented || e.ctrlKey || e.metaKey || e.shiftKey || link.target === '_blank') return
    const url = new URL(link.href)
    if (url.origin !== location.origin) return
    const [,kind,id] = url.pathname.split('/')
    if (['editor','verify'].includes(kind) && ['REVIEW-'+stamp,'REVIEW-'+stamp+'-v2','REVIEW-'+stamp+'-v3'].includes(id)) {
      e.preventDefault()
      switchPage(kind === 'editor' ? 'edit' : 'verify', url.hash.slice(1))
    } else if (link.getAttribute('href') === '/') {
      e.preventDefault()
      switchPage('reports')
    }
  })
}
