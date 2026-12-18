import { Node, mergeAttributes } from '@tiptap/core'

/**
 * 数值 chip：原子节点，不可编辑、可整体删除。
 * 与后端 Segment(t="value") 一一对应。
 */
export const ValueChip = Node.create({
  name: 'valueChip',
  group: 'inline',
  inline: true,
  atom: true,
  selectable: true,
  draggable: false,

  addAttributes() {
    return {
      ns: { default: 'mr' },
      ref: { default: '' },
      field: { default: '' },
      fmt: { default: 'full' },
      label: { default: '' },
    }
  },

  parseHTML() {
    return [
      {
        tag: 'span[data-chip]',
        getAttrs: (el) => ({
          ns: el.dataset.ns || 'mr',
          ref: el.dataset.ref || '',
          field: el.dataset.field || '',
          fmt: el.dataset.fmt || 'full',
          label: el.dataset.label || el.textContent || '',
        }),
      },
    ]
  },

  renderHTML({ node }) {
    const label = node.attrs.label || '—'
    return [
      'span',
      mergeAttributes({
        'data-chip': '',
        'data-ns': node.attrs.ns,
        'data-ref': node.attrs.ref,
        'data-field': node.attrs.field,
        'data-fmt': node.attrs.fmt,
        'data-label': label,
        class: 'chip',
        title: '数值受治理，不可编辑；可整体删除',
      }),
      label,
    ]
  },

  renderText({ node }) {
    return node.attrs.label || ''
  },
})

/**
 * 图表交叉引用：编号由后端单点计算，这里只展示 label。
 * 与后端 Segment(t="ref") 一一对应。
 */
export const RefNode = Node.create({
  name: 'refNode',
  group: 'inline',
  inline: true,
  atom: true,
  selectable: true,

  addAttributes() {
    return {
      kind: { default: 'figure' },
      target: { default: '' },
      label: { default: '' },
    }
  },

  parseHTML() {
    return [
      {
        tag: 'span[data-xref]',
        getAttrs: (el) => ({
          kind: el.dataset.kind || 'figure',
          target: el.dataset.target || '',
          label: el.dataset.label || el.textContent || '',
        }),
      },
    ]
  },

  renderHTML({ node }) {
    const label = node.attrs.label || `[${node.attrs.target}]`
    return [
      'span',
      mergeAttributes({
        'data-xref': '',
        'data-kind': node.attrs.kind,
        'data-target': node.attrs.target,
        'data-label': label,
        class: 'xref',
        title: '图表引用（编号自动计算）',
      }),
      label,
    ]
  },

  renderText({ node }) {
    return node.attrs.label || ''
  },
})
