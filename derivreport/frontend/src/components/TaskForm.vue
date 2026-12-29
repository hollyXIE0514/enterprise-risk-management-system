<template>
  <div class="panel">
    <h2>提交任务</h2>
    <form @submit.prevent="onSubmit">
      <label>任务 ID</label>
      <input v-model="form.task_id" required placeholder="例如 MY-001（唯一）" />

      <label>数据集（自动填入两个路径）</label>
      <select v-model="selected" @change="applyBundle">
        <option value="">— 手填下方路径 —</option>
        <option v-for="b in bundles" :key="b.case_bundle_path" :value="b.case_bundle_path">
          {{ b.name }}
        </option>
      </select>

      <label>报告类型</label>
      <select v-model="form.report_edition">
        <option value="detailed">详细版（12 章，默认）</option>
        <option value="lite">精炼版（8 章，模板 v0.2）</option>
      </select>

      <label>Case 包路径（相对仓库根目录）</label>
      <input
        v-model="form.case_bundle_path"
        required
        :title="form.case_bundle_path"
        placeholder="data/bundles/inbox/&lt;DATASET_ID&gt;/case_bundle.json"
      />
      <label>Derivative 包路径</label>
      <input
        v-model="form.derivative_bundle_path"
        required
        :title="form.derivative_bundle_path"
        placeholder="data/bundles/inbox/&lt;DATASET_ID&gt;/derivative_bundle.json"
      />
      <p class="hint">不知道选哪个？保持默认即可；路径不存在会在生成阶段报错。</p>
      <button type="submit" :disabled="loading">
        {{ loading ? '提交中…' : '提交并生成草稿' }}
      </button>
    </form>
  </div>
</template>

<script setup>
import { onMounted, reactive, ref } from 'vue'
import { listBundles } from '../api'

defineProps({ loading: Boolean })
const emit = defineEmits(['submit'])

const bundles = ref([])
const selected = ref('')

const form = reactive({
  task_id: 'MY-' + Date.now().toString(36).toUpperCase(),
  report_edition: 'detailed',
  case_bundle_path: '',
  derivative_bundle_path: '',
})

function applyBundle() {
  const item = bundles.value.find((b) => b.case_bundle_path === selected.value)
  if (!item) return
  form.case_bundle_path = item.case_bundle_path
  form.derivative_bundle_path = item.derivative_bundle_path
}

function onSubmit() {
  emit('submit', { ...form })
  form.task_id = 'MY-' + Date.now().toString(36).toUpperCase()
}

onMounted(async () => {
  try {
    bundles.value = (await listBundles()).bundles || []
    // 默认选中最新交付的融合包（后端按修改时间倒序返回）
    if (bundles.value.length && !selected.value) {
      selected.value = bundles.value[0].case_bundle_path
      applyBundle()
    }
  } catch (err) {
    bundles.value = []
  }
})
</script>

<style scoped>
.panel {
  margin-bottom: 1.2rem;
}
h2 {
  font-size: 0.95rem;
  color: var(--ink);
  margin: 0 0 0.8rem;
  padding-bottom: 0.4rem;
  border-bottom: 1px solid var(--line);
}
form {
  display: flex;
  flex-direction: column;
}
label {
  font-size: 0.8rem;
  color: var(--muted);
  margin: 0.5rem 0 0.25rem;
}
input,
select {
  width: 100%;
  box-sizing: border-box;
  border: 1px solid var(--line);
  border-radius: 6px;
  padding: 0.45rem 0.6rem;
  font-size: 0.82rem;
  color: var(--text);
  text-overflow: ellipsis;
}
input:focus,
select:focus {
  outline: none;
  border-color: var(--accent);
}
.hint {
  font-size: 0.72rem;
  color: var(--muted);
  margin: 0.4rem 0 0;
}
button {
  margin-top: 0.8rem;
  border: none;
  border-radius: 6px;
  padding: 0.55rem;
  background: var(--accent);
  color: #fff;
  font-size: 0.85rem;
}
button:disabled {
  opacity: 0.6;
  cursor: not-allowed;
}
</style>
