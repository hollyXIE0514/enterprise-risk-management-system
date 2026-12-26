<script setup lang="ts">
import {ref,onMounted} from 'vue';
import {request} from './desk';
import {status,nextPage,type TaskRow} from './tasks';
import CaseShelf from './CaseShelf.vue';
const emit=defineEmits<{go:[page:string,id?:string,target?:string]}>();
const recent=ref<TaskRow[]>([]),loading=ref(true),failed=ref(false);
onMounted(async()=>{
  try{
    const res=await fetch('/desk/recent');
    // A running V3 service may still serve the newly built frontend before its next restart.
    const rows:TaskRow[]=res.status===404?(await request<{tasks?:TaskRow[]}>('archive')).tasks||[]:
      res.ok?await res.json():null;
    if(!Array.isArray(rows))throw Error('最近任务读取失败');
    recent.value=rows.filter(r=>!r.test).slice(0,3);
  }
  catch{failed.value=true}
  finally{loading.value=false}
});
</script>
<template>
<main class="start">
  <section class="welcome">
    <div>
      <small>企业风险管理　/　任务工作台</small>
      <h1>开始一次风险分析</h1>
      <p>第一次使用？从湖南裕能案例开始，按提示逐步审核每个阶段的结果。</p>
      <div class="actions">
        <button class="primary" @click="emit('go','new')">＋ 创建任务</button>
        <button class="line" @click="emit('go','cases')">浏览案例库</button>
        <button class="link" @click="emit('go','archive')">查看历史 →</button>
      </div>
    </div>
    <svg aria-hidden="true" viewBox="0 0 256 160">
      <g stroke="#9ad3ce" fill="none"><path d="m5 105 113 51 132-61M9 63l117-54 118 54M22 86V57m210-1v31" stroke-dasharray="4 5"/>
      <path d="m26 87 100-44 101 44-101 47z" fill="#bce6de"/>
      <path d="m26 78 100-44 101 44-101 47z" fill="#fff"/>
      <path d="m26 70 100-44 101 44-101 47z" fill="#e4f6f3"/></g>
      <path d="m60 69 68-30 67 30-69 31z" fill="#8ed3c6"/>
      <path d="M97 26h58l18 18v53H97z" fill="#faffff" stroke="#66b7af" stroke-width="2"/>
      <path d="M155 26v18h18" fill="#cbece8" stroke="#66b7af" stroke-width="2"/>
      <path d="M111 47h25m-25 12h46m-46 12h25m-25 12h17" stroke="#77b7b9" stroke-width="4" stroke-linecap="round"/>
      <path d="m163 55 26 10v14q-2 22-26 33-24-11-26-33V65z" fill="#087d74"/>
      <path d="m151 82 8 8 16-18" fill="none" stroke="white" stroke-width="5" stroke-linecap="round" stroke-linejoin="round"/>
    </svg>
  </section>
  <CaseShelf preview @go="(...args)=>emit('go',...args)"/>
  <section>
    <div class="flex"><h2>最近任务</h2><button class="link" @click="emit('go','archive')">全部历史 →</button></div>
    <p v-if="loading">正在读取最近任务…</p>
    <p v-else-if="failed">暂时无法读取最近任务，请稍后到历史记录重试。</p>
    <p v-else-if="!recent.length">尚无交互任务。提交风险识别后会自动保存进度，以前的测算和归档可在历史记录中查找。</p>
    <div v-for="r in recent" :key="r.id" class="recent">
      <div><b>湖南裕能 · 碳酸锂套保</b><small>{{r.updated.replace('T',' ')}}　·　{{r.model}}</small></div>
      <span class="badge" :class="{amber:r.phase!=='done'}">{{status(r)}}</span>
      <button class="link" @click="emit('go',nextPage(r),r.id)">{{r.phase==='done'?'查看任务':'继续任务'}} →</button>
    </div>
  </section>
  <div class="flex how"><span>选择案例　→　确认条件　→　审核风险　→　比较方案　→　复核交付</span>
    <button class="link" @click="emit('go','guide')">使用指南 →</button>
  </div>
</main>
</template>
<style scoped>
.start{max-width:1220px;gap:22px;padding:28px 0}
.welcome{display:flex;align-items:center;justify-content:space-between;background:linear-gradient(108deg,#fff 32%,#e1f4f2);padding:24px 3.4%;gap:15px}
.welcome svg{width:25%;max-width:255px}
.welcome small{color:#087d74;font-weight:600;letter-spacing:1px}
h1{margin-top:8px;font-size:clamp(24px,2.4vw,34px)}
.welcome p{margin:6px 0 19px}
.welcome button{padding:9px 18px;font-size:14px}
.recent{display:grid;align-items:center;gap:18px;grid-template-columns:1fr auto auto;border-top:1px solid var(--line);padding:12px 0 0;margin-top:12px}
.how{font-size:13px;color:var(--muted);padding:0 4px}
@media(max-height:820px){.start{gap:15px;padding:16px 0}.welcome{padding-block:16px}}
@media(max-width:740px){.welcome svg{display:none}.welcome button{padding:8px 10px}.recent{display:flex;flex-wrap:wrap;justify-content:space-between;gap:8px}.recent>div{width:100%}.how span{display:none}}
</style>
