<script setup lang="ts">
import {computed,ref,onMounted} from 'vue';
import {request,type Case} from './desk';

const props=defineProps<{preview?:boolean;inTask?:boolean}>();
const emit=defineEmits<{go:[page:string,id?:string,target?:string]}>();
const rows=ref<Case[]>([]),error=ref(''),loading=ref(false);
const search=ref(''),filter=ref('all'),chosen=ref<Case>(),popup=ref<HTMLDialogElement>();
const runnable=(x:Case)=>x.company_id==='301358.SZ';
const source=(x:Case)=>x.source_type==='REAL'?'公开资料转录':'仿真资料';
const direction=(x:Case)=>({INPUT_COST:'采购成本上涨',OUTPUT_REVENUE:'销售收入下降'} as Record<string,string>)[x.direction_code]||x.direction_code;
const results=computed(()=>props.preview?rows.value.slice(0,3):rows.value.filter(x=>
  (filter.value==='all'||(filter.value==='run')===runnable(x))&&
  [...Object.values(x),direction(x),source(x)].join(' ').toLowerCase().includes(search.value.toLowerCase())));
async function load(){
  error.value='';loading.value=true;
  try{
    const data=await request<Case[]>('cases');
    rows.value=data.sort((a,b)=>Number(runnable(b))-Number(runnable(a))||
      Number(b.source_type==='REAL')-Number(a.source_type==='REAL'));
  }catch(e){error.value=(e as Error).message}
  finally{loading.value=false}
}
function details(x:Case){
  chosen.value=x;
  popup.value?.showModal();
}
onMounted(load);
</script>
<template>
<div class="shelf">
  <div class="flex">
    <div>
      <h2 v-if="preview">从企业案例开始</h2>
      <h1 v-else>企业案例库</h1>
      <small v-if="!preview">用 RiskCase 档案了解企业业务和风险方向。只有配备分期仿真台账的案例可以直接测算。</small>
    </div>
    <button v-if="preview" class="link" @click="emit('go','cases','')">全部案例{{rows.length?'（'+rows.length+'）':''}} →</button>
  </div>
  <div v-if="!preview" class="flex filters">
    <div class="seg"><button v-for="(label,k) in {all:'全部',run:'可测算',reference:'仅供参考'}" :key="k" :aria-pressed="filter===k" @click="filter=k">{{label}}</button></div>
    <input v-model.trim="search" type="search" aria-label="查找案例" placeholder="搜索企业、证券代码、品种或业务">
  </div>
  <section v-if="error" role="alert">案例库加载失败。<button class="link" @click="load">重试</button></section>
  <section v-else-if="loading">正在读取案例…</section>
  <section v-else-if="!results.length">没有匹配的案例。<button v-if="!preview" class="link" @click="search='';filter='all'">重置筛选</button></section>
  <div v-else class="cards">
    <section v-for="x in results" :key="x.company_id" :class="{featured:runnable(x)}">
      <div class="flex"><small>{{x.company_id}} · {{source(x)}}</small>
        <span class="badge" :class="{grey:!runnable(x)}">{{runnable(x)?'可测算':'仅供参考'}}</span>
      </div>
      <h3>{{x.company_name}}</h3>
      <p>{{x.commodity}} · {{direction(x)}}</p>
      <div class="flex">
        <button class="link" @click="details(x)">查看详情</button>
        <button v-if="runnable(x)&&!inTask" class="primary" @click="emit('go','new','','sample')">用此案例新建 →</button>
      </div>
    </section>
  </div>
  <dialog ref="popup" aria-label="企业案例详情">
    <template v-if="chosen">
      <div class="flex"><small>{{chosen.company_id}}　{{chosen.period}} 年 · {{source(chosen)}}</small><button class="close" aria-label="关闭" @click="popup?.close()">×</button></div>
      <h2>{{chosen.company_name}}</h2>
      <p>{{chosen.main_business}}</p>
      <b>{{chosen.commodity}} · {{direction(chosen)}}</b>
      <p v-if="runnable(chosen)">新建任务使用湖南裕能多期仿真台账。企业档案只提供业务背景，测算结果不能代表企业真实持仓或业绩。</p>
      <p v-else>可用于同行业务与风险方向对照。当前没有配套的分期测算台账，无法直接生成该企业的合约。可在独立企业研究中按名称核实主体和资料。</p>
      <p v-if="chosen.source_type!=='REAL'" class="sub">资料包含仿真假设，不能作为企业真实情况引用。</p>
      <div v-if="!inTask" class="actions">
        <button v-if="runnable(chosen)" class="primary" @click="emit('go','new','','sample')">用此案例新建</button>
        <button v-else class="line" @click="emit('go','research','')">打开独立企业研究</button>
      </div>
    </template>
  </dialog>
</div>
</template>
<style scoped>
.shelf{display:grid;gap:13px;grid-template-columns:minmax(0,1fr)}
.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px}
.cards section{display:flex;flex-direction:column;padding:17px 19px}
.cards .featured{border-color:#77bdaf}
h3{margin:12px 0 0;font-size:16px}
.cards p{margin:4px 0 14px;color:var(--muted);font-size:13px}
.cards section>div:last-child{margin-top:auto;min-height:34px}
.primary{padding:5px 10px}
dialog h2{margin-top:15px}
.filters input{margin:0}
@media(max-width:1080px){.cards{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:660px){.cards{grid-template-columns:minmax(0,1fr)}}
</style>
