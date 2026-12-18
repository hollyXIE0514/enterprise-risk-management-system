<template>
  <div v-if="p" class="tp">
    <div class="tp-steps">
      <div v-for="s in p.steps" :key="s.key" class="tp-step" :class="s.state">
        <span class="dot"></span>
        <span class="lbl">{{ s.label }}</span>
        <span v-if="s.state === 'current'" class="sub">{{ p.percent }}%</span>
      </div>
    </div>
    <div class="tp-track">
      <div class="tp-fill" :class="{ failed: failed }" :style="{ width: p.percent + '%' }"></div>
    </div>
    <div class="tp-meta">
      <span class="tp-detail" :class="{ failed }">{{ p.detail }}</span>
      <span v-if="stalled" class="tp-warn">{{ stalledText }}</span>
      <span class="tp-spacer"></span>
      <span v-if="p.blocking" class="tp-block">阻断 {{ p.blocking }}</span>
      <span v-if="p.report_version" class="tp-ver">v{{ p.report_version }}</span>
      <span v-if="p.edit_round" class="tp-round">第 {{ p.edit_round }} 轮</span>
      <span class="tp-time">{{ p.elapsed_text }}</span>
      <span class="tp-pct">{{ p.percent }}%</span>
    </div>
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'

const props = defineProps({ taskId: { type: String, required: true } })

const p = ref(null)
const failed = computed(() => ['failed'].some((s) => p.value?.steps?.some((x) => x.state === s)))
const running = computed(() =>
  ['QUEUED', 'RUNNING', 'REGENERATING', 'PUBLISHING'].includes(p.value?.status || ''),
)
const stalled = computed(() => Boolean(p.value) && running.value && p.value.worker_alive === false)
const stalledText = computed(() =>
  p.value?.node
    ? 'worker 可能已停止，进度不会再更新'
    : '未检测到 worker，任务不会开始（请启动 worker）',
)

let timer = null
let lastTitle = ''

async function refresh() {
  if (!props.taskId) return
  try {
    const res = await fetch(`/api/tasks/${encodeURIComponent(props.taskId)}/progress`)
    if (!res.ok) return
    const next = await res.json()
    const wasRunning = running.value
    p.value = next
    if (wasRunning && next.stage?.key === 'done') notifyDone()
    if (next.stage?.key === 'done' || failed.value) {
      stop()
    }
  } catch (err) {
    /* 进度失败不打断页面 */
  }
}

function notifyDone() {
  lastTitle = document.title
  document.title = `✅ 报告已就绪 · ${lastTitle}`
  setTimeout(() => {
    if (document.title.startsWith('✅')) document.title = lastTitle
  }, 6000)
}

function schedule(ms = 2000) {
  stop()
  timer = setInterval(refresh, ms)
}

function stop() {
  if (timer) clearInterval(timer)
  timer = null
}

function onVisibility() {
  if (document.hidden) {
    stop()
  } else {
    refresh()
    if (p.value && p.value.stage?.key !== 'done' && !failed.value) schedule()
  }
}

watch(
  () => props.taskId,
  () => {
    p.value = null
    refresh()
    schedule()
  },
)

onMounted(() => {
  refresh()
  schedule()
  document.addEventListener('visibilitychange', onVisibility)
})

onBeforeUnmount(() => {
  stop()
  document.removeEventListener('visibilitychange', onVisibility)
})
</script>

<style scoped>
.tp {
  background: #fff;
  border-bottom: 1px solid #e2e8f0;
  padding: 7px 20px 8px;
  font-size: 12px;
  color: #334155;
}
.tp-steps {
  display: flex;
  align-items: center;
  gap: 6px;
}
.tp-step {
  display: flex;
  align-items: center;
  gap: 5px;
  color: #94a3b8;
}
.tp-step:not(:last-child)::after {
  content: '——';
  color: #dbe3ec;
  margin: 0 2px;
  letter-spacing: -2px;
}
.tp-step .dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #cbd5e1;
}
.tp-step.done {
  color: #0f766e;
}
.tp-step.done .dot {
  background: #14b8a6;
}
.tp-step.current {
  color: #1d4ed8;
  font-weight: 600;
}
.tp-step.current .dot {
  background: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.18);
}
.tp-step.failed {
  color: #b91c1c;
}
.tp-step.failed .dot {
  background: #dc2626;
}
.tp-step .sub {
  color: #2563eb;
}
.tp-track {
  height: 3px;
  background: #eef2f7;
  border-radius: 2px;
  margin: 5px 0 4px;
  overflow: hidden;
}
.tp-fill {
  height: 100%;
  background: linear-gradient(90deg, #38bdf8, #2563eb);
  transition: width 0.4s ease;
}
.tp-fill.failed {
  background: #dc2626;
}
.tp-meta {
  display: flex;
  align-items: center;
  gap: 10px;
  color: #64748b;
}
.tp-detail {
  color: #334155;
}
.tp-detail.failed {
  color: #b91c1c;
}
.tp-warn {
  color: #92400e;
  background: #fef3c7;
  padding: 1px 6px;
  border-radius: 4px;
}
.tp-block {
  color: #b91c1c;
  background: #fee2e2;
  padding: 1px 6px;
  border-radius: 4px;
}
.tp-spacer {
  flex: 1;
}
.tp-time,
.tp-pct,
.tp-ver,
.tp-round {
  font-variant-numeric: tabular-nums;
}
@media (max-width: 900px) {
  .tp-step .lbl {
    display: none;
  }
}
</style>
