<script setup lang="ts">
import {computed,onMounted,onUnmounted,ref,nextTick} from 'vue';
import {request,stampText,type Detail,type Archive} from './desk';
import TaskView from './TaskView.vue';
import {status,nextPage,locked,type Settings,type Task,type TaskRow,type Legacy} from './tasks';
import AnalysisPane from './AnalysisPane.vue';
import ArchiveView from './ArchiveView.vue';
import StartPage from './StartPage.vue';
import HistoryPage from './HistoryPage.vue';
import NewTask from './NewTask.vue';
import CaseShelf from './CaseShelf.vue';
import './workspace.css';

const sections=computed(()=>current.value?[
 {name:'工作空间',items:['start','archive']},
 {name:'当前任务',items:['home','risk','derivative','plans']},
 {name:'交付与复核',items:['report','ledger','trace']},
 {name:'RiskCase 分析台',items:['ranalyze','rproducts','rmanage','rsettings']},
 {name:'参考资料',items:['cases']}]:[
 {name:'工作空间',items:['start','new','cases','archive']},
 {name:'RiskCase 分析台',items:['ranalyze','rproducts','rmanage','rsettings']},
 {name:'帮助与研究',items:['guide','research']}]);
const labels:Record<string,string>={start:'工作台首页',new:'创建任务',guide:'使用指南',home:'任务总览',archive:'历史记录',research:'企业研究',risk:'风险识别',plans:'方案比较',report:'风险管理报告',ledger:'套期会计',trace:'来源追溯',derivative:'方案测算',reports:'全部报告与提交',accounting:'独立演示库',cases:'企业案例库',edit:'编辑报告',ai:'AI 研究稿',verify:'核查中心',review:'审核与版本',book:'本轮账簿',rproducts:'产品中心',ranalyze:'风险分析台',rmanage:'案例库管理',rsettings:'设置'};
const icons:Record<string,string>={
start:'M3 10 12 3 21 10v11H3z M9 21v-8h6v8',
new:'M4 4h16v16H4z M8 12h8m-4-4v8',
guide:'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0 M9 9a3 3 0 1 1 4 3l-1 1v1m0 3v.1',
home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
archive:'M3 6h7l2 2h9v12H3z M7 12h10M7 16h6',research:'M3 20h18M5 20V7l10-4v17m0-10h5v10M9 9h2m-2 4h2',
risk:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6z M12 8v4m0 4v.1',
plans:'M3 20h18M6 16v-6m6 6V4m6 12V7',report:'M5 3h10l4 4v14H5z M14 3v5h5M9 12h6M9 16h5',
ledger:'M5 3h14v18H5z M9 7h6M9 11h1m4 0h1m-6 4h1m4 0h1',
trace:'M3 12a9 9 0 1 0 2-6L3 9m0-5v5h5 M12 7v5l4 2',
derivative:'M2 12h5l3-8 4 16 3-8h5',reports:'M12 4H4v16h16v-8M10 14l1-4 8-8 3 3-8 8z',
accounting:'M3 4h18v16H3z M3 10h18M10 10v10M15 15h2',
cases:'M3 4h7l2 2 2-2h7v15h-7l-2 2-2-2H3zM12 6v15',
rproducts:'M4 4h16v16H4z M8 8h8m-8 4h8m-8 4h5',
rmanage:'M3 6h7l2 2h9v12H3z M7 12h10M7 16h6',
rsettings:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M3 12h2m14 0h2M12 3v2m0 14v2',
ranalyze:'M4 20V10m5 10V4m5 16v-7m5 7V8'};
const page=ref('start'),current=ref(''),archives=ref<Archive[]>([]);
const detail=ref<Detail>(),error=ref(''),busy=ref(true),skipped=ref(0),newStamp=ref('');
const access=ref<HTMLDialogElement>(),compact=ref(false);
const host='http://127.0.0.1:';
// RiskCase 模块走 localhost：与用户在 :3000 顶层的登录态（localStorage）同源共享
const riskcaseHost='http://localhost:';
type Surface={src:string;page:string;stamp:string};
const frames=ref<Record<string,Surface>>({}),frame=ref('');
const reportPages=['report','edit','review','verify','ai','reports'];
const ledgerPages=['ledger','book','accounting'];
const group=computed(()=>reportPages.includes(page.value)?'report':ledgerPages.includes(page.value)?'ledger':page.value);
const task=ref<Task>(),tasks=ref<TaskRow[]>([]),legacy=ref<Legacy[]>([]);
const copySource=ref<Settings>(),targetKey=ref('');
const tabs=computed(()=>busy.value||error.value||task.value?[]:group.value==='report'?reportPages:group.value==='ledger'?ledgerPages:[]);
const tabLabel:Record<string,string>={report:'归档原件',ledger:'套期关系与凭证'};
const hasBook=computed(()=>detail.value?.files.includes('accounting')||currentRow.value?.relations);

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
const frameUrl=computed(()=>frames.value[frame.value]?.src);
const currentRow=computed(()=>archives.value.find(row=>row.stamp===current.value));
const isTask=computed(()=>['home','risk','plans','report','ledger','trace','book','review','edit','verify','ai','derivative'].includes(page.value));
// v37：RiskCase 分析台页面——切换时不丢失任务上下文（侧边栏保持任务态布局）
const isRCPage=computed(()=>['ranalyze','rproducts','rmanage','rsettings'].includes(page.value));
let revision=0;
let poll:ReturnType<typeof setTimeout>;
function navigate(where:string,stamp=current.value,extra=''){

 const route=[where,stamp,extra].map(encodeURIComponent).join('/');
 if(location.hash==='#'+route)void open();else location.hash=route;
}
async function refresh(){
 const res=await request<{items:Archive[];skipped:number;tasks?:TaskRow[];legacy?:Legacy[]}>('archive');
 tasks.value=res.tasks||[];legacy.value=res.legacy||[];
 archives.value=res.items;skipped.value=res.skipped;
}
function globalGo(where:string,id='',target=''){
 navigate(where,id,target);
}
function taskGo(where:string,version?:number){
 const rev=version??(task.value?.readonly?task.value.rev:undefined);
 navigate(where,current.value,rev?'v'+rev:'');
}
function duplicate(){
 taskGo('new');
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
 clearTimeout(poll);task.value=undefined;copySource.value=undefined;
 const turn=++revision;
 error.value='';busy.value=true;frame.value='';current.value='';
 window.scrollTo(0,0);
 try{
 const [key,id,target='']=location.hash.substring(1).split('/').map(decodeURIComponent);
 page.value=Object.hasOwn(labels,key)?key:'start';
 targetKey.value=target;
 const oldForm=key==='derivative'&&(target.startsWith('new-')||id==='pending');
 if(oldForm)page.value='new';
 if(isTask.value&&!id)page.value='start';
 if(isTask.value||page.value==='cases')current.value=id||'';
 if(isRCPage.value&&id)current.value=id;
 if(!current.value)detail.value=undefined;
 if(page.value==='start'||page.value==='guide')return;
 if(page.value==='new'){
   if(id&&!oldForm){
     if(!/^V3-[0-9a-f-]+$/.test(id))throw Error('复制来源无效');
     const version=/^v[0-9]+$/.test(target)?'?version='+target.slice(1):'';
     const source=await request<Task>('tasks/'+id+version);
     if(turn!==revision)return;
     if(source.id!==id)throw Error('复制来源与任务不一致');
     copySource.value=source.settings;
   }
   return;
 }
 if(page.value==='archive'){await refresh();return}
 if(page.value==='cases'&&!current.value){
  // v36：无任务态案例库与 RiskCase 模块同源呈现（卡片可进企业 Wiki）
  const rcSrc=riskcaseHost+'3000/companies?embed=1';
  frames.value[rcSrc]??={src:rcSrc,page:'cases',stamp:''};frame.value=rcSrc;return;
 }
 if(current.value.startsWith('V3-')){
   if(!/^V3-[0-9a-f-]+$/.test(current.value))throw Error('无效任务编号');
   detail.value=undefined;
   await updateTask(turn,current.value,/^v[0-9]+$/.test(target)?target.slice(1):'');
   return;
 }
 if(detail.value?.stamp!==current.value||page.value==='ledger')detail.value=undefined;
 if(isTask.value){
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

 // RiskCase 分析台（v36）：完整分析流 / 15 家案例库 / 产品中心——内嵌模块原生页面，仅增量不改下游
 case 'ranalyze':src=riskcaseHost+'3000/analyze?embed=1';break;
 case 'rproducts':src=riskcaseHost+'3000/products?embed=1';break;
 case 'rmanage':src=riskcaseHost+'3000/library?embed=1';break;
 case 'rsettings':src=riskcaseHost+'3000/settings?embed=1';break;
 case 'rproducts':src=riskcaseHost+'3000/products';break;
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
   if(!archives.value.some(r=>r.stamp===stamp))throw Error('新归档尚未通过核验，请在历史记录中刷新。');
   if(isActive&&turn===revision&&page.value==='derivative')navigate('report',stamp);
   else newStamp.value=stamp;
 }catch(e){error.value=(e as Error).message}
}
function message(event:MessageEvent){
 if(event.data?.type==='riskcase-new'&&event.origin==='http://localhost:3000'){navigate('new','','sample');return}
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
 if(['start','archive','new','guide','research'].includes(key)){globalGo(key);return}
 if(locked(task.value,key))return;
 const owner=currentRow.value?.workbench;
 if(owner&&['home','risk','plans','derivative','report','ledger','trace','cases'].includes(key))navigate(key,owner);
 else if(task.value)taskGo(key);
 else navigate(key);
}
function closeFrame(){
 if(!window.confirm('确定关闭当前专业页面？请先保存尚未提交的内容。'))return;
 delete frames.value[frame.value];navigate(current.value?'home':'start');
}
onMounted(()=>{window.addEventListener('message',message);window.addEventListener('hashchange',open);void open()});
onUnmounted(()=>{clearTimeout(poll);revision++;window.removeEventListener('message',message);window.removeEventListener('hashchange',open)});
</script>
<template>
<div class="desk" :class="{compact}">
 <aside><div class="brand"><svg width="33" height="38" viewBox="0 0 34 38" aria-hidden="true"><path d="M17 1 33 7V17Q33 29 17 37 1 29 1 17V7Z" fill="#22bea7"/><path d="M17 5 29 10V17Q29 26 17 33Z" fill="#128d82"/><path d="M7 21 14 15 19 19 27 11M21 11H27V17" fill="none" stroke="white" stroke-width="2.6" stroke-linejoin="round"/></svg><span>企业智能风险<br>管理系统 · V3</span></div>
 <select class="mobile-nav" aria-label="切换工作页面" :value="group" @change="selectPage(($event.target as HTMLSelectElement).value)">

 <optgroup v-for="g in sections" :key="g.name" :label="g.name"><option v-for="k in g.items" :key="k" :value="k" :disabled="!!locked(task,k)">{{labels[k]}}</option></optgroup></select>
 <nav aria-label="工作台导航"><template v-for="g in sections" :key="g.name"><small>{{g.name}}</small>
 <button v-for="k in g.items" :key="k" :aria-current="group===k?'page':undefined" :disabled="!!locked(task,k)" :title="locked(task,k)||labels[k]" :aria-label="labels[k]" @click="selectPage(k)">
 <svg viewBox="0 0 24 24" aria-hidden="true"><path :d="icons[k]"/></svg><span>{{labels[k]}}</span></button>
 </template></nav><button class="fold" @click="compact=!compact">{{compact?'展开':'收起导航　‹'}}</button></aside>
 <div class="workspace" :class="{immersive:frameUrl}">
 <header><div class="crumb"><button @click="globalGo('start')">{{current?'← 返回首页':'企业工作台'}}</button><span class="slash">/</span><b>{{labels[group]}}</b>
 <span v-if="page==='reports'||page==='accounting'" class="scope independent">{{page==='reports'?'跨任务报告库':'独立演示数据'}}</span>
 <span v-else-if="task" class="scope">{{task.model}} · {{task.readonly?'历史快照':status(task)}}</span>
 <span v-else-if="page==='derivative'&&detail&&!detail.policy" class="scope">湖南裕能 · 新仿真</span>
 <span v-else-if="isTask&&detail" class="scope" :title="detail.company+' · '+current">{{detail.company.replace('新能源电池材料股份有限公司','')}} · {{stampText(current)}}{{page==='derivative'?' · 复用条件':''}}</span></div>
 <div class="actions"><span class="badge">本机环境</span>
  <button v-if="current" class="line" @click="globalGo('archive')">切换任务</button>
  <button v-if="!['start','new'].includes(page)" class="primary" @click="globalGo('new')">＋ 创建任务</button>
 </div></header>
 <div v-if="currentRow?.workbench&&!task" class="notify">正在查看归档版本 · {{stampText(current)}} <button @click="navigate('home',currentRow.workbench)">返回所属任务 →</button></div>
 <div v-if="newStamp&&current"  class="notify">新报告已归档 <button @click="navigate('report',newStamp)">查看交付物 →</button></div>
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
 <main v-if="busy||error"><section role="status">{{error||'正在核对任务与交付物…'}} <button v-if="error" class="line" @click="globalGo('archive')">返回历史记录</button></section></main>
 <TaskView v-else-if="task" :key="[task.id,task.rev,page,task.readonly].join('-')" :t="task" :page="page"
 @go="taskGo" @reload="where=>navigate(where||'home',current)" @copy="duplicate" @open="(where,stamp)=>navigate(where,stamp)"/>
 <StartPage v-else-if="page==='start'" @go="globalGo"/>
 <HistoryPage v-else-if="page==='archive'" :tasks="tasks" :legacy="legacy" :archives="archives" :skipped="skipped" :initial="targetKey" @go="globalGo"/>
 <NewTask v-else-if="page==='new'" :key="targetKey" :sample="targetKey==='sample'" :copy="copySource" @go="globalGo"/>
 <main v-else-if="page==='guide'" class="guide">
   <h1>使用指南</h1>
   <section>
     <h2>第一次使用，建议先做一次离线仿真</h2>
     <h3>1　选择起点</h3><p>在企业案例库找到湖南裕能，点击「用此案例新建」。其他企业档案供研究比对，暂未配备完整测算台账。</p>
     <h3>2　核对条件</h3><p>保留默认预算或按需调整。离线使用本地计算与规则写作。AI 在线模式需要配置 DeepSeek，测试连接和发起分析可能计费。</p>
     <h3>3　逐步审核</h3><p>点击「开始风险识别」才会创建任务。检查各期方向与敞口，确认后测算。比较候选方案，选择仅比较或指定方案，再生成报告草稿。可填写意见并退回上一步。</p>
     <h3>4　归档与复核</h3><p>核对草稿并通过审核后归档。指定新增套期关系时可继续会计演练。在来源追溯中核对输入和模型调用。</p>
     <div class="actions"><button class="primary" @click="globalGo('new')">创建任务</button><button class="line" @click="globalGo('cases')">浏览案例库</button></div>
   </section>
   <section><h2>找回工作进度</h2><p>历史记录保留已提交的任务。继续任务可处理当前阶段，时间线可回看旧修订。复制条件可另开一轮。V2 历史测算可单独恢复，归档报告按执行时间查看。</p>
     <button class="link" @click="globalGo('archive')">打开历史记录 →</button></section>
   <section><h2>独立工具</h2><p>这些工具分别使用自己的资料和工作副本，独立演示账簿与本轮测算无关。</p>
     <div class="actions"><button v-for="k in ['research','reports','accounting']" :key="k" class="line" @click="globalGo(k)">{{labels[k]}} ↗</button></div></section>
 </main>
 <main v-else-if="detail&&!frameUrl&&page!=='derivative'&&page!=='cases'">
  <ArchiveView :key="detail.stamp" :data="detail" :page="page" v-model:period="periods[current]" @go="(k,id)=>navigate(k,current,id)"/>
 </main>
 <main v-if="!busy&&!error&&page==='cases'&&current"><CaseShelf :in-task="!!current" @go="globalGo"/></main>
 <KeepAlive :max="6">
  <AnalysisPane v-if="!task&&!busy&&!error&&detail&&page==='derivative'" :key="current" :source="detail" @created="id=>navigate('risk',id)" @archived="archived"/>
 </KeepAlive>
 <iframe v-for="(item,id) in frames" v-show="frame===id" :key="id" :ref="el=>register(String(id),el)"
  :name="'riskdesk:'+item.page+':'+item.stamp" :src="item.src" @load="activate(String(id))" :title="labels[item.page]"></iframe>
 </div>
 <dialog ref="access"><div class="flex"><h2>本机仿真账号</h2><button class="close" aria-label="关闭" @click="access?.close()">×</button></div>
 <p v-if="page==='book'">已默认选择会计账号，点击登录即可。可切换至复核员或审计员。管理员请选择手动登录。</p>
 <p v-else>已默认选择复核员账号，点击登录即可打开复核稿。进入编辑台后点击「申请编辑」。</p>
 <p>手动登录时可从项目文件夹读取本机密码。</p><code>runtime/workbench/local-access.txt</code>
 <p class="mt-2">RiskCase 分析台账号统一为 <b>admin</b>（首次在内嵌页登录一次即可）。</p></dialog>

</div>
</template>
