<script setup lang="ts">
import {computed,ref,onMounted} from 'vue';
import {request,mode,stampText,type Study,type Archive} from './desk';
import {status,nextPage,submit,type TaskRow,type Legacy} from './tasks';
const props=defineProps<{tasks:TaskRow[];archives:Archive[];legacy:Legacy[];skipped:number;initial:string}>();
const emit=defineEmits<{go:[page:string,id?:string,target?:string]}>();
const tabs={tasks:'交互任务',legacy:'V2 历史测算',reports:'归档报告',studies:'企业研究'};
const tab=ref(Object.hasOwn(tabs,props.initial)?props.initial:'tasks');
const search=ref(''),runMode=ref(''),state=ref(''),date=ref('');
const studies=ref<Study[]>([]),studyError=ref(false),error=ref(''),recovering=ref('');
onMounted(async()=>{
  try{studies.value=await request<Study[]>('research')}catch{studyError.value=true}
});
function match(...fields:unknown[]){
  return fields.join(' ').toLowerCase().includes(search.value.toLowerCase());
}
function accepts(time:string,online:boolean,test=false){
  return time.startsWith(date.value)&&(!runMode.value||runMode.value===(test?'test':online?'online':'offline'));
}
function reset(){
  search.value='';runMode.value='';state.value='';date.value='';error.value='';
}
const tasks=computed(()=>props.tasks.filter(r=>
  accepts(r.updated,r.online,r.test)&&match('湖南裕能 碳酸锂',r.id,r.run,r.model,r.updated,status(r))&&
  (!state.value||state.value===(r.status==='waiting'?(r.phase==='done'?'done':'waiting'):r.status==='failed'?'failed':'running'))));
const archives=computed(()=>props.archives.filter(r=>
  accepts(stampText(r.stamp),!!r.online)&&match(r.company,r.task,r.stamp,r.model,mode(r))));
const legacy=computed(()=>props.legacy.filter(r=>
  accepts(stampText(r.stamp),r.model!=='离线')&&match('湖南裕能 碳酸锂',r.run,r.model,stampText(r.stamp))));
const research=computed(()=>studies.value.filter(r=>match(r.company_name,r.task_id,r.status)));
const count=computed(()=>({tasks:tasks.value,legacy:legacy.value,reports:archives.value,studies:research.value}[tab.value]?.length||0));
async function recover(run:string){
  if(recovering.value)return;
  recovering.value=run;error.value='';
  try{emit('go','derivative',await submit({action:'restore',run}))}
  catch(e){error.value=(e as Error).message}
  finally{recovering.value=''}
}
</script>
<template>
<main class="history">
  <div class="flex"><h1>历史记录</h1><button class="line" @click="emit('go','archive','',tab)">刷新记录</button></div>
  <section>
    <div class="tabs">
      <button v-for="(label,k) in tabs" :key="k" :aria-pressed="tab===k" @click="tab=k;reset()">{{label}}</button>
    </div>
    <div class="actions filters">
      <input v-model.trim="search" type="search" placeholder="搜索企业、编号或模型" aria-label="查找任务">
      <template v-if="tab!=='studies'">
        <select v-model="runMode" aria-label="运行模式">
          <option value="">全部模式</option><option value="online">AI 在线</option><option value="offline">离线</option>
          <option v-if="tab==='tasks'" value="test">接口测试</option>
        </select>
        <select v-if="tab==='tasks'" v-model="state" aria-label="任务状态">
          <option value="">全部状态</option><option value="waiting">待人工处理</option><option value="running">处理中</option>
          <option value="done">已完成</option><option value="failed">失败待处理</option>
        </select>
        <label>{{tab==='tasks'?'更新日期':'执行日期'}}<input type="date" v-model="date"></label>
      </template>
      <button class="link" @click="reset">重置</button><small>共 {{count}} 条</small>
    </div>
    <p v-if="tab==='tasks'" class="sub">继续任务可处理当前步骤。只读回看会打开保存的修订，复制条件会新建一轮。</p>
    <p v-else-if="tab==='legacy'" class="sub">恢复尚未导入的完整测算，含未出报告的记录。保留原文件，不调用模型。已恢复的任务请到「交互任务」查找。</p>
    <p v-else-if="tab==='reports'" class="sub">每轮分别归档。{{skipped?skipped+' 份旧记录缺少完整核验字段，未列入本表。':''}}</p>
    <p v-else class="sub">独立企业研究只列最近 100 项。</p>
    <p v-if="error" role="alert">{{error}}</p>
    <p v-if="tab==='studies'&&studyError" role="alert">企业研究列表暂不可用，请刷新重试。</p>
    <p v-else-if="!count">暂无匹配记录。<button class="link" @click="reset">清除筛选</button></p>
    <div v-else class="scroll">
      <table v-if="tab==='tasks'">
        <thead><tr><th>企业与任务</th><th>最近更新</th><th>模式</th><th>当前状态</th><th>操作</th></tr></thead>
        <tbody><tr v-for="r in tasks" :key="r.id">
          <td><button class="link" @click="emit('go','home',r.id)">湖南裕能 · 任务总览</button><small>{{r.id}}</small></td>
          <td>{{r.updated.replace('T',' ')}}</td><td>{{r.test?'接口测试':r.model}}</td>
          <td><span class="badge" :class="{amber:r.phase!=='done'}">{{status(r)}}</span></td>
          <td><button class="link" @click="emit('go',nextPage(r),r.id)">{{r.phase==='done'?'查看成果':'继续任务'}}</button>
            <button v-if="r.status==='waiting'" class="link" @click="emit('go',nextPage(r),r.id,'v'+r.rev)">只读回看</button>
            <button class="link" @click="emit('go','new',r.id)">复制条件</button></td>
        </tr></tbody>
      </table>
      <table v-else-if="tab==='legacy'"><tbody>
        <tr v-for="x in legacy" :key="x.run"><td>{{stampText(x.stamp)}} · 湖南裕能<small>{{x.run}}</small></td>
          <td>{{x.model}}</td><td><button class="link" :disabled="!!recovering" @click="recover(x.run)">恢复测算 →</button></td></tr>
      </tbody></table>
      <table v-else-if="tab==='reports'">
        <thead><tr><th>企业与任务编号</th><th>执行时间</th><th>指定状态</th><th>引用通过</th><th>会计</th><th>操作</th></tr></thead>
        <tbody><tr v-for="r in archives" :key="r.stamp"><td>{{r.company}}<small>{{r.task}}</small></td>
          <td>{{stampText(r.stamp)}}</td><td>{{r.online?'AI 在线':'离线'}} · {{mode(r)}}</td><td>{{r.anchors}}</td>
          <td>{{r.relations?r.relations+' 条关系':r.multi?'未新增':'期货回归'}}</td>
          <td><button class="link" @click="emit('go','report',r.stamp)">查看报告 →</button></td></tr></tbody>
      </table>
      <table v-else><tbody>
        <tr v-for="x in research" :key="x.task_id"><td>{{x.company_name}}<small>{{x.task_id}}</small></td>
          <td>{{x.run_mode==='demo'?'演示':'企业研究'}}</td><td>{{x.status}}</td>
          <td><button class="link" @click="emit('go','research','',x.task_id)">继续研究 →</button></td></tr>
      </tbody></table>
    </div>
  </section>
</main>
</template>
<style scoped>
.tabs{display:flex;flex-wrap:wrap;gap:8px 22px}
.tabs button[aria-pressed=true]{font-weight:650;color:var(--accent);border-color:currentColor}
.filters input,.filters select{width:auto;max-width:100%;margin:0;color:inherit;background:white;border:1px solid #c5d4df;border-radius:6px;font:inherit;padding:8px}
.filters label{display:flex;align-items:center;gap:8px;font-size:13px}
.link+.link{margin-left:14px}
@media(max-width:760px){
  table,tbody,td,tr{display:block;white-space:normal;overflow-wrap:anywhere;text-align:left}
  thead{display:none}tr{padding:12px 0;border-bottom:1px solid var(--line)}td{border:none;padding:4px 0}
}
</style>
