<script setup lang="ts">
import {computed,ref} from 'vue';
import {submit,type Settings} from './tasks';
const props=defineProps<{sample:boolean;copy?:Settings}>();
const emit=defineEmits<{go:[page:string,id?:string]}>();
const step=ref(props.sample||props.copy?2:1);
const cfg=ref({...{objective:'compare',premium:350000,liquidity:850000,coverage:1,
  short_options:true,path_options:true,garch:true},...props.copy});
const premium=ref(cfg.value.premium/10000),liquidity=ref(cfg.value.liquidity/10000);
const coverage=ref(Number((cfg.value.coverage*100).toFixed(8)));
const goals:Record<string,string>={compare:'并列比较',protection:'控制极端亏损',liquidity:'降低资金峰值',premium:'降低权利金'};
const online=ref(false),configured=ref(false),test=ref(false),checking=ref(false),connection=ref('');
const sending=ref(false),error=ref('');
const blocked=computed(()=>sending.value||checking.value||(online.value&&!configured.value));
async function check(probe=false){
  if(checking.value)return;
  if(probe&&!test.value&&!window.confirm('向 DeepSeek 发送简短测试请求，可能产生费用。继续吗？'))return;
  checking.value=true;
  connection.value=probe?'正在测试连接…':'正在读取本机配置…';
  try{
    const res=await fetch('http://127.0.0.1:8793/api/online',probe?{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({probe:true})}:{});
    const data=await res.json();
    if(!res.ok)throw Error(data.error||'无法读取配置');
    configured.value=probe||!!data.configured;
    test.value=!!data.test;
    connection.value=test.value?'本机接口测试，不调用外部模型':probe?'连接测试通过':
      configured.value?data.model+' · 已配置，尚未测试':'未配置密钥。请在项目根目录配置 .env 并重启工作台。';
  }catch(e){configured.value=false;connection.value=(e as Error).message}
  finally{checking.value=false}
}
function forward(){
  if(blocked.value)return;
  cfg.value.premium=Math.round(premium.value*1000000)/100;
  cfg.value.liquidity=Math.round(liquidity.value*1000000)/100;
  cfg.value.coverage=coverage.value/100;
  step.value=3;
}
async function start(){
  if(step.value!==3||blocked.value)return;
  if(online.value&&!test.value&&!window.confirm('将向 DeepSeek 发送仿真业务、预算和案例指标，风险识别预计 2 次请求，重试另计，可能产生费用。继续吗？'))return;
  sending.value=true;error.value='';
  try{
    const id=await submit({action:'create',online:online.value,settings:cfg.value});
    emit('go','risk',id);
  }catch(e){error.value=(e as Error).message;sending.value=false}
}
</script>
<template>
<main class="wizard">
  <h1>{{copy?'复制条件新建':'创建任务'}}</h1>
  <ol><li v-for="(title,i) in ['选择起点','设置条件','确认启动']" :key="title" :aria-current="step===i+1?'step':undefined">{{i+1}}　{{title}}</li></ol>
  <section v-if="step===1">
    <h2>你想从哪里开始？</h2>
    <button class="route recommended" @click="step=2">
      <span><b>湖南裕能多方案仿真</b>　<span class="badge">首次使用推荐</span>
      <small>使用碳酸锂分期仿真台账，逐步完成风险识别、方案测算和报告审核。无需准备数据。</small></span>→
    </button>
    <button class="route" @click="emit('go','research')"><span><b>独立企业研究</b>
      <small>输入其他企业名称，核实主体、风险路径和资料缺口。研究结果单独保存，不自动进入仿真。</small></span>↗</button>
    <div class="actions"><button class="link" @click="emit('go','cases')">先浏览企业案例库 →</button></div>
  </section>
  <section v-else>
    <div class="flex"><h2>湖南裕能 · 碳酸锂多期套保</h2><span class="badge">仿真台账</span></div>
    <p v-if="copy">只复制业务条件，不沿用历史结果、审批记录或在线调用授权。</p>
    <form v-if="step===2" @submit.prevent="forward">
      <b>运行模式</b>
      <div class="modes">
        <button type="button" :aria-pressed="!online" @click="online=false">离线仿真<small>本地计算与规则写作，无需密钥</small></button>
        <button type="button" :aria-pressed="online" @click="online=true;check()">AI 在线分析与报告<small>DeepSeek 辅助研判和写作，可能计费</small></button>
      </div>
      <div v-if="online" class="flex" role="status">{{connection}}
        <button type="button" v-if="configured" class="link" :disabled="checking" @click="check(true)">测试连接（可能计费）</button>
        <button v-else type="button" class="link" :disabled="checking" @click="check()">重新读取配置</button>
      </div>
      <div class="fields">
        <label>经营目标<select v-model="cfg.objective"><option v-for="(name,k) in goals" :key="k" :value="k">{{name}}</option></select></label>
        <label>每期保护上限（%）<input v-model.number="coverage" type="number" min="0.000001" max="100" step="any" required></label>
        <label>新增资金上限（万元）<input v-model.number="liquidity" type="number" min="0" step="0.000001" required></label>
        <label>权利金上限（万元）<input v-model.number="premium" type="number" min="0" step="0.000001" required></label>
      </div>
      <details><summary>高级设置 · 模型与产品范围</summary>
        <label><input type="checkbox" v-model="cfg.garch">启用 GARCH 波动率校准</label>
        <label><input type="checkbox" v-model="cfg.short_options">允许含卖出期权的组合</label>
        <label><input type="checkbox" v-model="cfg.path_options">允许路径依赖期权</label>
      </details>
      <div class="flex"><button type="button" class="line" @click="step=1">上一步</button>
        <button class="primary" type="submit" :disabled="blocked">核对条件 →</button></div>
    </form>
    <template v-else>
      <dl>
        <dt>运行模式</dt><dd>{{!online?'离线仿真':test?'本机接口测试':'DeepSeek 在线 · 可能计费'}}</dd>
        <dt>经营目标</dt><dd>{{goals[cfg.objective]}}</dd>
        <dt>每期保护上限</dt><dd>{{coverage}}%</dd>
        <dt>新增资金上限</dt><dd>{{liquidity}} 万元</dd>
        <dt>权利金上限</dt><dd>{{premium}} 万元</dd>
        <dt>模型与产品</dt><dd>GARCH {{cfg.garch?'开':'关'}} · 卖出期权{{cfg.short_options?'允许':'禁用'}} · 路径依赖期权{{cfg.path_options?'允许':'禁用'}}</dd>
      </dl>
      <p>本次只启动风险识别。任务会自动保存到历史记录，等你审核通过后再测算方案。</p>
      <p v-if="error" role="alert">{{error}}</p>
      <div class="flex"><button class="line" :disabled="sending" @click="step=2">修改条件</button>
        <button class="primary" :disabled="blocked" @click="start">{{sending?'提交中…':'开始风险识别'}}</button></div>
    </template>
  </section>
</main>
</template>
<style scoped>
.wizard{max-width:810px}
ol{list-style:none;display:flex;padding:0;margin:0}
li{flex:1;text-align:center;border-bottom:3px solid #d3dee9;padding:10px 0;color:var(--muted)}
li[aria-current]{color:var(--accent);font-weight:650;border-color:var(--accent)}
section{padding:clamp(16px,3vw,32px)}
.route,.modes button{border:1px solid var(--line);border-radius:9px;text-align:left;padding:18px;align-items:flex-start}
.route{width:100%;justify-content:space-between;margin-top:16px;align-items:center}
.route:hover,.recommended,.modes button[aria-pressed=true]{background:#f0faf7;border-color:#51ab9f}
small{margin-top:5px}
.fields,.modes{display:grid;gap:14px;grid-template-columns:repeat(2,minmax(0,1fr));margin:10px 0 18px}
.modes button{display:block;font-weight:600;padding:14px}
.modes small{font-weight:400}
.fields input,select{width:100%;max-width:none;margin:6px 0 0;border-radius:6px;height:42px;padding:0 10px;background:white;color:inherit;border:1px solid #c5d4df;font:inherit}
details{margin:18px 0 24px}
summary{font-size:14px}
details label{display:flex;align-items:center;margin-top:8px;gap:8px}
details input{width:auto;accent-color:var(--accent)}
[role=status]{margin-bottom:18px;color:var(--muted)}
[role=alert]{color:#a23e20}
@media(max-width:560px){.fields,.modes{grid-template-columns:1fr}.wizard li{font-size:12px}}
</style>
