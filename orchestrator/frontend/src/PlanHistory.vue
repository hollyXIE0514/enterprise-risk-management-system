<script setup lang="ts">
import {computed, ref} from 'vue';
import {caption, type Task, type Settings} from './tasks';
import {wan,pct,request} from './desk';

const props=defineProps<{task:Task}>();
const revisions=computed(()=>props.task.events.filter(e=>e.available && e.phase==='plan' && e.rev<props.task.rev).reverse());
const earlier=ref<Task>();
const reading=ref(false),error=ref('');
async function compare(event:Event){
  const rev=Number((event.target as HTMLSelectElement).value);
  earlier.value=undefined;
  error.value='';
  if(!rev)return;
  reading.value=true;
  try {
    const old=await request<Task>('tasks/'+encodeURIComponent(props.task.id)+'?version='+rev);
    if(old.id!==props.task.id || old.rev!==rev || !old.readonly || old.phase!=='plan' ||
        !old.result || !old.run || !!old.test!==!!props.task.test)throw Error();
    if(old.run===props.task.run){
      error.value='两次修订使用同一份测算，请选择更早的方案版本。';
      return;
    }
    earlier.value=old;
  } catch {
    error.value='无法核对该历史测算，请检查版本及来源。当前任务未改变。';
  } finally { reading.value=false; }
}
const names:Record<keyof Settings,string>={
  premium:'权利金上限',liquidity:'新增资金上限',coverage:'保护上限',objective:'管理目标',
  short_options:'卖出期权',path_options:'路径期权',garch:'随机模拟'
};
const goals:Record<string,string>={compare:'并列比较',protection:'控制极端亏损',premium:'降低权利金',liquidity:'降低资金峰值'};
function setting(s:Settings,k:keyof Settings){
  if(k==='objective')return goals[s.objective]||s.objective;
  if(k==='coverage')return pct(s.coverage);
  if(k==='premium'||k==='liquidity')return s[k]/10000+' 万元';
  return s[k]?'开启':'关闭';
}
const changes=computed(()=>{
  if(!earlier.value)return [];
  const a=earlier.value.settings,b=props.task.settings;
  return (Object.keys(names) as (keyof Settings)[]).filter(k=>a[k]!==b[k]).map(k=>
    names[k]+' '+setting(a,k)+' → '+setting(b,k));
});
function plan(t:Task,id?:string){
  return id && t.result?.options.find(o=>o.id===id);
}
function title(t:Task,id?:string){
  const row=plan(t,id);
  return row?caption(row):'无记录';
}
function figures(t:Task){
  const r=t.result!;
  const o=plan(t,r.recommendation||r.reference);
  const m=o && o.metrics;
  return m?'最差贡献 '+wan(m.worst_contribution_cny)+'　资金峰值 '+wan(m.peak_cny)+'　权利金 '+wan(m.net_paid_premium_budget_cny):'指标未记录';
}
</script>

<template>
<section v-if="revisions.length" class="plan-history">
  <div class="flex">
    <h2>正式测算版本对比</h2>
    <select aria-label="选择历史方案版本" :disabled="reading" @change="compare">
      <option value="">选择同一任务的历史测算</option>
      <option v-for="e in revisions" :key="e.rev" :value="e.rev">修订 {{e.rev}} · {{e.label}} · {{e.time}}</option>
    </select>
  </div>
  <p v-if="reading||error" role="status">{{reading?'正在核对历史版本…':error}}</p>
  <template v-if="earlier">
    <p>{{changes.join('　｜　')||'已记录的经营条件相同。'}}　仅对照实际结果，不推断变化原因。</p>
    <div class="pair">
      <article v-for="t in [earlier,task]" :key="t.rev">
        <strong>{{t.rev===task.rev?'当前':'历史'}} · 修订 {{t.rev}} · {{t.result?.eligible}} / {{t.result?.count}} 个可行</strong>
        <p>程序参照　{{title(t,t.result?.reference)}}</p>
        <template v-if="t.result?.recommendation">
          <p>{{t.test?'模拟接口':'AI'}} 首选　{{title(t,t.result.recommendation)}}</p>
          <p>备选　{{title(t,t.result.backup)}}</p>
          <p v-if="t.result.advice?.explanation_source==='VERIFIED_METRICS'">{{t.result.advice.rationale}}</p>
        </template>
        <p v-else>{{t.online?'该版没有首选记录':'离线测算，未调用 AI'}}</p>
        <small>{{t.result?.recommendation?'首选':'程序参照'}} · 万元</small>
        <p>{{figures(t)}}</p>
      </article>
    </div>
    <p class="sub">仅读取已保存的测算。人工指定、报告和账簿均保持原状。</p>
  </template>
</section>
</template>

<style scoped>
.plan-history select{max-width:100%;width:auto;padding:8px;border:1px solid var(--line);border-radius:6px;color:inherit;background:white}
.pair{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:12px}
.pair article{padding:14px;border-radius:8px;background:#f5f8fb;font-size:14px}
.pair article:last-child{background:#eff9f6}
.pair strong{color:var(--accent)}
</style>
