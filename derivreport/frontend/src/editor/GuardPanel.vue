<template>
  <div class="guard">
    <header>
      <strong>守卫结果</strong>
      <span v-if="report" :class="report.ok ? 'ok' : 'bad'">
        {{ report.ok ? '通过' : `${report.blocking} 项阻断` }}
      </span>
      <span v-if="report && report.stats && report.stats.preexisting" class="muted">
        历史问题 {{ report.stats.preexisting }} 项（不阻断本次编辑）
      </span>
      <a v-if="taskId" class="more" :href="`/verify/${taskId}`">完整核查 →</a>
    </header>

    <p v-if="!report" class="empty">保存后显示 E01–E14 检查结果</p>

    <ul v-else class="findings">
      <li
        v-for="(f, i) in report.findings"
        :key="i"
        :class="f.level.toLowerCase()"
        @click="f.block_id && $emit('focus-block', f.block_id)"
      >
        <span class="rule">{{ f.rule }}</span>
        <span class="msg">{{ f.message }}</span>
        <span v-if="f.block_id" class="blk">{{ f.block_id }}</span>
      </li>
      <li v-if="!report.findings.length" class="empty">本次编辑未引入新问题</li>
    </ul>
  </div>
</template>

<script setup>
defineProps({
  report: { type: Object, default: null },
  taskId: { type: String, default: '' },
})
defineEmits(['focus-block'])
</script>
