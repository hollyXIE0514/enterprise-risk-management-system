<template>
  <div class="layout">
    <header class="topbar">
      <div class="brand">
        <span class="logo">DR</span>
        <div class="brand-text">
          <h1>DerivReport</h1>
          <p>衍生品风险管理报告审核台</p>
        </div>
      </div>
      <div class="toolbar">
        <span v-if="currentId" class="current">当前：{{ currentId }}</span>
        <button class="btn ghost" @click="refreshAll" :disabled="loading">
          {{ loading ? '刷新中…' : '刷新' }}
        </button>
      </div>
    </header>

    <TaskProgress v-if="currentId" :task-id="currentId" />

    <main class="body" :class="{ 'no-sidebar': sidebarCollapsed || taskMode }">
      <button
        v-if="!taskMode" class="sidebar-toggle"
        :title="sidebarCollapsed ? '展开提交任务栏' : '收起提交任务栏'"
        :aria-label="sidebarCollapsed ? '展开提交任务栏' : '收起提交任务栏'"
        :aria-expanded="!sidebarCollapsed"
        @click="toggleSidebar"
      >
        {{ sidebarCollapsed ? '⟩' : '⟨' }}
      </button>
      <aside v-show="!sidebarCollapsed && !taskMode" class="sidebar">
        <TaskForm :loading="submitting" @submit="onSubmit" />
        <TaskList :tasks="tasks" :active-id="currentId" @select="onSelect" />
      </aside>
      <section class="content">
        <ReportPreview
          :task="currentTask"
          :html="reportHtml"
          :loading="reportLoading"
          :reviewing="reviewing"
          :regenerating="regenerating"
          :chapters="reviewChapters"
          :reviews="reviews"
          :versions="versions"
          :verification="verification"
          @refresh="loadReport"
          @review="onReview"
          @retry="onRetry"
        />
      </section>
    </main>
  </div>
</template>

<script setup>
import { taskMode } from './shared/workbench'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getChapters, getReviews, getVersions, getVerification, submitTask, listTasks, getTask, getReport, review, retryTask } from './api'
import TaskForm from './components/TaskForm.vue'
import TaskList from './components/TaskList.vue'
import ReportPreview from './components/ReportPreview.vue'
import TaskProgress from './shared/TaskProgress.vue'

const tasks = ref([])
const chapters = ref([])
const reviews = ref([])
const versions = ref([])
const verification = ref(null)
const currentId = ref('')
// v9-P4：列表自动刷新计时器
let timer = null
// v9-P3：侧栏可折叠（记忆上次状态）
const sidebarCollapsed = ref(localStorage.getItem('dr-sidebar-collapsed') === '1')

function toggleSidebar() {
  sidebarCollapsed.value = !sidebarCollapsed.value
  localStorage.setItem('dr-sidebar-collapsed', sidebarCollapsed.value ? '1' : '0')
}
const currentTask = ref(null)
const reviewChapters = computed(() => {
  const doc = currentTask.value?.doc_model
  if (!doc?.blocks || !currentTask.value?.archive_stamp) return chapters.value
  return doc.blocks.filter(block => block.type === 'chapter').map(block => ({
    id: block.chapter_id, title: block.segments.map(segment => segment.v || '').join(''),
  }))
})
const reportHtml = ref('')
const submitting = ref(false)
const reportLoading = ref(false)
const reviewing = ref(false)
const regenerating = ref(false)
const loading = ref(false)

async function refreshTasks() {
  tasks.value = (await listTasks()).tasks || []
}

async function refreshAll() {
  loading.value = true
  try {
    await refreshTasks()
    if (currentId.value) await Promise.all([loadTask(), loadReport(), loadReviews(), loadVersions(), loadVerification()])
  } finally {
    loading.value = false
  }
}

async function loadTask() {
  if (!currentId.value) {
    currentTask.value = null
    return
  }
  try {
    currentTask.value = await getTask(currentId.value)
    chapters.value = (await getChapters(currentTask.value?.report_edition || 'detailed')).chapters || []
  } catch {
    currentTask.value = null
  }
}

async function loadReport() {
  if (!currentId.value) {
    reportHtml.value = ''
    return
  }
  reportLoading.value = true
  try {
    reportHtml.value = await getReport(currentId.value)
  } catch {
    reportHtml.value = ''
  } finally {
    reportLoading.value = false
  }
}

async function loadReviews() {
  if (!currentId.value) {
    reviews.value = []
    return
  }
  try {
    reviews.value = (await getReviews(currentId.value)).reviews || []
  } catch {
    reviews.value = []
  }
}

async function loadVersions() {
  if (!currentId.value) {
    versions.value = []
    return
  }
  try {
    versions.value = (await getVersions(currentId.value)).versions || []
  } catch {
    versions.value = []
  }
}

async function loadVerification() {
  verification.value = currentId.value ? await getVerification(currentId.value) : null
}

async function onSelect(id) {
  currentId.value = id
  // 让"编辑台 → 审核台"能通过 ?task= 精准落位（v9.2）
  try {
    const url = new URL(window.location.href)
    url.searchParams.set('task', id)
    window.history.replaceState({}, '', url)
  } catch (err) {
    /* 忽略 */
  }
  await Promise.all([loadTask(), loadReport(), loadReviews(), loadVersions(), loadVerification()])
}

async function onSubmit(payload) {
  submitting.value = true
  try {
    await submitTask(payload)
    currentId.value = payload.task_id
    await refreshTasks()
    await Promise.all([loadTask(), loadReport(), loadVerification()])
  } catch (e) {
    alert('提交失败：' + e.message)
  } finally {
    submitting.value = false
  }
}

async function onReview(decision, feedback = '', targets = [], reviewer = '审核员') {
  if (!currentId.value) return
  reviewing.value = true
  try {
    await review(currentId.value, decision, feedback, targets, reviewer)
    await refreshTasks()
    await loadTask()
    await loadReviews()
    await loadVersions()

    if (decision === 'reject') {
      // 驳回后进入"重新生成中"，轮询直到出新一代草稿
      regenerating.value = true
      await pollRegeneration(currentId.value)
    } else {
      await loadReport()
    }
  } catch (e) {
    alert('审核失败：' + e.message)
  } finally {
    reviewing.value = false
  }
}

async function pollRegeneration(taskId) {
  const oldLen = reportHtml.value.length
  const oldHead = reportHtml.value.slice(0, 200)
  try {
    for (let i = 0; i < 150; i++) {
      await new Promise((r) => setTimeout(r, 4000))
      if (taskId !== currentId.value) return
      try {
        const t = await getTask(taskId)
        currentTask.value = t
        if (t.status === 'REPORT_READY') {
          const html = await getReport(taskId)
          if (html.length !== oldLen || html.slice(0, 200) !== oldHead) {
            reportHtml.value = html
            await refreshTasks()
            return
          }
        }
      } catch {
        // 忽略单次失败，继续轮询
      }
    }
  } finally {
    regenerating.value = false
  }
}

async function onRetry() {
  if (!currentId.value) return
  try {
    const res = await retryTask(currentId.value)
    await refreshTasks()
    await onSelect(res.task_id)
  } catch (err) {
    alert(`重试失败：${err.message}`)
  }
}

onMounted(async () => {
  window.addEventListener('desk-refresh', refreshAll)
  try {
    chapters.value = (await getChapters()).chapters || []
  } catch {
    chapters.value = []
  }
  await refreshTasks()
  const wanted = new URLSearchParams(window.location.search).get('task')
  const fromArchive = wanted && /^REVIEW-\d{8}-\d{6}-\d{6}(?:-v[23]|-ai)?$/.test(wanted)
  if (fromArchive) sidebarCollapsed.value = true
  if (fromArchive || (wanted && tasks.value.some((t) => t.task_id === wanted))) {
    await onSelect(wanted)
  }
  // v9-P4：任务列表自动刷新（页面隐藏时暂停）
  timer = setInterval(() => {
    if (!document.hidden) refreshTasks().catch(() => {})
  }, 5000)
})

onBeforeUnmount(() => {
  window.removeEventListener('desk-refresh', refreshAll)
  if (timer) clearInterval(timer)
})
</script>

<style scoped>
.layout {
  display: flex;
  flex-direction: column;
  height: 100vh;
}

.topbar {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0.8rem 1.5rem;
  background: var(--ink);
  color: #fff;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.15);
}

.brand {
  display: flex;
  align-items: center;
  gap: 0.8rem;
}

.logo {
  width: 2.2rem;
  height: 2.2rem;
  border-radius: 8px;
  background: var(--highlight);
  color: #fff;
  display: flex;
  align-items: center;
  justify-content: center;
  font-weight: 700;
  font-size: 0.95rem;
}

.brand-text h1 {
  margin: 0;
  font-size: 1.05rem;
  letter-spacing: 0.04em;
}

.brand-text p {
  margin: 0.1rem 0 0;
  font-size: 0.75rem;
  color: #a0aec0;
}

.toolbar {
  display: flex;
  align-items: center;
  gap: 1rem;
}

.current {
  font-size: 0.8rem;
  color: #cbd5e0;
}

.btn {
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 0.4rem 0.9rem;
  font-size: 0.85rem;
  background: var(--accent);
  color: #fff;
}

.btn.ghost {
  background: transparent;
  border-color: #4a5568;
  color: #e2e8f0;
}

.btn.ghost:hover:not(:disabled) {
  background: #2d3748;
}

.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.body {
  flex: 1;
  display: flex;
  min-height: 0;
  position: relative;
}

/* v9-P3：侧栏折叠按钮 */
.sidebar-toggle {
  position: absolute;
  top: 10px;
  left: 340px;
  z-index: 20;
  width: 18px;
  height: 46px;
  padding: 0;
  border: 1px solid var(--line);
  border-left: 0;
  border-radius: 0 6px 6px 0;
  background: #fff;
  color: var(--muted);
  cursor: pointer;
  transition: left 0.15s ease;
}
.sidebar-toggle:hover {
  color: var(--accent);
}
.no-sidebar .sidebar-toggle {
  left: 0;
  border-left: 1px solid var(--line);
  border-radius: 0 6px 6px 0;
}

.sidebar {
  width: 340px;
  flex-shrink: 0;
  padding: 1rem;
  overflow-y: auto;
  background: #fff;
  border-right: 1px solid var(--line);
}

.content {
  flex: 1;
  min-width: 0;
  padding: 1rem 1rem 1rem 1.7rem;
  overflow: hidden;
}
</style>
