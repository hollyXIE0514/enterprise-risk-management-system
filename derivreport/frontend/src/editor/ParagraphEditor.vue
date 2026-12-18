<template>
  <div class="para-wrap" :class="[block.role, { 'is-quote': block.role === 'quote' }]">
    <div class="para-tools">
      <span class="block-id">{{ block.block_id }}</span>
      <button v-if="block.claim_id" class="link">{{ block.claim_id }}</button>
      <button v-if="page" class="link" title="在印刷预览中定位" @click="$emit('jump', page)">
        第 {{ page }} 页
      </button>
    </div>
    <editor-content :editor="editor" class="para-body" />
  </div>
</template>

<script setup>
import { onBeforeUnmount, watch } from 'vue'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import { ValueChip, RefNode } from './nodes'
import { docToSegments, segmentsToDoc } from './serialize'

const props = defineProps({
  block: { type: Object, required: true },
  readonly: { type: Boolean, default: false },
  page: { type: Number, default: null },
})
const emit = defineEmits(['update', 'activate', 'jump'])

const editor = useEditor({
  content: segmentsToDoc(props.block.segments || []),
  editable: !props.readonly,
  extensions: [
    StarterKit.configure({
      heading: false,
      bulletList: false,
      orderedList: false,
      blockquote: false,
      codeBlock: false,
      horizontalRule: false,
      listItem: false,
    }),
    ValueChip,
    RefNode,
  ],
  onUpdate: ({ editor }) => {
    // 中文输入法组合期间也回写：自动保存只存快照，不会打断输入；
    // 之前跳过 composing 会导致"界面有字、保存版本没字"（v9.2 修复）
    emit('update', docToSegments(editor.getJSON()))
  },
  onFocus: ({ editor }) => emit('activate', editor),
})

watch(
  () => props.readonly,
  (value) => editor.value && editor.value.setEditable(!value),
)

onBeforeUnmount(() => editor.value && editor.value.destroy())
</script>
