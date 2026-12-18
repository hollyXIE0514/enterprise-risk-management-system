<template>
  <div class="toolbar">
    <button :disabled="!editor" :class="{ on: editor?.isActive('bold') }" title="加粗（Ctrl+B）" @click="run('toggleBold')">
      <b>B</b>
    </button>
    <button :disabled="!editor" :class="{ on: editor?.isActive('italic') }" title="斜体（Ctrl+I）" @click="run('toggleItalic')">
      <i>I</i>
    </button>
    <span class="divider"></span>
    <button :disabled="!editor" @click="$emit('insert-value')">插入数值</button>
    <button :disabled="!editor" @click="$emit('insert-ref')">插入图表引用</button>
    <span class="divider"></span>
    <button :disabled="!editor" @click="$emit('toggle-quote')">引用块</button>
    <span class="hint">{{ editor ? '已选中段落' : '点击段落开始编辑' }}</span>
  </div>
</template>

<script setup>
const props = defineProps({ editor: { type: Object, default: null } })
defineEmits(['insert-value', 'insert-ref', 'toggle-quote'])

function run(command) {
  if (!props.editor) return
  props.editor.chain().focus()[command]().run()
}
</script>
