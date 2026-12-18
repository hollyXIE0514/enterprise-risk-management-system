<template>
  <div class="panel">
    <div class="list-head">
      <h2>任务列表</h2>
      <span class="count">{{ visible.length }}</span>
    </div>
    <input v-model="q" class="search" placeholder="搜索任务 ID…" />
    <div class="filters">
      <button
        v-for="f in FILTERS"
        :key="f.key"
        class="filter"
        :class="{ on: filter === f.key }"
        @click="filter = f.key"
      >
        {{ f.label }}
      </button>
    </div>
    <div v-if="!visible.length" class="empty">（无匹配任务）</div>
    <ul v-else class="task-list">
      <li
        v-for="t in visible"
        :key="t.task_id"
        :class="{ active: t.task_id === activeId }"
        @click="$emit('select', t.task_id)"
      >
        <span class="id" :title="t.task_id">{{ t.task_id }}</span>
        <span class="meta">
          <span v-if="t.report_version" class="ver">v{{ t.report_version }}</span>
          <span v-if="t.edit_round" class="round">第{{ t.edit_round }}轮</span>
        </span>
        <span class="badge" :class="badgeClass(t.status)">{{ statusLabel(t.status) }}</span>
      </li>
    </ul>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({ tasks: Array, activeId: String })
defineEmits(['select'])

const STATUS = {
  QUEUED: '排队中',
  RUNNING: '生成中',
  PUBLISHING: '发布中',
  REPORT_READY: '草稿待审',
  FINAL: '已出正式版',
  REVALIDATE: '需重新核验',
  REGENERATING: '重新生成中',
  EDIT_QUEUED: '保存中',
  EDIT_REJECTED: '保存被拦',
  PUBLISH_BLOCKED: '发布被阻断',
  REVOKED: '已撤销',
  SYSTEM_ERROR: '生成失败',
  VALIDATION_FAILED: '校验失败',
  CONTRACT_VIOLATION: '契约不通过',
}

const GROUPS = {
  running: ['QUEUED', 'RUNNING', 'REGENERATING', 'PUBLISHING', 'EDIT_QUEUED'],
  review: ['REPORT_READY', 'EDIT_REJECTED', 'PUBLISH_BLOCKED'],
  done: ['FINAL', 'REVOKED'],
  error: ['SYSTEM_ERROR', 'VALIDATION_FAILED', 'CONTRACT_VIOLATION'],
}

const FILTERS = [
  { key: 'all', label: '全部' },
  { key: 'running', label: '进行中' },
  { key: 'review', label: '待审核' },
  { key: 'done', label: '已完成' },
  { key: 'error', label: '失败' },
]

const q = ref('')
const filter = ref('all')

const visible = computed(() => {
  const key = q.value.trim().toLowerCase()
  return (props.tasks || []).filter((t) => {
    if (key && !String(t.task_id).toLowerCase().includes(key)) return false
    if (filter.value === 'all') return true
    return (GROUPS[filter.value] || []).includes(t.status)
  })
})

function statusLabel(s) {
  return STATUS[s] || s || '未知'
}

function badgeClass(s) {
  if (GROUPS.error.includes(s)) return 'bad'
  if (GROUPS.review.includes(s)) return 'warn'
  if (GROUPS.done.includes(s)) return 'ok'
  return 'run'
}
</script>

<style scoped>
.panel {
  margin-bottom: 1rem;
}
.list-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  border-bottom: 1px solid var(--line);
  padding-bottom: 0.4rem;
  margin-bottom: 0.5rem;
}
h2 {
  font-size: 0.95rem;
  color: var(--ink);
  margin: 0;
}
.count {
  font-size: 0.72rem;
  color: var(--muted);
}
.search {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 0.35rem 0.5rem;
  font-size: 0.78rem;
  margin-bottom: 0.45rem;
}
.search:focus {
  outline: none;
  border-color: var(--accent);
}
.filters {
  display: flex;
  gap: 0.3rem;
  flex-wrap: wrap;
  margin-bottom: 0.45rem;
}
.filter {
  border: 1px solid var(--line);
  background: #fff;
  color: var(--muted);
  border-radius: 999px;
  padding: 0.15rem 0.5rem;
  font-size: 0.7rem;
  cursor: pointer;
}
.filter.on {
  border-color: var(--accent);
  color: var(--accent);
  background: #ebf8ff;
}
.empty {
  color: var(--muted);
  font-size: 0.8rem;
  padding: 0.6rem 0;
}
.task-list {
  list-style: none;
  margin: 0;
  padding: 0;
}
.task-list li {
  display: flex;
  align-items: center;
  gap: 0.4rem;
  padding: 0.5rem 0.45rem;
  border-radius: 6px;
  cursor: pointer;
  font-size: 0.8rem;
}
.task-list li:hover {
  background: #f7fafc;
}
.task-list li.active {
  background: #ebf8ff;
}
.id {
  flex: 1;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.meta {
  display: flex;
  gap: 0.3rem;
  color: var(--muted);
  font-size: 0.68rem;
}
.badge {
  font-size: 0.68rem;
  padding: 0.1rem 0.4rem;
  border-radius: 999px;
  white-space: nowrap;
}
.badge.run {
  background: #ebf8ff;
  color: #2b6cb0;
}
.badge.warn {
  background: #fefcbf;
  color: #975a16;
}
.badge.ok {
  background: #c6f6d5;
  color: #22543d;
}
.badge.bad {
  background: #fed7d7;
  color: #822727;
}
</style>
