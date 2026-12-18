<template>
  <div class="modal-mask" @click.self="$emit('close')">
    <div class="modal">
      <header>
        <div class="tabs">
          <button :class="{ on: tab === 'value' }" @click="tab = 'value'">数值（{{ values.length }}）</button>
          <button :class="{ on: tab === 'ref' }" @click="tab = 'ref'">图表引用（{{ refs.length }}）</button>
        </div>
        <input v-model="q" class="search" placeholder="搜索字段名 / 编号" />
        <button class="mini" @click="$emit('close')">关闭</button>
      </header>

      <div v-if="tab === 'value'" class="list">
        <button v-for="item in filteredValues" :key="item.key" class="row" @click="$emit('pick-value', item)">
          <span class="ref">{{ item.label }}</span>
          <span class="meta">{{ item.ns }}:{{ item.ref }}{{ item.field ? '.' + item.field : '' }}</span>
        </button>
        <p v-if="!filteredValues.length" class="empty">没有匹配的数值</p>
      </div>

      <div v-else class="list">
        <button v-for="item in filteredRefs" :key="item.kind + item.target" class="row" @click="$emit('pick-ref', item)">
          <span class="ref">{{ item.label }}</span>
          <span class="meta">{{ item.kind }}:{{ item.target }}</span>
        </button>
        <p v-if="!filteredRefs.length" class="empty">没有可插入的图表引用</p>
      </div>
    </div>
  </div>
</template>

<script setup>
import { computed, ref } from 'vue'

const props = defineProps({
  values: { type: Array, default: () => [] },
  refs: { type: Array, default: () => [] },
})
defineEmits(['close', 'pick-value', 'pick-ref'])

const tab = ref('value')
const q = ref('')

const filteredValues = computed(() => {
  const key = q.value.trim().toLowerCase()
  const items = props.values.map((v, i) => ({ ...v, key: `${v.ns}:${v.ref}:${v.field}:${i}` }))
  if (!key) return items.slice(0, 200)
  return items
    .filter((v) => `${v.label} ${v.ref} ${v.field}`.toLowerCase().includes(key))
    .slice(0, 200)
})

const filteredRefs = computed(() => {
  const key = q.value.trim().toLowerCase()
  if (!key) return props.refs
  return props.refs.filter((r) => `${r.label} ${r.target}`.toLowerCase().includes(key))
})
</script>
