<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,nextTick} from 'vue';
import {request,mode,stampText,type Detail,type Study,type Archive,type Case} from './desk';
import TaskView from './TaskView.vue';
import {status,nextPage,submit,type Task,type TaskRow,type Legacy} from './tasks';
import AnalysisPane from './AnalysisPane.vue';
import ArchiveView from './ArchiveView.vue';
import './workspace.css';

const sections=[
 {name:'工作空间',items:['home','archive']},
 {name:'风险分析',items:['risk','derivative','plans']},
 {name:'交付与复核',items:['report','ledger','trace']},
 {name:'研究与资料',items:['research','cases']}];
const labels:Record<string,string>={home:'任务总览',archive:'任务档案',research:'企业研究',risk:'风险识别',plans:'方案比较',report:'风险管理报告',ledger:'套期会计',trace:'来源追溯',derivative:'方案测算',reports:'全部报告与提交',accounting:'独立演示库',cases:'企业案例库',edit:'编辑报告',ai:'AI 研究稿',verify:'核查中心',review:'审核与版本',book:'本轮账簿'};
const icons:Record<string,string>={
home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
archive:'M3 6h7l2 2h9v12H3z M7 12h10M7 16h6',research:'M3 20h18M5 20V7l10-4v17m0-10h5v10M9 9h2m-2 4h2',
risk:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6z M12 8v4m0 4v.1',
plans:'M3 20h18M6 16v-6m6 6V4m6 12V7',report:'M5 3h10l4 4v14H5z M14 3v5h5M9 12h6M9 16h5',
ledger:'M5 3h14v18H5z M9 7h6M9 11h1m4 0h1m-6 4h1m4 0h1',
trace:'M3 12a9 9 0 1 0 2-6L3 9m0-5v5h5 M12 7v5l4 2',
derivative:'M2 12h5l3-8 4 16 3-8h5',reports:'M12 4H4v16h16v-8M10 14l1-4 8-8 3 3-8 8z',
accounting:'M3 4h18v16H3z M3 10h18M10 10v10M15 15h2',
cases:'M3 4h7l2 2 2-2h7v15h-7l-2 2-2-2H3zM12 6v15'};
const page=ref('home'),current=ref(''),archives=ref<Archive[]>([]),cases=ref<Case[]>([]),studies=ref<Study[]>([]);
const detail=ref<Detail>(),error=ref(''),busy=ref(false),search=ref(''),skipped=ref(0),newStamp=ref('');
const access=ref<HTMLDialogElement>(),modal=ref<HTMLDialogElement>(),compact=ref(false);
const host='http://127.0.0.1:';
type Surface={src:string;page:string;stamp:string};
const frames=ref<Record<string,Surface>>({}),frame=ref('');
const reportPages=['report','edit','review','verify','ai','reports'];
const ledgerPages=['ledger','book','accounting'];
const group=computed(()=>reportPages.includes(page.value)?'report':ledgerPages.includes(page.value)?'ledger':page.value);
const task=ref<Task>(),tasks=ref<TaskRow[]>([]),legacy=ref<Legacy[]>([]);
const filterMode=ref('all'),copySource=ref<Detail>();
const visibleTasks=computed(()=>tasks.value.filter(r=>(filterMode.value==='all'||(filterMode.value==='online')===r.online)&&
  ['湖南裕能',r.created,r.id,r.model,status(r)].join(' ').includes(search.value)));
const tabs=computed(()=>task.value?[]:group.value==='report'?reportPages:group.value==='ledger'?ledgerPages:[]);
const tabLabel:Record<string,string>={report:'归档原件',ledger:'套期关系与凭证'};
const hasBook=computed(()=>detail.value?.files.includes('accounting')||currentRow.value?.relations);
const draft=ref(''),resume=ref('home');
const ledgerSource=ref('');
const externalUrl=computed(()=>page.value==='book'?ledgerSource.value:frameUrl.value);
const periods=ref<Record<string,number>>({});
const nodes=new Map<string,HTMLIFrameElement>();
function register(id:string,node:unknown){
 if(node instanceof HTMLIFrameElement)nodes.set(id,node);else nodes.delete(id);
}
function activate(id:string,returning=false){
 const surface=frames.value[id];
 if(!surface||id!==frame.value)return;
 const target=location.hash.split('/')[2]||'';
 nodes.get(id)?.contentWindow?.postMessage({type:'desk-activate',stamp:surface.stamp,
   returning,target:decodeURIComponent(target)},new URL(surface.src,location.href).origin);
}
const filtered=computed(()=>archives.value.filter(a=>[a.company,a.task,a.stamp,mode(a)].join(' ').toLowerCase().includes(search.value.toLowerCase())));
const frameUrl=computed(()=>frames.value[frame.value]?.src);
const currentRow=computed(()=>archives.value.find(row=>row.stamp===current.value));
const isTask=computed(()=>['home','risk','plans','report','ledger','trace','book','review','edit','verify','ai','derivative'].includes(page.value));
let revision=0;
let poll:ReturnType<typeof setTimeout>;
function navigate(where:string,stamp=current.value,extra=''){
 if(modal.value?.open)modal.value.close();
 const route=[where,stamp,extra].map(encodeURIComponent).join('/');
 if(location.hash==='#'+route)void open();else location.hash=route;
}
async function refresh(){
 const res=await request<{items:Archive[];skipped:number;tasks?:TaskRow[];legacy?:Legacy[]}>('archive');
 tasks.value=res.tasks||[];legacy.value=res.legacy||[];
 archives.value=res.items;skipped.value=res.skipped;
}
async function recover(run:string){
 try{navigate('derivative',await submit({action:'restore',run}))}
 catch(e){error.value=(e as Error).message}
}
function taskGo(where:string,version?:number){
 const rev=version??(task.value?.readonly?task.value.rev:undefined);
 navigate(where,current.value,rev?'v'+rev:'');
}
function duplicate(){
 const r=task.value!.settings;
 copySource.value={policy:{objective:r.objective,premium_budget_cny:r.premium,incremental_liquidity_budget_cny:r.liquidity,
 max_coverage:r.coverage,allow_short_options:r.short_options,allow_path_options:r.path_options},
 summary:{model_status:r.garch?'READY':'DISABLED'}} as unknown as Detail;
 navigate('derivative','','new-copy-'+Date.now());
}
async function updateTask(turn:number,id:string,version=''){
 const t=await request<Task>('tasks/'+id+(version?'?version='+version:''));
 if(turn!==revision)return;
 if(t.id!==id)throw Error('任务编号不符');
 const previous=task.value;
 task.value=t;
 if(['queued','running'].includes(t.status)){
   poll=setTimeout(()=>updateTask(turn,id).catch(e=>{if(turn===revision)error.value=e.message}),1600);
 }else if(previous&&previous.id===id&&previous.status!=='waiting'&&t.status==='waiting'&&
   !['cases','trace','home'].includes(page.value)&&page.value!==nextPage(t))navigate(nextPage(t),id);
}
async function open(){
 clearTimeout(poll);task.value=undefined;draft.value='';
 const turn=++revision;
 error.value='';busy.value=true;frame.value='';
 window.scrollTo(0,0);
 try{
 const [key,id,target]=location.hash.substring(1).split('/').map(decodeURIComponent);
 page.value=Object.hasOwn(labels,key)?key:'home';
 if(!archives.value.length||page.value==='archive'||(!id&&page.value==='home'))await refresh();
 if(turn!==revision)return;
 const fresh=page.value==='derivative'&&target?.startsWith('new-');
 current.value=fresh?'pending':id||tasks.value.find(t=>!t.test)?.id||'';
 if(!fresh&&current.value==='pending'&&isTask.value){
   detail.value=undefined;
   if(page.value==='derivative')draft.value='new-pending';
   return;
 }
 if(current.value.startsWith('V3-')&&(isTask.value||page.value==='cases')){
   detail.value=undefined;
   if(page.value==='cases'){search.value='';cases.value=await request<Case[]>('cases')}
   if(turn!==revision)return;
   await updateTask(turn,current.value,/^v[0-9]+$/.test(target)?target.slice(1):'');
   return;
 }

 if(detail.value?.stamp!==current.value||page.value==='ledger')detail.value=undefined;
 if(page.value==='archive'){
   resume.value=['risk','plans','derivative','report','ledger','trace'].includes(target)?target:'home';
   search.value='';studies.value=await request<Study[]>('research');return
 }
 if(page.value==='cases'){search.value='';cases.value=await request<Case[]>('cases');return}
 draft.value=page.value==='derivative' && target?.startsWith('new-')?target:'';
 if(isTask.value&&!draft.value){
   if(!current.value)return;
   if(!currentRow.value||page.value==='ledger')await refresh();
   if(turn!==revision)return;
   if(!currentRow.value)throw Error('未找到该轮归档，请重新选择任务。');
   if(!detail.value){
    const d=await request<Detail>('archive/'+current.value);
    if(d.stamp!==current.value&&turn===revision)throw Error('归档与当前任务不匹配。');
    if(turn!==revision)return;
    detail.value=d;
   }
   if(current.value===newStamp.value)newStamp.value='';
 }
 let src='';
 switch(page.value){
 case 'research':src='/research'+(target?'?task='+encodeURIComponent(target):'');break;

 case 'reports':src=host+'8791/';break;
 case 'accounting':src=host+'8792/';break;
 case 'ai':case 'edit':case 'verify':case 'review':
  src=host+'8791/desk/'+current.value+(page.value==='review'?'':'?mode='+page.value);break;
 case 'book':{
  if(!detail.value?.files.includes('accounting'))throw Error('本轮未创建账簿。');
  const {port}=await request<{port:number}>('archive/'+current.value+'/ledger',true);
  if(turn!==revision)return;
  const assistant=target?.startsWith('assistant:');
  const relation=detail.value.summary.accounting.relations?.find(x=>x.relation_id===(assistant?target.slice(10):target));
  src=host+port+'/?workbench='+current.value+'#/'+(relation?'relation/'+encodeURIComponent(relation.relation_id)+'/effectiveness'+(assistant?'/assistant':''):'relations');
  ledgerSource.value=src;
  break;
 }}
 if(src){
  const id=page.value==='book'?src.split('#')[0]:src;
  const exists=!!frames.value[id];
  frames.value[id]??={src,page:page.value,stamp:current.value};
  frame.value=id;
  if(exists)await nextTick(()=>activate(id,true));
 }
 }catch(e){if(turn===revision)error.value=(e as Error).message}
 finally{if(turn===revision)busy.value=false}
}
async function archived(stamp:string,isActive:boolean){
 const turn=revision;
 if(!/^\d{8}-\d{6}-\d{6}$/.test(stamp))return;
 try{
   await refresh();
   if(!archives.value.some(r=>r.stamp===stamp))throw Error('新归档尚未通过核验，请在任务档案中刷新。');
   if(isActive&&turn===revision&&page.value==='derivative')navigate('report',stamp);
   else newStamp.value=stamp;
 }catch(e){error.value=(e as Error).message}
}
function message(event:MessageEvent){
 const surface=frames.value[frame.value];
 if(!surface||event.source!==nodes.get(frame.value)?.contentWindow||
    event.origin!==new URL(surface.src,location.href).origin)return;
 const data=event.data;
 if(data?.type==='desk-report'&&['review','edit','verify','ai'].includes(surface.page)
    &&['review','edit','verify','reports'].includes(data.page)&&data.stamp===current.value){
   navigate(data.page,current.value,typeof data.block==='string'?data.block:'');
 }
}
function selectPage(key:string){
 if (draft.value&&['risk','plans','report','ledger','trace','home','derivative'].includes(key)){
   navigate(key,'pending');return
 }
 const owner=currentRow.value?.workbench;
 if(owner&&['home','risk','plans','derivative','report','ledger','trace','cases'].includes(key))navigate(key,owner);
 else if(task.value)taskGo(key);
 else navigate(key);
}
function closeFrame(){
 if(!window.confirm('确定关闭当前专业页面？请先保存尚未提交的内容。'))return;
 delete frames.value[frame.value];navigate('home');
}
onMounted(()=>{window.addEventListener('message',message);window.addEventListener('hashchange',open);void open()});
onUnmounted(()=>{clearTimeout(poll);revision++;window.removeEventListener('message',message);window.removeEventListener('hashchange',open)});
</script>
<template>
<div class="desk" :class="{compact}">
 <aside><div class="brand"><svg width="33" height="38" viewBox="0 0 34 38" aria-hidden="true"><path d="M17 1 33 7V17Q33 29 17 37 1 29 1 17V7Z" fill="#22bea7"/><path d="M17 5 29 10V17Q29 26 17 33Z" fill="#128d82"/><path d="M7 21 14 15 19 19 27 11M21 11H27V17" fill="none" stroke="white" stroke-width="2.6" stroke-linejoin="round"/></svg><span>企业智能风险<br>管理系统 · V3</span></div>
 <select class="mobile-nav" aria-label="切换工作页面" :value="group" @change="selectPage(($event.target as HTMLSelectElement).value)">

 <optgroup v-for="g in sections" :key="g.name" :label="g.name"><option v-for="k in g.items" :key="k" :value="k">{{labels[k]}}</option></optgroup></select>
 <nav aria-label="工作台导航"><template v-for="g in sections" :key="g.name"><small>{{g.name}}</small>
 <button v-for="k in g.items" :key="k" :aria-current="group===k?'page':undefined" :title="labels[k]" :aria-label="labels[k]" @click="selectPage(k)">
 <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="icons[k]"/></svg><span>{{labels[k]}}</span></button>
 </template></nav><button class="fold" @click="compact=!compact">{{compact?'展开':'收起导航　‹'}}</button></aside>
 <div class="workspace" :class="{immersive:frameUrl}">
 <header><div class="crumb"><button @click="navigate('home')">企业工作台</button><span class="slash">/</span><b>{{labels[group]}}</b>
 <span v-if="page==='reports'||page==='accounting'" class="scope independent">{{page==='reports'?'跨任务报告库':'独立演示数据'}}</span>
 <span v-else-if="task" class="scope">{{task.model}} · {{task.readonly?'历史快照':status(task)}}</span>
 <span v-else-if="page==='derivative'&&(draft||!detail?.policy)" class="scope">湖南裕能 · 新仿真</span>
 <span v-else-if="isTask&&detail" class="scope" :title="detail.company+' · '+current">{{detail.company.replace('新能源电池材料股份有限公司','')}} · {{stampText(current)}}{{page==='derivative'?' · 复用条件':''}}</span></div>
 <div class="actions"><span class="badge">本机环境</span><button class="line" @click="navigate('archive',current,group)">切换任务</button><button class="primary" @click="modal?.showModal()">＋ 新建任务</button></div></header>
 <div v-if="currentRow?.workbench&&!task" class="notify">正在查看归档版本 · {{stampText(current)}} <button @click="navigate('home',currentRow.workbench)">返回所属任务 →</button></div>
 <div v-if="newStamp"  class="notify">新报告已归档 <button @click="navigate('report',newStamp)">查看交付物 →</button></div>
 <div v-if="tabs.length" class="workflow">
  <div class="switcher" :aria-label="labels[group]" role="group">
   <button v-for="key in tabs" :key="key" :aria-current="page===key?'page':undefined"
    :disabled="(key==='book'&&!hasBook)||(!current&&!['reports','accounting'].includes(key))"
    :title="key==='book'&&!hasBook?'本轮未创建账簿':undefined" @click="navigate(key)">{{tabLabel[key]||labels[key]}}</button>
  </div>
  <div class="utilities" v-if="frameUrl">
   <span v-if="['edit','review','verify','ai','book'].includes(page)" class="badge">工作副本</span>
   <button v-if="page!=='accounting'" @click="access?.showModal()">登录说明</button>
   <a :href="externalUrl" target="_blank" rel="noopener">新窗口 ↗</a>
   <button @click="closeFrame" title="关闭当前工作页">关闭</button>
  </div>
 </div>
 <main v-if="busy||error"><section role="status">{{error||'正在核对任务与交付物…'}} <button v-if="error" class="line" @click="navigate('archive')">返回档案</button></section></main>
 <TaskView v-else-if="task" :key="[task.id,task.rev,page,task.readonly].join('-')" :t="task" :page="page"
 @go="taskGo" @reload="where=>navigate(where||'home',current)" @copy="duplicate" @open="(where,stamp)=>navigate(where,stamp)"/>
 <main v-else-if="page==='archive'">
 <div class="flex"><h1>任务档案</h1><input type="search" v-model.trim="search" placeholder="查找企业、编号或指定状态" aria-label="查找任务"></div>
 <section><div class="flex"><h2>V3 任务与审核 · {{visibleTasks.length}}</h2>
 <div class="seg"><button v-for="(caption,mode) in {all:'全部',online:'AI 在线',offline:'离线'}" :aria-pressed="filterMode===mode" @click="filterMode=mode">{{caption}}</button></div></div>
 <p v-if="!visibleTasks.length">暂无匹配任务。可新建仿真或恢复下方的 V2 测算。</p>
 <div class="scroll" v-else><table><thead><tr><th>企业与任务</th><th>最近更新</th><th>模式</th><th>当前状态</th><th>操作</th></tr></thead>
 <tbody><tr v-for="r in visibleTasks" :key="r.id" :class="{selected:r.id===current}"><td>湖南裕能<small>{{r.id}}</small></td><td>{{r.updated.replace('T',' ')}}</td>
 <td>{{r.test?'接口测试':r.model}}</td><td><span class="badge" :class="{amber:r.phase!=='done'}">{{status(r)}}</span></td>
 <td><button class="link" @click="navigate('home',r.id)">总览</button>　<button class="link" @click="navigate(nextPage(r),r.id)">打开 →</button></td></tr></tbody></table></div></section>
 <section v-if="legacy.length"><h2>V2 历史测算 · 可恢复</h2><p class="sub">按原始时间列出测算，包含未出报告的结果。恢复时保留原文件，不重新调用模型。</p>
 <div class="scroll" style="max-height:280px"><table><tbody><tr v-for="x in legacy.filter(x=>[x.run,x.model,stampText(x.stamp),'湖南裕能'].join(' ').includes(search))" :key="x.run">
 <td>{{stampText(x.stamp)}} · 湖南裕能<small>{{x.run}}</small></td><td>{{x.model}}</td><td><button class="link" @click="recover(x.run)">恢复测算 →</button></td></tr></tbody></table></div></section>
 <section v-if="studies.length"><h2>企业研究 · 最近 100 项</h2>
 <div class="scroll"><table><tbody><tr v-for="x in studies.filter(i=>[i.company_name,i.task_id].join(' ').includes(search))" :key="x.task_id"><td>{{x.company_name}}<small>{{x.task_id}}</small></td><td>{{x.run_mode==='demo'?'演示':'企业研究'}}</td><td>{{x.status}}</td><td><button class="link" @click="navigate('research',current,x.task_id)">继续研究 →</button></td></tr></tbody></table></div></section>
 <section><h2>仿真交付记录 · {{filtered.length}} 份</h2><p class="sub">同一任务的多次执行分别归档。{{skipped?skipped+' 份旧记录缺少完整核验字段，未列入本表。':''}}</p>
 <div class="scroll"><table><thead><tr><th>企业与任务编号</th><th>执行时间</th><th>指定状态</th><th>引用通过</th><th>会计</th><th>操作</th></tr></thead>
 <tbody><tr v-for="r in filtered" :key="r.stamp" :class="{selected:r.stamp===current}"><td>{{r.company}}<small>{{r.task}}</small></td><td>{{stampText(r.stamp)}}</td><td>{{r.online?'AI 在线':'离线'}} · {{mode(r)}}</td><td>{{r.anchors}}</td><td>{{r.relations?r.relations+' 条关系':r.multi?'未新增':'期货回归'}}</td><td><button class="link" @click="navigate(resume,r.stamp)">{{resume==='home'?'打开':labels[resume]}} →</button></td></tr></tbody></table></div></section>
 </main>
 <main v-if="!busy&&!error&&page==='cases'"><div class="flex"><h1>企业案例库</h1><input type="search" v-model="search" placeholder="搜索名称、业务或品种" aria-label="查找案例"></div>
 <section><h2>RiskCase · 本地企业档案</h2><p class="sub">案例供研究比对，不能直接作为本轮企业持仓。</p>
 <div class="scroll"><table><thead><tr><th>企业</th><th>主营业务</th><th>品种</th><th>风险方向</th><th>来源</th></tr></thead><tbody>
 <tr v-for="x in cases.filter(c=>Object.values(c).join(' ').includes(search))" :key="x.company_id"><td>{{x.company_name}}<small>{{x.company_id}}</small></td><td>{{x.main_business}}</td><td>{{x.commodity}}</td><td>{{x.direction_code==='INPUT_COST'?'成本上涨':x.direction_code==='OUTPUT_REVENUE'?'收入下降':x.direction_code}}</td><td>{{x.source_type==='REAL'?'公开转录':'仿真'}}</td></tr></tbody></table></div></section></main>
 <main v-else-if="!task&&!busy&&!error&&!frameUrl&&!['archive','derivative'].includes(page)"><ArchiveView v-if="detail" :key="detail.stamp" :data="detail" :page="page" v-model:period="periods[current]" @go="(k,id)=>navigate(k,current,id)"/>
 <section v-else-if="current==='pending'"><h1>尚未提交风险识别</h1><p>请先确认本次仿真条件。提交后可从任务档案恢复。</p><button class="primary" @click="navigate('derivative','pending')">填写仿真条件</button></section>
 <section v-else><h1>企业风险管理工作台 · V3</h1><p>从分期风险识别开始，逐步审核方案、报告和仿真凭证。已有测算可从任务档案恢复。</p>
 <button class="line" @click="navigate('archive')">查看历史测算</button>　<button class="primary" @click="modal?.showModal()">新建任务</button></section></main>
 <KeepAlive :max="6">
  <AnalysisPane v-if="!task&&!busy&&!error&&page==='derivative'" :key="draft||current" :source="draft.startsWith('new-copy-')?copySource:draft?undefined:detail" @created="id=>navigate('risk',id)" @archived="archived"/>
 </KeepAlive>
 <iframe v-for="(item,id) in frames" v-show="frame===id" :key="id" :ref="el=>register(String(id),el)"
  :name="'riskdesk:'+item.page+':'+item.stamp" :src="item.src" @load="activate(String(id))" :title="labels[item.page]"></iframe>
 </div>
 <dialog ref="access"><div class="flex"><h2>本机仿真账号</h2><button class="close" aria-label="关闭" @click="access?.close()">×</button></div>
 <p v-if="page==='book'">已默认选择会计账号，点击登录即可。可切换至复核员或审计员。管理员请选择手动登录。</p>
 <p v-else>已默认选择复核员账号，点击登录即可打开复核稿。进入编辑台后点击「申请编辑」。</p>
 <p>手动登录时可从项目文件夹读取本机密码。</p><code>runtime/workbench/local-access.txt</code></dialog>
 <dialog ref="modal"><div class="flex"><h2>新建任务</h2><button class="close" aria-label="关闭" @click="modal?.close()">×</button></div>
 <button class="choice" @click="navigate('research')"><b>企业风险研究　→</b><small>独立研究入口，确认企业主体、风险路径与资料缺口。</small></button>
 <button class="choice" @click="navigate('derivative','','new-'+Date.now())"><b>湖南裕能多方案仿真　→</b><small>逐步审核风险、方案、报告，按需演练会计。</small></button>
 <button class="choice" @click="navigate('reports')"><b>从数据包生成报告　→</b><small>提交报告任务，编辑草稿并核查版本。</small></button></dialog>
</div>
</template>
