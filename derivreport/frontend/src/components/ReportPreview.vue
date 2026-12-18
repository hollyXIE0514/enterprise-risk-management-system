<template>
  <div class="preview">
    <div class="preview-head">
      <h2>报告预览</h2>
    </div>

    <div v-if="task" class="task-meta">
      <span :title="task.status">状态：{{ displayStatus(task.status) }}</span>
      <span v-if="task.outcome" :title="task.outcome">结果：{{ displayStatus(task.outcome) }}</span>
      <span v-if="task.review_feedback" class="feedback-hint">上轮意见：{{ task.review_feedback }}</span>
      <span class="verify-link">
        <a :href="`/verify/${task.task_id}`">核查中心</a>
      </span>
      <span class="edit-link">
        <a :href="`/editor/${task.task_id}`">编辑报告</a>
      </span>
      <span v-if="task.output_paths && task.output_paths.pdf" class="pdf">
        <a :href="`/api/tasks/${task.task_id}/pdf`" target="_blank" rel="noopener">
          下载正式 PDF
        </a>
      </span>
    </div>

    <div
      v-if="verification && verification.guard && verification.guard.blocking"
      class="blocking-banner"
    >
      存在 <strong>{{ verification.guard.blocking }}</strong> 项阻断（{{ blockingRules }}）
      <a :href="`/verify/${task.task_id}`">查看并定位</a>
    </div>

    <div v-if="failed" class="failed-banner">
      <span>生成失败：{{ task.status }}{{ task.outcome ? `（${task.outcome}）` : '' }}</span>
      <button class="btn danger" @click="$emit('retry')">用相同参数重试</button>
    </div>

    <div v-if="regenerating" class="regen-banner">
      <span class="spinner"></span>
      正在根据审核意见重新生成报告，预计需数分钟，完成后自动刷新…
    </div>

    <div class="preview-body">
      <aside class="review-col">
        <details v-if="reviews && reviews.length" class="history">
          <summary>审核历史（{{ reviews.length }} 轮）</summary>
          <ul class="history-list">
            <li v-for="r in reviews" :key="r.round">
              <span class="h-round">第 {{ r.round }} 轮</span>
              <span class="h-decision" :class="r.decision">
                {{ r.decision === 'approve' ? '通过' : '驳回' }}
              </span>
              <span class="h-note">{{ r.note || '（无意见）' }}</span>
            </li>
          </ul>
        </details>

        <VersionDiff :task-id="task ? task.task_id : ''" :versions="versions" />

        <div v-if="!html" class="empty">选择左侧任务后在此审核</div>
        <div v-else class="review-box">
          <div class="reviewer-row">
            <label>审核人</label>
            <input v-model="reviewer" :disabled="regenerating" placeholder="审核员" />
          </div>
          <label v-if="task?.task_id?.endsWith('-ai')">审核意见（驳回时将发送至 DeepSeek，所选章节的 AI 论述将重写，可能产生费用）</label>
          <label v-else-if="taskMode">审核意见（仿真重算按模板生成，正文修改请用「编辑报告」）</label>
          <label v-else>审核意见（驳回时填写问题，系统据此重新生成）</label>
          <textarea
            v-model="feedback"
            rows="3"
            :disabled="regenerating"
            placeholder="例如：S03 缺少库存周转因子；S09 情景未覆盖基差风险；S02 产业链数据过时……"
          ></textarea>
          <div class="targets" v-if="chapters && chapters.length">
            <span class="targets-label">重生成范围（不选=全部）：</span>
            <div class="target-chips">
              <label
                v-for="ch in chapters"
                :key="ch.id"
                class="chip"
                :class="{ on: targets.includes(ch.id) }"
                :title="ch.title"
              >
                <input type="checkbox" :value="ch.id" v-model="targets" />
                {{ ch.id }}
              </label>
            </div>
          </div>
          <div class="review-actions">
            <button class="btn danger" @click="onReject" :disabled="reviewing || regenerating || !task">
              {{ reviewing || regenerating ? '处理中…' : '驳回并重新生成' }}
            </button>
            <button class="btn primary" @click="onApprove" :disabled="reviewing || regenerating || !task">
              签字通过
            </button>
          </div>
        </div>
      </aside>

      <section class="report-col">
        <div v-if="!html" class="empty report-empty">选择左侧任务后在此预览报告</div>
        <iframe v-else class="report-frame" :srcdoc="html" title="报告预览"></iframe>
      </section>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'
import VersionDiff from './VersionDiff.vue'
import { taskMode } from '../shared/workbench'

const statusNames = {
  QUEUED:'排队中', RUNNING:'生成中', REPORT_READY:'待审核', FINAL:'已定稿',
  PUBLISH_BLOCKED:'发布受阻', FAILED:'生成失败', SUCCESS:'生成成功'
}
const displayStatus = value => taskMode ? statusNames[value] || value : value

const props = defineProps({
  task: Object,
  html: String,
  loading: Boolean,
  reviewing: Boolean,
  regenerating: Boolean,
  chapters: Array,
  reviews: Array,
  versions: Array,
  verification: Object,
})

const blockingRules = computed(() => {
  const findings = props.verification?.guard?.findings || []
  const rules = findings.filter((f) => f.level === 'BLOCKING').map((f) => f.rule)
  return [...new Set(rules)].join('、') || '—'
})

const emit = defineEmits(['refresh', 'review', 'retry'])
const FAILED = ['SYSTEM_ERROR', 'VALIDATION_FAILED', 'CONTRACT_VIOLATION']
const failed = computed(() => Boolean(props.task && FAILED.includes(props.task.status)))
const feedback = ref('')
const targets = ref([])
const reviewer = ref('审核员')

function onReject() {
  const text = feedback.value.trim()
  if (!text) {
    alert('驳回前请填写审核意见，说明报告的问题，系统会据此重新生成。')
    return
  }
  emit('review', 'reject', text, [...targets.value], reviewer.value.trim() || '审核员')
  feedback.value = ''
  targets.value = []
}

function onApprove() {
  emit('review', 'approve', '', [], reviewer.value.trim() || '审核员')
}
</script>

<style scoped>
.preview {
  height: 100%;
  display: flex;
  flex-direction: column;
}
.preview-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 0.6rem;
}
h2 {
  font-size: 0.95rem;
  color: var(--ink);
  margin: 0;
}
.head-actions {
  display: flex;
  gap: 0.5rem;
}
.btn {
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 0.4rem 0.9rem;
  font-size: 0.82rem;
}
.btn.ghost {
  background: #fff;
  border-color: var(--line);
  color: var(--text);
}
.btn.danger {
  background: #fff;
  border-color: #e53e3e;
  color: #e53e3e;
}
.btn.primary {
  background: var(--accent);
  color: #fff;
}
.btn:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}
.task-meta {
  display: flex;
  gap: 1.2rem;
  font-size: 0.78rem;
  color: var(--muted);
  margin-bottom: 0.6rem;
  flex-wrap: wrap;
}
.pdf {
  color: var(--highlight);
}
.verify-link a,
.edit-link a {
  color: var(--accent, #2b6cb0);
  text-decoration: none;
  border-bottom: 1px dashed currentColor;
}
.blocking-banner {
  margin: 0 0 0.8rem;
  padding: 0.5rem 0.8rem;
  border-left: 4px solid #c53030;
  background: #fff5f5;
  color: #742a2a;
  font-size: 0.8rem;
}
.blocking-banner a {
  color: #c53030;
  margin-left: 0.5rem;
  font-weight: 600;
}
.feedback-hint {
  color: #975a16;
  background: #fefcbf;
  padding: 0.1rem 0.5rem;
  border-radius: 4px;
}
.history {
  font-size: 0.78rem;
  color: var(--muted);
  margin-bottom: 0.6rem;
}
.history summary {
  cursor: pointer;
  color: var(--accent);
}
.history-list {
  list-style: none;
  margin: 0.4rem 0 0;
  padding: 0 0 0 0.2rem;
}
.history-list li {
  display: flex;
  gap: 0.6rem;
  padding: 0.2rem 0;
  border-bottom: 1px dashed #edf2f7;
}
.h-round {
  width: 3.6rem;
  flex-shrink: 0;
}
.h-decision {
  flex-shrink: 0;
  font-weight: 600;
}
.h-decision.reject {
  color: #9b2c2c;
}
.h-decision.approve {
  color: #22543d;
}
.h-note {
  color: var(--text);
}
.regen-banner {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  background: #ebf8ff;
  border: 1px solid #90cdf4;
  color: #2c5282;
  border-radius: 8px;
  padding: 0.55rem 0.9rem;
  margin-bottom: 0.6rem;
  font-size: 0.82rem;
}
.spinner {
  width: 0.85rem;
  height: 0.85rem;
  border: 2px solid #90cdf4;
  border-top-color: #2b6cb0;
  border-radius: 50%;
  animation: spin 0.8s linear infinite;
}
@keyframes spin {
  to {
    transform: rotate(360deg);
  }
}
.review-box {
  background: #f7fafc;
  border: 1px solid var(--line);
  border-radius: 8px;
  padding: 0.7rem 0.9rem;
  margin-bottom: 0.6rem;
}
.review-box label {
  display: block;
  font-size: 0.78rem;
  color: var(--muted);
  margin-bottom: 0.35rem;
}
.reviewer-row {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  margin-bottom: 0.5rem;
}
.reviewer-row label {
  margin: 0;
  width: 3.2rem;
  flex-shrink: 0;
}
.reviewer-row input {
  width: 9rem;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 0.3rem 0.5rem;
  font-size: 0.8rem;
  font-family: inherit;
  color: var(--text);
}
.reviewer-row input:focus {
  outline: none;
  border-color: var(--accent);
}
.review-box textarea {
  width: 100%;
  box-sizing: border-box;
  resize: vertical;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 0.45rem 0.6rem;
  font-family: inherit;
  font-size: 0.82rem;
  color: var(--text);
}
.review-box textarea:focus {
  outline: none;
  border-color: var(--accent);
}
.review-actions {
  display: flex;
  gap: 0.6rem;
  margin-top: 0.55rem;
}
.targets {
  margin-top: 0.5rem;
}
.targets-label {
  font-size: 0.75rem;
  color: var(--muted);
}
.target-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 0.35rem;
  margin-top: 0.3rem;
}
.chip {
  display: inline-flex;
  align-items: center;
  font-size: 0.72rem;
  padding: 0.15rem 0.5rem;
  border: 1px solid var(--line);
  border-radius: 999px;
  cursor: pointer;
  color: var(--muted);
  background: #fff;
  user-select: none;
}
.chip input {
  display: none;
}
.chip.on {
  border-color: var(--accent);
  color: var(--accent);
  background: #ebf4ff;
}
.empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
  color: var(--muted);
  background: var(--bg);
  border: 1px dashed var(--line);
  border-radius: 8px;
}
.report-frame {
  flex: 1;
  width: 100%;
  height: 100%;
  min-height: 0;
  border: 1px solid var(--line);
  border-radius: 8px;
  background: #fff;
}

/* v9-P3：审核面板与报告左右分栏 */
.preview-body {
  flex: 1;
  min-height: 0;
  display: grid;
  grid-template-columns: 380px minmax(0, 1fr);
  gap: 0.9rem;
}
.review-col {
  min-height: 0;
  overflow-y: auto;
  padding-right: 0.2rem;
}
.report-col {
  min-width: 0;
  min-height: 0;
  display: flex;
}
.report-empty {
  flex: 1;
  display: flex;
  align-items: center;
  justify-content: center;
}

@media (max-width: 1100px) {
  .preview-body {
    grid-template-columns: 1fr;
    overflow-y: auto;
  }
  .review-col {
    overflow: visible;
  }
  .report-frame {
    height: 62vh;
    min-height: 420px;
  }
}
</style>

.failed-banner {
  display: flex;
  align-items: center;
  gap: 0.8rem;
  background: #fff5f5;
  border: 1px solid #feb2b2;
  color: #822727;
  border-radius: 8px;
  padding: 0.5rem 0.8rem;
  margin-bottom: 0.6rem;
  font-size: 0.82rem;
}
