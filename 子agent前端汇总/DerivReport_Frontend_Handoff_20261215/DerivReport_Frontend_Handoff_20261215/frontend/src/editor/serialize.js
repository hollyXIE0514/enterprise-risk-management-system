/**
 * Document Model ↔ Tiptap JSON 的互转。
 * 只处理段落块；表格与图由各自的组件直接操作模型。
 */

export function segmentsToDoc(segments = []) {
  const content = []
  for (const seg of segments) {
    if (seg.t === 'text') {
      if (!seg.v) continue
      const marks = []
      for (const mark of seg.marks || []) {
        if (mark.bold) marks.push({ type: 'bold' })
        if (mark.italic) marks.push({ type: 'italic' })
      }
      content.push({ type: 'text', text: seg.v, marks })
    } else if (seg.t === 'value') {
      content.push({
        type: 'valueChip',
        attrs: {
          ns: seg.ns || 'mr',
          ref: seg.ref || '',
          field: seg.field || '',
          fmt: seg.fmt || 'full',
          label: seg.label || '',
        },
      })
    } else if (seg.t === 'ref') {
      content.push({
        type: 'refNode',
        attrs: { kind: seg.kind || 'figure', target: seg.target || '', label: seg.label || '' },
      })
    }
  }
  return { type: 'doc', content: [{ type: 'paragraph', content }] }
}

function marksToList(marks = []) {
  let bold = false
  let italic = false
  for (const mark of marks) {
    if (mark.type === 'bold') bold = true
    if (mark.type === 'italic') italic = true
  }
  // 后端 Mark 是「一个对象带两个布尔」，这里统一成单个对象（历史数据兼容两个对象）
  return bold || italic ? [{ bold, italic }] : []
}

export function docToSegments(doc) {
  const segments = []
  const blocks = (doc && doc.content) || []
  for (const block of blocks) {
    for (const node of block.content || []) {
      if (node.type === 'text') {
        if (!node.text) continue
        const marks = marksToList(node.marks)
        const last = segments[segments.length - 1]
        // 合并相邻同格式文本，减少片段数量
        if (last && last.t === 'text' && JSON.stringify(last.marks || []) === JSON.stringify(marks)) {
          last.v += node.text
        } else {
          segments.push({ t: 'text', v: node.text, marks })
        }
      } else if (node.type === 'valueChip') {
        segments.push({
          t: 'value',
          ns: node.attrs.ns,
          ref: node.attrs.ref,
          field: node.attrs.field || '',
          fmt: node.attrs.fmt || 'full',
          label: node.attrs.label || '',
        })
      } else if (node.type === 'refNode') {
        segments.push({ t: 'ref', kind: node.attrs.kind, target: node.attrs.target })
      }
    }
  }
  return segments
}

export function plainText(segments = []) {
  return segments
    .map((s) => (s.t === 'text' ? s.v : s.t === 'ref' ? '' : ''))
    .join('')
}
