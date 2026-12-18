<script setup>
import { taskMode } from '../shared/workbench'
import { computed, onMounted, onBeforeUnmount, ref } from 'vue'
import TaskProgress from '../shared/TaskProgress.vue'

const taskId = (() => {
  const m = window.location.pathname.match(/\/verify\/([^/]+)/)
  return m ? decodeURIComponent(m[1]) : ''
})()

const snapshot = ref(null)
const error = ref('')
const loading = ref(true)
const stage = ref('')

const guard = computed(() => snapshot.value?.guard || {})
const counts = computed(() => snapshot.value?.counts || {})
const anchors = computed(() => snapshot.value?.anchors || {})
const hashes = computed(() => snapshot.value?.hashes || {})
const signature = computed(() => snapshot.value?.signature || {})
const debate = computed(() => snapshot.value?.debate || {})
const findings = computed(() => guard.value.findings || [])

const blocking = computed(() => findings.value.filter((f) => f.level === 'BLOCKING'))
const warnings = computed(() => findings.value.filter((f) => f.level !== 'BLOCKING'))

async function load(which) {
  loading.value = true
  error.value = ''
  try {
    const qs = which ? `?stage=${which}` : ''
    const res = await fetch(`/api/tasks/${encodeURIComponent(taskId)}/verification${qs}`)
    if (!res.ok) {
      const body = await res.json().catch(() => ({}))
      throw new Error(body.detail || `HTTP ${res.status}`)
    }
    snapshot.value = await res.json()
  } catch (e) {
    snapshot.value = null
    error.value = String(e.message || e)
  } finally {
    loading.value = false
  }
}

const refresh = () => load(stage.value)
onMounted(() => {
  window.addEventListener('desk-refresh', refresh)
  refresh()
})
onBeforeUnmount(() => window.removeEventListener('desk-refresh', refresh))
</script>

<template>
  <div class="wrap">
    <TaskProgress :task-id="taskId" />
    <header class="head">
      <div>
        <h1>核查中心</h1>
        <p class="sub">任务 <code>{{ taskId }}</code> · 核查结果不进入报告正文，仅在此展示与留存</p>
      </div>
      <div class="actions">
        <a class="btn" :href="`/api/tasks/${taskId}/audit-package/download`">交接包 JSON</a>
        <a class="btn" :href="`/api/tasks/${taskId}/verify-sheet.pdf`">核查单 PDF</a>
        <a v-if="!taskMode" class="btn" :href="`/editor/${taskId}`">编辑台</a>
        <a v-if="!taskMode" class="btn" href="/">返回首页</a>
      </div>
    </header>

    <div v-if="loading" class="state">加载中…</div>
    <div v-else-if="error" class="state err">
      {{ error }}
    </div>

    <template v-else>
      <section class="cards">
        <div class="card" :class="guard.ok ? 'ok' : 'bad'">
          <div class="k">校验结论</div>
          <div class="v">{{ guard.ok ? '通过' : '存在阻断项' }}</div>
          <div class="m">阻断 {{ guard.blocking || 0 }} · 提示 {{ guard.warnings || 0 }}</div>
        </div>
        <div class="card">
          <div class="k">锚点可解析率</div>
          <div class="v">{{ ((anchors.rate || 0) * 100).toFixed(2) }}%</div>
          <div class="m">{{ anchors.valid || 0 }} / {{ anchors.total || 0 }}</div>
        </div>
        <div class="card">
          <div class="k">章节 / 段落</div>
          <div class="v">{{ counts.chapters || 0 }} / {{ counts.paragraphs || 0 }}</div>
          <div class="m">表 {{ counts.tables || 0 }} · 图 {{ counts.figures || 0 }}</div>
        </div>
        <div class="card">
          <div class="k">移除主张</div>
          <div class="v">{{ (snapshot.removed_claims || []).length }}</div>
          <div class="m">辩论裁决 FAIL 后移出正文</div>
        </div>
      </section>

      <section class="panel">
        <h2>哈希与签批</h2>
        <table class="kv">
          <tr><th>阶段</th><td>{{ snapshot.stage }} · v{{ snapshot.report_version }}</td></tr>
          <tr><th>内容哈希</th><td class="mono">{{ hashes.content_sha256 || '—' }}</td></tr>
          <tr><th>PDF 哈希</th><td class="mono">{{ hashes.pdf_sha256 || '—' }}</td></tr>
          <tr><th>Typst 源哈希</th><td class="mono">{{ hashes.typ_sha256 || '—' }}</td></tr>
          <tr><th>审核人</th><td>{{ signature.reviewer || '—' }}</td></tr>
          <tr><th>签批时间</th><td>{{ signature.signed_at || '—' }}</td></tr>
          <tr><th>版本六元组</th><td class="mono">{{ JSON.stringify(signature.versions || {}) }}</td></tr>
          <tr><th>语言质量</th><td>{{ (snapshot.prose?.avg_score ?? 0) }} 分 · {{ snapshot.prose?.count || 0 }} 处待改进</td></tr>
          <tr><th>Token / 成本</th>
            <td>{{ snapshot.cost?.total_tokens || 0 }} tokens · ¥{{ snapshot.cost?.estimated_cost ?? 0 }}（缓存命中 {{ snapshot.cost?.cached_calls || 0 }} / {{ snapshot.cost?.calls || 0 }} 次）</td>
          </tr>
          <tr><th>语义核验</th>
            <td>
              支持 {{ snapshot.semantic?.supported || 0 }} · 部分 {{ snapshot.semantic?.weak || 0 }} ·
              不支持 {{ snapshot.semantic?.unsupported || 0 }}
              <span v-if="snapshot.semantic?.engine === 'skipped'" class="muted">（未启用）</span>
            </td>
          </tr>
          <tr v-if="snapshot.autofixed?.length"><th>锚点自动修复</th>
            <td>{{ snapshot.autofixed.length }} 处（例：{{ snapshot.autofixed.slice(0, 2).join('；') }}）</td>
          </tr>
          <tr v-if="snapshot.release_override"><th>知情放行</th>
            <td>{{ snapshot.release_override.reviewer }} · {{ snapshot.release_override.reason }} · {{ snapshot.release_override.at }}</td>
          </tr>
          <tr><th>生成时间</th><td>{{ snapshot.created_at }}</td></tr>
        </table>
      </section>

      <section class="panel">
        <h2>校验发现（E01–E14）</h2>
        <p v-if="!findings.length" class="empty">无发现项</p>
        <table v-else class="grid">
          <thead>
            <tr><th>规则</th><th>级别</th><th>说明</th><th>定位</th></tr>
          </thead>
          <tbody>
            <tr v-for="(f, i) in findings" :key="i" :class="f.level === 'BLOCKING' ? 'bad-row' : ''">
              <td class="mono">{{ f.rule }}</td>
              <td>{{ f.level }}</td>
              <td>{{ f.message }}</td>
              <td class="mono">
                <a v-if="f.block_id" :href="`/editor/${taskId}#blk-${f.block_id}`" class="locate">定位</a>
                <span v-else>{{ f.claim_id || '—' }}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      <section class="panel">
        <h2>辩论记录</h2>
        <p class="muted">
          支持 {{ debate.summary?.support || 0 }} · 需注意 {{ debate.summary?.challenge || 0 }} ·
          不成立 {{ debate.summary?.fail || 0 }}（候选 {{ debate.summary?.candidates || 0 }}）
        </p>
        <div v-for="rec in debate.records || []" :key="rec.claim_id" class="debate-item">
          <div class="debate-head">
            <span class="mono">{{ rec.claim_id }}</span>
            <span class="tag" :class="rec.verdict.toLowerCase()">{{ rec.verdict }}</span>
            <span class="muted">{{ rec.reason }}</span>
          </div>
          <ul>
            <li v-for="(t, i) in rec.turns" :key="i">
              <span class="side">{{ t.side === 'pro' ? '正方' : '反方' }}</span>
              <span class="tag" :class="t.verdict.toLowerCase()">{{ t.verdict }}</span>
              <span v-if="t.impact" class="impact">{{ t.impact }}</span>
              <span>{{ t.point }}</span>
            </li>
          </ul>
        </div>
      </section>

      <section class="panel">
        <h2>被移除主张</h2>
        <p v-if="!(snapshot.removed_claims || []).length" class="empty">无</p>
        <ul v-else class="removed">
          <li v-for="r in snapshot.removed_claims" :key="r.claim_id">
            <span class="mono">{{ r.claim_id }}</span> — {{ r.reason }}
          </li>
        </ul>
      </section>

      <section class="panel">
        <h2>溯源（主张 → 锚点）</h2>
        <table class="grid">
          <thead><tr><th>主张</th><th>章节</th><th>类型</th><th>锚点</th></tr></thead>
          <tbody>
            <tr v-for="p in (snapshot.provenance || []).slice(0, 200)" :key="p.claim_id">
              <td class="mono">{{ p.claim_id }}</td>
              <td>{{ p.section_id }}</td>
              <td>{{ p.claim_type }}</td>
              <td class="mono small">{{ (p.refs || []).join('、') || '—' }}</td>
            </tr>
          </tbody>
        </table>
        <p class="muted">仅展示前 200 条；完整数据见接口 <code>/api/tasks/{{ taskId }}/verification</code></p>
      </section>
    </template>
  </div>
</template>
