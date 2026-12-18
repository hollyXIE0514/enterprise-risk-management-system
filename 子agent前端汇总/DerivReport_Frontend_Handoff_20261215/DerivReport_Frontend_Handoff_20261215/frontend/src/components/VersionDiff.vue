<template>
  <details v-if="versions && versions.length > 1" class="vd">
    <summary>版本对比（{{ versions.length }} 版）</summary>
    <div class="vd-controls">
      <select v-model.number="a">
        <option v-for="v in versions" :key="v.version" :value="v.version">
          v{{ v.version }}（{{ label(v) }}）
        </option>
      </select>
      <span class="vd-arrow">→</span>
      <select v-model.number="b">
        <option v-for="v in versions" :key="v.version" :value="v.version">
          v{{ v.version }}（{{ label(v) }}）
        </option>
      </select>
      <button @click="load">对比</button>
    </div>
    <pre v-if="diff.length" class="vd-diff"><template v-for="(line, i) in diff" :key="i"><span :class="lineClass(line)">{{ line }}
</span></template></pre>
    <div v-else-if="loaded" class="vd-empty">两版无文本差异</div>
  </details>
</template>

<script setup>
import { ref, watch } from 'vue'
import { getDiff } from '../api'

const props = defineProps({ taskId: String, versions: Array })

const a = ref(null)
const b = ref(null)
const diff = ref([])
const loaded = ref(false)

const LABELS = { draft: '初版草稿', regenerated: '重新生成', final: '正式版' }

function label(v) {
  return LABELS[v.label] || v.label || ''
}

function lineClass(line) {
  if (line.startsWith('+') && !line.startsWith('+++')) return 'add'
  if (line.startsWith('-') && !line.startsWith('---')) return 'del'
  if (line.startsWith('@@')) return 'hunk'
  return ''
}

async function load() {
  if (!props.taskId || a.value == null || b.value == null) return
  try {
    const r = await getDiff(props.taskId, a.value, b.value)
    diff.value = r.diff || []
  } catch {
    diff.value = []
  }
  loaded.value = true
}

// 版本列表变化时，默认对比最近两版
watch(
  () => props.versions,
  (vs) => {
    if (vs && vs.length > 1) {
      a.value = vs[vs.length - 2].version
      b.value = vs[vs.length - 1].version
    }
  },
  { immediate: true },
)
</script>

<style scoped>
.vd {
  font-size: 0.78rem;
  color: var(--muted);
  margin-bottom: 0.6rem;
}
.vd summary {
  cursor: pointer;
  color: var(--accent);
}
.vd-controls {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin: 0.45rem 0;
}
.vd-controls select {
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 0.3rem 0.4rem;
  font-size: 0.78rem;
  font-family: inherit;
  color: var(--text);
}
.vd-controls button {
  border: 1px solid var(--accent);
  background: var(--accent);
  color: #fff;
  border-radius: 6px;
  padding: 0.3rem 0.8rem;
  font-size: 0.78rem;
}
.vd-arrow {
  color: var(--muted);
}
.vd-diff {
  max-height: 22rem;
  overflow: auto;
  background: #f7fafc;
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.6rem 0.8rem;
  font-family: Consolas, monospace;
  font-size: 0.72rem;
  line-height: 1.5;
  white-space: pre-wrap;
  word-break: break-all;
}
.vd-diff .add {
  color: #22543d;
  background: #e6fffa;
}
.vd-diff .del {
  color: #9b2c2c;
  background: #fff5f5;
}
.vd-diff .hunk {
  color: var(--accent);
}
.vd-empty {
  color: var(--muted);
  padding: 0.4rem 0;
}
</style>
