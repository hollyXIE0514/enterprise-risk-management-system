<template>
  <div class="app">
    <header class="topbar">
      <div class="brand">
        DerivReport · 编辑台
        <span class="task">{{ taskId }}</span>
      </div>
      <div class="state">
        <span class="lock" :class="{ on: lockOwner }">
          {{ lockOwner ? `编辑锁：${lockOwner}` : '未加锁（只读预览）' }}
        </span>
        <span class="save" :class="saveState">{{ saveText }}</span>
      </div>
      <div class="actions">
        <button v-if="!taskMode" class="topbar-link" title="回到审核台并对准该任务" @click="goReview">
          ← 审核台
        </button>
        <a v-if="!taskMode" class="topbar-link" :href="`/verify/${taskId}`">核查中心</a>
        <span v-if="principalName" class="who">当前用户：{{ principalName }}</span>
        <a v-else class="topbar-link" :href="loginHref">登录后编辑</a>
        <button v-if="!lockOwner && principalName" class="primary" @click="acquire">申请编辑</button>
        <button v-else-if="lockOwner === principalName" @click="release">释放</button>
        <button :disabled="!canEdit" class="primary" @click="saveNow(true)">保存</button>
        <button :disabled="previewState === 'rendering'" @click="previewNow">
          {{ previewState === 'rendering' ? '预览生成中…' : '印刷预览' }}
        </button>
        <button :disabled="!canDownload" :title="downloadHint" @click="downloadNow">下载 PDF</button>
        <button :disabled="!canEdit" @click="toggleHistory">撤回…</button>
        <button @click="load">刷新</button>
      </div>
    </header>

    <TaskProgress :task-id="taskId" />

    <div v-if="historyOpen" class="history-pop">
      <div class="hp-head">
        <span>最近自动保存（恢复后需点「保存」生效）</span>
        <button class="hp-close" @click="historyOpen = false">×</button>
      </div>
      <p v-if="historyLoading" class="hp-empty">加载中…</p>
      <ul v-else-if="historyItems.length" class="hp-list">
        <li v-for="h in historyItems" :key="h.revision" @click="restoreSnapshot(h.revision)">
          <span class="hp-time">{{ formatTime(h.at) }}</span>
          <span class="hp-rev">{{ h.revision.slice(0, 8) }}</span>
          <span class="hp-actor">{{ h.actor || '—' }}</span>
        </li>
      </ul>
      <p v-else class="hp-empty">暂无自动保存记录</p>
    </div>

    <Toolbar
      :editor="activeEditor"
      @insert-value="openPicker('value')"
      @insert-ref="openPicker('ref')"
      @toggle-quote="toggleQuote"
    />

    <main class="split">
      <section ref="docEl" class="doc">
        <p v-if="message" class="banner" :class="messageType">{{ message }}</p>
        <p v-if="loading" class="banner info">加载中…</p>

        <!-- v9.1-D：封面 / 目录（只读，不参与保存） -->
        <div v-if="!loading" class="cover">
          <p class="cover-kicker">DERIVATIVE RISK MANAGEMENT REPORT</p>
          <h1 class="cover-title">衍生品风险管理方案报告</h1>
          <p class="cover-sub">任务 {{ taskId }}</p>
          <p class="cover-meta">本页为只读展示，编辑内容从第 1 章开始</p>
        </div>

        <nav v-if="!loading && specChapters.length" class="toc">
          <h2>目录</h2>
          <ol>
            <li v-for="ch in specChapters" :key="ch.id">
              <a :href="'#ch-' + ch.id">{{ ch.label }} {{ ch.title }}</a>
              <ul>
                <li v-for="s in ch.sections" :key="s.id">
                  <a :href="'#sec-' + s.id">{{ s.label }} {{ s.title }}</a>
                </li>
              </ul>
            </li>
          </ol>
        </nav>

        <template v-for="item in renderItems" :key="item.kind + '-' + (item.id || item.block.block_id)">
          <h2 v-if="item.kind === 'section'" :id="'sec-' + item.id" class="section-head">
            <span class="sec-label">{{ item.label }}</span> {{ item.title }}
          </h2>
          <h3 v-else-if="item.kind === 'sub'" :id="'sub-' + item.id" class="sub-head">
            <span class="sub-label">{{ item.label }}</span> {{ item.title }}
          </h3>
          <h1 v-else-if="item.block.type === 'chapter'" :id="'ch-' + item.block.chapter_id" class="chapter">
            <span class="chapter-id">{{ chapterLabel(item.block.chapter_id) }}</span>
            {{ chapterTitle(item.block) }}
          </h1>

          <ParagraphEditor
            v-else-if="item.block.type === 'paragraph'"
            :id="'blk-' + item.block.block_id"
            :block="item.block"
            :readonly="!canEdit"
            :page="pageOf(item.block)"
            @activate="activate"
            @update="(segs) => updateParagraph(item.block, segs)"
            @jump="jump"
          />

          <TableEditor
            v-else-if="item.block.type === 'table'"
            :id="'blk-' + item.block.block_id"
            :block="item.block"
            :readonly="!canEdit"
            :numbering="numbering"
            @update="(next) => updateBlock(item.block.block_id, next)"
          />

          <figure v-else-if="item.block.type === 'figure'" :id="'blk-' + item.block.block_id" class="fig">
            <img :src="assetUrl(item.block.src)" :alt="item.block.figure_caption" />
            <figcaption>{{ item.block.number }} {{ item.block.figure_caption }}</figcaption>
          </figure>
        </template>
      </section>

      <aside class="side">
        <div class="side-tabs">
          <button :class="{ on: side === 'preview' }" @click="side = 'preview'">印刷预览</button>
          <button :class="{ on: side === 'guard' }" @click="side = 'guard'">守卫</button>
          <a
            v-if="previewRevision"
            class="pdf-open"
            :href="api.pdf(previewRevision)"
            target="_blank"
            rel="noopener"
            >在新窗口打开 PDF</a
          >
        </div>

        <p v-if="dirty && previewRevision" class="preview-stale">
          左侧有未保存修改：右侧显示的是上次保存版本；保存后会自动更新。
        </p>
        <div v-if="side === 'preview' && !previewRevision" class="preview-empty">
          <p v-if="previewError" class="preview-err">{{ previewError }}</p>
          <p v-if="previewState === 'saving'" class="preview-busy">
            正在保存（等待 worker 完成守卫与重排）… {{ saveWait }} 秒
            <span v-if="saveWait > 20" class="muted">（旧版 worker 会重排整篇，较慢；建议重启 worker）</span>
          </p>
          <p v-else-if="previewState === 'rendering'" class="preview-busy">正在按已保存版本排版预览…</p>
          <template v-if="previewState === 'stale'">
            <p><strong>预览已过期</strong>：它对应的不是你当前已保存的版本，已隐藏。</p>
            <p>点击顶部「印刷预览」会先保存、再按已保存版本重新渲染。</p>
          </template>
          <template v-else>
            <p>尚未生成印刷预览。</p>
            <p>编辑内容后点击顶部「印刷预览」，系统会先保存再按已保存版本排版。</p>
            <p class="muted">预览不会改变已保存版本，也不会自动下载。</p>
          </template>
        </div>
        <iframe v-show="side === 'preview' && previewSrc" class="pdf" :src="previewSrc" title="印刷预览" />

        <GuardPanel v-show="side === 'guard'" :report="report" :task-id="taskId" @focus-block="focusBlock" />
      </aside>
    </main>

    <InsertPicker
      v-if="picker"
      :values="catalog.values"
      :refs="catalog.refs"
      @close="picker = null"
      @pick-value="insertValue"
      @pick-ref="insertRef"
    />
  </div>
</template>

<script setup>
import { switchPage, taskMode } from '../shared/workbench'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch, watchEffect } from 'vue'
import { api, taskId } from './api'
import { getReportSpec } from '../api'
import { authHeaders, getPrincipal } from '../shared/auth'
import GuardPanel from './GuardPanel.vue'
import InsertPicker from './InsertPicker.vue'
import ParagraphEditor from './ParagraphEditor.vue'
import TableEditor from './TableEditor.vue'
import Toolbar from './Toolbar.vue'
import TaskProgress from '../shared/TaskProgress.vue'

const draft = ref(null)
const blocks = ref([])
const numbering = ref({})
const pageMap = ref({})
const revision = ref('')
const editRound = ref(0)
const lockOwner = ref(null)
const report = ref(null)
const catalog = ref({ values: [], refs: [] })

const principal = getPrincipal()
const principalName = principal?.name || ''
const name = ref(principalName)
const loginHref = `/login?next=${encodeURIComponent(
  window.location.pathname + window.location.search + window.location.hash,
)}`
const activeEditor = shallowRef(null)
const activeBlock = ref(null)

const picker = ref(null)
const side = ref('preview')
const previewPage = ref(1)

const saveState = ref('idle')
const dirty = ref(false)
const saveWait = ref(0)
const message = ref('')
const messageType = ref('info')
const loading = ref(true)

// v9-P1：保存 / 预览 / 自动保存 三个版本
const previewRevision = ref('')
const previewAt = ref('')
const autosaveRevision = ref('')
const previewState = ref('idle')
const previewError = ref('')

const historyOpen = ref(false)
const historyItems = ref([])
const historyLoading = ref(false)

// v9.1-D：章节结构（用于封面/目录/二三级标题，只读）
const specChapters = ref([])
const sectionMap = computed(() => {
  const map = new Map()
  for (const ch of specChapters.value) for (const s of ch.sections || []) map.set(s.id, s)
  return map
})
const subMap = computed(() => {
  const map = new Map()
  for (const ch of specChapters.value)
    for (const s of ch.sections || []) for (const sub of s.subs || []) map.set(sub.id, sub)
  return map
})

let heartbeat = null
let debounce = null
let resumeTimer = null
let suspend = false
let lastSavedPayload = ''

function suspendWatch(ms = 500) {
  suspend = true
  clearTimeout(resumeTimer)
  resumeTimer = setTimeout(() => {
    suspend = false
  }, ms)
}

const canEdit = computed(() => Boolean(lockOwner.value) && lockOwner.value === name.value)
const saveText = computed(() => {
  if (saveState.value === 'pending') {
    return saveWait.value ? `未保存（保存中… ${saveWait.value}s）` : '未保存（保存中…）'
  }
  if (saveState.value === 'saved') return '已保存'
  if (saveState.value === 'autosaved') return '已自动保存（未提交）'
  if (saveState.value === 'error') return '保存失败'
  if (saveState.value === 'conflict') return '保存超时'
  return dirty.value ? '未保存' : '未修改'
})
const canDownload = computed(
  () => Boolean(previewRevision.value) && previewRevision.value === revision.value && !dirty.value,
)
const downloadHint = computed(() => {
  if (!previewRevision.value) return '先点「印刷预览」（会先保存再渲染）'
  if (dirty.value) return '有未保存修改，请先保存并重新预览'
  if (previewRevision.value !== revision.value) return '预览落后于最新保存，请重新预览'
  return '下载草稿 PDF'
})
const previewSrc = computed(() => {
  if (!previewRevision.value) return ''
  const t = previewAt.value ? `&t=${encodeURIComponent(previewAt.value)}` : ''
  return `${api.pdf(previewRevision.value)}${t}#page=${previewPage.value}&zoom=page-width`
})

// v9.1-D：把 blocks 展开成"标题 + 正文块"的渲染序列（标题只读、不参与保存）
const renderItems = computed(() => {
  const items = []
  let lastSection = null
  let lastSub = null
  for (const block of blocks.value) {
    if (block.type === 'chapter') {
      lastSection = null
      lastSub = null
      items.push({ kind: 'block', block })
      continue
    }
    if (block.section_id && block.section_id !== lastSection) {
      const info = sectionMap.value.get(block.section_id)
      items.push({
        kind: 'section',
        id: block.section_id,
        label: info?.label || '',
        title: info?.title || '',
      })
      lastSection = block.section_id
      lastSub = null
    }
    if (block.sub_id && block.sub_id !== lastSub) {
      const info = subMap.value.get(block.sub_id)
      items.push({
        kind: 'sub',
        id: block.sub_id,
        label: info?.label || '',
        title: info?.title || '',
      })
      lastSub = block.sub_id
    }
    items.push({ kind: 'block', block })
  }
  return items
})

function blockKey(block) {
  // D9：保存后会整块回灌，用 revision 触发重挂载；autosave 不改 revision，不影响输入
  return `${block.block_id}-${revision.value}`
}

function chapterLabel(chapterId) {
  const num = parseInt(String(chapterId || '').replace(/\D/g, ''), 10)
  return Number.isFinite(num) ? `第${num}章` : chapterId
}

function chapterTitle(block) {  return (block.segments || []).map((s) => s.v || '').join('')
}

function pageOf(block) {
  return pageMap.value[block.block_id] || null
}

function assetUrl(src) {
  const name = (src || '').split('/').pop()
  return `/api/tasks/${taskId}/assets/${encodeURIComponent(name)}`
}

let labelMap = new Map()

function applyLabels(list) {
  for (const block of list) {
    const groups = [block.segments || []]
    for (const row of block.rows || []) groups.push(...Object.values(row.cells || {}))
    for (const segs of groups) {
      for (const seg of segs) {
        if (seg.t === 'value' && !seg.label) {
          seg.label = labelMap.get(`${seg.ns || 'mr'}:${seg.ref}:${seg.field || ''}`) || ''
        }
      }
    }
  }
  return list
}

function toast(text, type = 'info') {
  message.value = text
  messageType.value = type
}

async function load() {
  loading.value = true
  try {
    const d = await api.draft()
    if (!d.doc_model) {
      toast('任务还没有可编辑草稿，请先完成生成', 'error')
      return
    }
    suspend = true
    draft.value = d
    blocks.value = applyLabels(JSON.parse(JSON.stringify(d.doc_model.blocks)))
    // Simulation chapters differ from the general report specification.
    if (d.doc_model.report_type?.startsWith('SYNTHETIC_') || taskId.startsWith('REVIEW-')
        || d.doc_model.report_edition === 'lite') {
      specChapters.value = blocks.value.filter(b => b.type === 'chapter').map(b => ({
        id: b.chapter_id, label: chapterLabel(b.chapter_id), title: chapterTitle(b), sections: [],
      }))
    }
    numbering.value = d.doc_model.numbering || {}
    pageMap.value = d.page_map || {}
    revision.value = d.revision || ''
    editRound.value = d.edit_round || 0
    lockOwner.value = d.lock_owner || null
    report.value = d.edit_report || null
    previewRevision.value = d.preview_revision || ''
    previewAt.value = d.preview_at || ''
    autosaveRevision.value = d.autosave_revision || ''
    if (previewRevision.value && previewRevision.value !== revision.value) {
      // 旧预览与已保存版本不一致：不展示，提示重新预览（v9.1-B）
      previewRevision.value = ''
      previewAt.value = ''
      previewState.value = 'stale'
    } else {
      previewState.value = previewRevision.value ? 'ready' : 'idle'
    }
    lastSavedPayload = JSON.stringify(blocks.value)
    dirty.value = false
    suspendWatch(600)
    saveState.value = 'idle'
  } catch (err) {
    toast(`加载失败：${err.message}`, 'error')
  } finally {
    loading.value = false
  }
}

async function acquire() {
  if (!principalName) {
    window.location.href = loginHref
    return
  }
  try {
    const res = await api.lock(principalName)
    lockOwner.value = (res && res.owner) || principalName
    startHeartbeat()
    toast('已获得编辑锁，可以开始修改', 'ok')
  } catch (err) {
    toast(`申请失败：${err.message}`, 'error')
  }
}

async function release() {
  try {
    await api.unlock(name.value)
  } catch (err) {
    /* 释放失败不阻断 */
  }
  lockOwner.value = null
  stopHeartbeat()
}

function startHeartbeat() {
  stopHeartbeat()
  heartbeat = setInterval(() => {
    if (canEdit.value) api.lock(name.value).catch(() => {})
  }, 5 * 60 * 1000)
}

function stopHeartbeat() {
  if (heartbeat) clearInterval(heartbeat)
  heartbeat = null
}

function updateParagraph(block, segments) {
  block.segments = segments
}

function updateBlock(blockId, next) {
  const index = blocks.value.findIndex((b) => b.block_id === blockId)
  if (index >= 0) blocks.value[index] = next
}

function activate(editor) {
  activeEditor.value = editor
  const id = editor?.view?.dom?.id
  activeBlock.value = blocks.value.find((b) => `blk-${b.block_id}` === id) || null
}

function toggleQuote() {
  const block = activeBlock.value
  if (!block || block.type !== 'paragraph' || !canEdit.value) return
  block.role = block.role === 'quote' ? 'body' : 'quote'
}

function openPicker(kind) {
  if (!canEdit.value) return toast('先申请编辑锁', 'error')
  if (!activeEditor.value) return toast('先点击一个段落', 'error')
  picker.value = kind
}

function insertValue(item) {
  picker.value = null
  activeEditor.value
    ?.chain()
    .focus()
    .insertContent({ type: 'valueChip', attrs: { ns: item.ns, ref: item.ref, field: item.field, fmt: 'full', label: item.label } })
    .run()
}

function insertRef(item) {
  picker.value = null
  activeEditor.value
    ?.chain()
    .focus()
    .insertContent({ type: 'refNode', attrs: { kind: item.kind, target: item.target, label: item.label } })
    .run()
}

function jump(page) {
  previewPage.value = page
  side.value = 'preview'
}

function focusBlock(blockId) {
  const el = document.getElementById(`blk-${blockId}`)
  if (!el) return
  el.scrollIntoView({ behavior: 'smooth', block: 'center' })
  el.classList.add('flash')
  setTimeout(() => el.classList.remove('flash'), 1200)
}

let saving = false
let pendingSave = false

async function saveNow(autoRender = false) {
  if (!canEdit.value) return false
  if (saving) {
    // 保存中又触发：记一笔，等本轮结束用最新 revision 再存，避免旧 base 撞 E00
    pendingSave = true
    return false
  }
  applyPendingEdit()
  const payload = JSON.stringify(blocks.value)
  if (payload === lastSavedPayload) {
    saveState.value = 'saved'
    dirty.value = false
    if (autoRender) await renderPreview()
    return true
  }
  saving = true
  saveState.value = 'pending'
  let ok = false
  try {
    await api.save({ owner: name.value, base_revision: revision.value, blocks: blocks.value })
    ok = await waitForResult(editRound.value)
    if (ok && autoRender) await renderPreview()
  } catch (err) {
    saveState.value = 'error'
    toast(`保存失败：${err.message}`, 'error')
  } finally {
    saving = false
    if (pendingSave) {
      pendingSave = false
      saveNow()
    }
  }
  return ok
}

async function waitForResult(prevRound) {
  // 完成信号用 edit_round 递增；旧版 worker 每次保存会重排 PDF，给足 180 秒
  saveWait.value = 0
  for (let i = 0; i < 180; i += 1) {
    await new Promise((r) => setTimeout(r, 1000))
    saveWait.value = i + 1
    if (i === 15) {
      toast('worker 响应较慢：如果你还没重启 worker，旧版本会在每次保存时重排整篇 PDF', 'error')
    }
    const d = await api.draft()
    if (d.status === 'EDIT_FAILED') {
      saveState.value = 'error'
      previewError.value = '保存失败：编辑载荷丢失，请再点一次「保存」。'
      toast(previewError.value, 'error')
      return false
    }
    if (d.status === 'EDIT_REJECTED') {
      report.value = (await api.guard()).edit_report
      saveState.value = 'error'
      toast('编辑被守卫拦截：请看右侧"守卫"面板；修改后可直接再次保存', 'error')
      side.value = 'guard'
      // 关键：被拒后服务端版本已前进，必须同步 revision，否则后续保存永远 E00
      try {
        const fresh = await api.draft()
        revision.value = fresh.revision || revision.value
        editRound.value = fresh.edit_round ?? editRound.value
      } catch (err) {
        /* 同步失败时保持原状，用户可手动刷新 */
      }
      return false
    }
    if (d.edit_round > prevRound) {
      // D9：显式保存成功后整块回灌服务端版本，保证"左编辑区 = 已保存版本"
      suspend = true
      revision.value = d.revision || revision.value
      editRound.value = d.edit_round || prevRound
      pageMap.value = d.page_map || pageMap.value
      blocks.value = applyLabels(JSON.parse(JSON.stringify(d.doc_model.blocks)))
      numbering.value = d.doc_model.numbering || {}
      report.value = d.edit_report || null
      lastSavedPayload = JSON.stringify(blocks.value)
      dirty.value = false
      suspendWatch(800)
      saveState.value = 'saved'
      toast('已保存并重排', 'ok')
      return true
    }
  }
  saveState.value = 'conflict'
  toast('保存超时（180 秒）：请确认 worker 已重启；旧版 worker 每次保存都会重排，较慢', 'error')
  previewError.value = '保存超时，预览未生成。请确认 worker 已重启后重试。'
  return false
}

function applyPendingEdit() {
  /* 占位：Tiptap onUpdate 已实时写回 blocks */
}

/** 只同步服务端重排后的编号/表格 id，不替换正文内容（v9-P2）。 */
function syncServerMeta(serverBlocks) {
  const byId = new Map((serverBlocks || []).map((b) => [b.block_id, b]))
  for (const block of blocks.value) {
    const s = byId.get(block.block_id)
    if (!s) continue
    if (s.number !== undefined && block.number !== s.number) block.number = s.number
    if (s.table_id !== undefined && block.table_id !== s.table_id) block.table_id = s.table_id
    if (s.figure_caption !== undefined && block.figure_caption !== s.figure_caption) {
      block.figure_caption = s.figure_caption
    }
  }
}

let lastAutosavedPayload = ''

/** 自动保存：只写快照，不触发图/排版/PDF（v9-P1）。 */
async function autosaveNow() {
  if (!canEdit.value) return
  const payload = JSON.stringify(blocks.value)
  // 内容回到已保存版本：视为"已保存"，不能停在"保存中"
  if (payload === lastSavedPayload) {
    dirty.value = false
    saveState.value = 'saved'
    return
  }
  if (payload === lastAutosavedPayload) {
    saveState.value = 'autosaved'
    return
  }
  try {
    const d = await api.autosave({ blocks: blocks.value })
    lastAutosavedPayload = payload
    autosaveRevision.value = d.autosave_revision || ''
    saveState.value = 'autosaved'
  } catch (err) {
    saveState.value = 'error'
  }
}

/** 只做排版：把当前已保存版本渲染成预览 PDF。 */
async function renderPreview() {
  previewState.value = 'rendering'
  try {
    const d = await api.preview()
    previewRevision.value = d.preview_revision || ''
    previewAt.value = d.preview_at || ''
    previewState.value = 'ready'
    side.value = 'preview'
    toast('预览已更新（与已保存版本一致）', 'ok')
    return true
  } catch (err) {
    previewState.value = 'error'
    previewError.value = `预览生成失败：${err.message}`
    toast(`预览失败：${err.message}`, 'error')
    return false
  }
}

/** 印刷预览（D8）：有修改先保存（守卫+重排），成功后再同步渲染。 */
async function previewNow() {
  previewError.value = ''
  if (dirty.value) {
    if (!canEdit.value) {
      previewError.value = '有未保存修改，但当前是只读模式：请先「申请编辑」再保存预览。'
      toast(previewError.value, 'error')
      return
    }
    previewState.value = 'saving'
    const ok = await saveNow()
    if (!ok) {
      previewState.value = 'error'
      if (!previewError.value) previewError.value = '保存未完成，预览未生成（见上方保存状态/守卫面板）。'
      return
    }
  }
  await renderPreview()
}

async function downloadNow() {
  if (!canDownload.value) {
    toast(downloadHint.value, 'error')
    return
  }
  // 用 fetch 带上 token：服务端审计能记录真实下载人（v9-P4）
  try {
    const res = await fetch(api.downloadPdf(), { headers: authHeaders() })
    if (!res.ok) {
      const text = await res.text()
      throw new Error(text.slice(0, 200))
    }
    const blob = await res.blob()
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = `${taskId}-draft.pdf`
    document.body.appendChild(link)
    link.click()
    link.remove()
    URL.revokeObjectURL(url)
  } catch (err) {
    toast(`下载失败：${err.message}`, 'error')
  }
}

async function toggleHistory() {
  historyOpen.value = !historyOpen.value
  if (!historyOpen.value) return
  historyLoading.value = true
  try {
    const d = await api.history()
    historyItems.value = d.snapshots || []
  } catch (err) {
    toast(`加载历史失败：${err.message}`, 'error')
  } finally {
    historyLoading.value = false
  }
}

async function restoreSnapshot(revisionId) {
  try {
    const snap = await api.historyItem(revisionId)
    suspend = true
    blocks.value = applyLabels(JSON.parse(JSON.stringify(snap.blocks || [])))
    lastSavedPayload = ''
    suspendWatch(400)
    saveState.value = 'pending'
    historyOpen.value = false
    toast('已恢复该快照，确认后点「保存」生效', 'ok')
  } catch (err) {
    toast(`恢复失败：${err.message}`, 'error')
  }
}

function formatTime(iso) {
  if (!iso) return '—'
  try {
    return new Date(iso).toLocaleString('zh-CN', { hour12: false })
  } catch (err) {
    return iso
  }
}

/** 回到审核台（自动选中当前任务）；有未保存修改时先确认（v9.2）。 */
function goReview() {
  if (switchPage('review')) return
  if (dirty.value) {
    const ok = window.confirm('有未保存的修改（尚未点「保存」）。未保存内容不会应用到报告，确定返回审核台？')
    if (!ok) return
  }
  window.location.href = `/?task=${encodeURIComponent(taskId)}`
}

watch(
  blocks,
  () => {
    if (suspend || !canEdit.value) return
    const payload = JSON.stringify(blocks.value)
    if (payload === lastSavedPayload) {
      dirty.value = false
      saveState.value = 'saved'
      return
    }
    dirty.value = true
    saveState.value = 'pending'
    clearTimeout(debounce)
    debounce = setTimeout(autosaveNow, 700)
  },
  { deep: true },
)

// 调试/自动化测试钩子：暴露当前编辑态与块内容
watchEffect(() => {
  if (typeof window !== 'undefined') {
    window.__dr = {
      revision: revision.value,
      save: saveState.value,
      editable: canEdit.value,
      blocks: blocks.value,
      saveNow,
    }
  }
})

onMounted(async () => {
  try {
    specChapters.value = (await getReportSpec()).chapters || []
  } catch (err) {
    specChapters.value = []
  }
  try {
    catalog.value = await api.catalog()
    labelMap = new Map(
      catalog.value.values.map((v) => [`${v.ns}:${v.ref}:${v.field || ''}`, v.label]),
    )
  } catch (err) {
    /* 目录失败不影响编辑，只是 chip 无展示值 */
  }
  await load()
  if (lockOwner.value === name.value) startHeartbeat()
  focusFromHash()
  window.addEventListener('hashchange', focusFromHash)
  window.addEventListener('keydown', onShortcut)
  window.addEventListener('beforeunload', () => {
    if (canEdit.value) navigator.sendBeacon?.(`/api/tasks/${taskId}/lock?owner=${encodeURIComponent(name.value)}`)
  })
})

function focusFromHash() {
  const hash = window.location.hash
  if (!hash.startsWith('#blk-')) return
  const target = document.getElementById(hash.slice(1))
  if (!target) return
  target.scrollIntoView({ behavior: 'smooth', block: 'center' })
  target.classList.add('focus-flash')
  setTimeout(() => target.classList.remove('focus-flash'), 2500)
}

onBeforeUnmount(() => {
  stopHeartbeat()
  clearTimeout(debounce)
  window.removeEventListener('hashchange', focusFromHash)
  window.removeEventListener('keydown', onShortcut)
})

// v9-P4：编辑台快捷键
function onShortcut(event) {
  if (!(event.ctrlKey || event.metaKey)) return
  const key = (event.key || '').toLowerCase()
  if (!event.shiftKey && key === 's') {
    event.preventDefault()
    saveNow()
  } else if (event.shiftKey && key === 'p') {
    event.preventDefault()
    previewNow()
  } else if (event.shiftKey && key === 'd') {
    event.preventDefault()
    downloadNow()
  }
}
</script>
