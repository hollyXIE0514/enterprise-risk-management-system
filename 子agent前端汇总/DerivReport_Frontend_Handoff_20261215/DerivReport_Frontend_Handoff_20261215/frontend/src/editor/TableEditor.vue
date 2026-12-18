<template>
  <div class="table-block">
    <div class="table-head">
      <span class="table-caption">{{ block.number }} {{ block.caption }}</span>
      <span class="spacer"></span>
      <span class="owner" :title="'主责 claim'">{{ block.owner_claim_id }}</span>
      <button v-if="!readonly" class="mini" @click="addRow">添加行</button>
      <button v-if="!readonly" class="mini" @click="addColumn">添加列</button>
    </div>

    <table class="three-line">
      <thead>
        <tr>
          <th class="gutter"></th>
          <th v-for="col in block.columns" :key="col.key" :class="col.align">
            <span>{{ col.label }}</span>
            <button
              v-if="!readonly && block.columns.length > 1"
              class="mini danger"
              title="删除该列"
              @click="removeColumn(col.key)"
            >
              ×
            </button>
          </th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="(row, rowIndex) in block.rows" :key="row.row_id">
          <td class="gutter">
            <button v-if="!readonly" class="mini danger" title="删除该行" @click="removeRow(rowIndex)">
              ×
            </button>
          </td>
          <td v-for="col in block.columns" :key="col.key" :class="col.align">
            <template v-if="hasChip(row, col.key)">
              <span
                v-for="(seg, i) in row.cells[col.key]"
                :key="i"
                :class="seg.t === 'value' ? 'chip' : 'cell-text'"
                :title="seg.t === 'value' ? '数值受治理，不可编辑' : ''"
              >{{ seg.t === 'value' ? chipLabel(seg) : seg.v }}
                <button
                  v-if="seg.t === 'value' && !readonly"
                  class="mini danger"
                  @click="removeSegment(row, col.key, i)"
                >×</button>
              </span>
            </template>
            <input
              v-else
              class="cell-input"
              :value="cellText(row, col.key)"
              :disabled="readonly"
              @input="setCellText(row, col.key, $event.target.value)"
            />
          </td>
        </tr>
      </tbody>
    </table>
  </div>
</template>

<script setup>
const props = defineProps({
  block: { type: Object, required: true },
  readonly: { type: Boolean, default: false },
  numbering: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update'])

function clone() {
  return JSON.parse(JSON.stringify(props.block))
}

function commit(next) {
  emit('update', next)
}

function cellText(row, key) {
  const segs = row.cells[key] || []
  return segs.map((s) => (s.t === 'text' ? s.v : '')).join('')
}

function hasChip(row, key) {
  return (row.cells[key] || []).some((s) => s.t === 'value')
}

function chipLabel(seg) {
  const label = seg.label || ''
  return label || `${seg.ref}.${seg.field}`
}

function setCellText(row, key, value) {
  const next = clone()
  const target = next.rows.find((r) => r.row_id === row.row_id)
  if (!target) return
  target.cells[key] = value ? [{ t: 'text', v: value, marks: [] }] : []
  commit(next)
}

function removeSegment(row, key, index) {
  const next = clone()
  const target = next.rows.find((r) => r.row_id === row.row_id)
  if (!target) return
  target.cells[key].splice(index, 1)
  commit(next)
}

function addRow() {
  const next = clone()
  const cells = {}
  for (const col of next.columns) cells[col.key] = []
  next.rows.push({ row_id: `R-${Date.now()}`, cells })
  commit(next)
}

function removeRow(index) {
  const next = clone()
  next.rows.splice(index, 1)
  commit(next)
}

function addColumn() {
  const label = window.prompt('新列标题（列宽固定为 1fr）')
  if (!label) return
  const next = clone()
  const key = `col_${Date.now()}`
  next.columns.push({ key, label, align: 'left', width: '1fr' })
  for (const row of next.rows) row.cells[key] = []
  commit(next)
}

function removeColumn(key) {
  const next = clone()
  next.columns = next.columns.filter((c) => c.key !== key)
  for (const row of next.rows) delete row.cells[key]
  commit(next)
}
</script>
