<script setup lang="ts">
import {computed,ref,watch} from 'vue';
import AnalysisPane from './AnalysisPane.vue';
import PlanHistory from './PlanHistory.vue';
import {caption,status,nextPage,submit,locked,editions,editionLabel,type Task} from './tasks';
import {cny,pct,wan} from './desk';
const props=defineProps<{t:Task;page:string}>();
const emit=defineEmits<{go:[page:string,version?:number];reload:[where?:string];copy:[];open:[page:string,stamp:string]}>();
const actor=ref('本机复核员'),note=ref(''),error=ref(''),sending=ref(false);
const original=props.t.settings;
const cfg=ref({...original,premium:original.premium/10000,liquidity:original.liquidity/10000,
  coverage:Number((original.coverage*100).toFixed(8))});
const initial={...cfg.value};
const adjusted=computed(()=>({...cfg.value,
  premium:cfg.value.premium===initial.premium?original.premium:Math.round(cfg.value.premium*1e6)/100,
  liquidity:cfg.value.liquidity===initial.liquidity?original.liquidity:Math.round(cfg.value.liquidity*1e6)/100,
  coverage:cfg.value.coverage===initial.coverage?original.coverage:cfg.value.coverage/100}));
const previewing=ref(false);
const adjustments=ref<HTMLDetailsElement>();
function prepare(key:'short_options'|'premium'|'liquidity',value:number|boolean){
  if(!adjustments.value||sending.value)return;
  if(changed.value&&!window.confirm('用预览条件替换尚未提交的表单改动？'))return;
  cfg.value={...initial};
  if(key==='short_options')cfg.value.short_options=Boolean(value);
  else cfg.value[key]=Number(value)/10000;
  adjustments.value.open=true;
  jump();
}
const viewKey='v3:inspect:'+props.t.id+':'+props.t.run;
const picked=ref(props.t.selected||sessionStorage.getItem(viewKey)||props.t.result?.recommendation||props.t.result?.reference||'');
const edition=ref(props.t.report_edition||'detailed');
watch(()=>props.t.report_edition,e=>{edition.value=e||'detailed'});
watch(()=>props.t.id,()=>{edition.value=props.t.report_edition||'detailed'});
function inspect(id:string){
  picked.value=id;
  sessionStorage.setItem(viewKey,id);
}
const audit=ref<HTMLElement>();
const jump=()=>audit.value?.scrollIntoView({behavior:'smooth',block:'start'});
const targets=ref<string[]>([]),paragraph=ref(''),text=ref('');
const risk=computed(()=>props.t.risk?.note);
const usage=computed(()=>props.t.usage||props.t.risk?.usage);
const current=computed(()=>nextPage(props.t));
const active=computed(()=>props.page===current.value||(props.page==='plans'&&props.t.phase==='plan'));
const path=computed(()=>'/desk/tasks/'+props.t.id+'/draft?version='+props.t.rev);
const stages=[['risk','风险识别'],['derivative','方案测算'],['report','风险管理报告'],['ledger','套期会计']];
const currentStep=computed(()=>({start:0,risk:0,plan:1,report:2,designation:3,entries:3,done:4} as Record<string,number>)[props.t.phase]);
const changed=computed(()=>JSON.stringify(cfg.value)!==JSON.stringify(initial));
const selected=computed(()=>props.t.result?.options.find(o=>o.id===props.t.selected));
const viewed=computed(()=>props.t.result?.options.find(o=>o.id===picked.value));
const reportFocus=computed(()=>props.t.result?.options.find(o=>o.id===(props.t.result?.recommendation||props.t.result?.reference)));
const tickets=computed(()=>[...props.t.events].reverse());
watch(paragraph,key=>text.value=props.t.paragraphs?.[key]||'');
async function act(action:string){
  if(sending.value)return;
  if(previewing.value && props.t.phase==='plan')return;
  if(action==='returnRisk' && adjustments.value){
    const bad=adjustments.value.querySelector<HTMLInputElement>('input:invalid');
    if(bad){adjustments.value.open=true;bad.reportValidity();return}
  }
  const t=props.t;
  error.value='';
  if(!actor.value.trim()){error.value='请填写复核人';return}
  if(['returnRisk','returnPlan','returnBook','redesign','rewrite','edit'].includes(action)&&!note.value.trim()){
    error.value='请在审核意见中说明原因';return
  }
  const paid=t.online&&(['returnRisk','redesign','rewrite','edit','compare','select'].includes(action)||
    (action==='approve'&&t.phase==='risk')||action==='retry');
  let hint=paid?'本次将继续调用 DeepSeek，可能计费。相关仿真材料及适用的审核意见会发给模型，请勿填写敏感信息。':'';
  if(['compare','select'].includes(action))hint+='\n报告类型：'+editionLabel(edition.value)+'。';
  if(action==='select')hint+='\n确认指定 '+caption(t.result?.options.find(o=>o.id===picked.value))+' 用于本机仿真？';
  if(action==='approve'&&t.phase==='report')hint+='审核通过后将归档当前版本。';
  if(action==='approve'&&t.phase==='entries')hint+='确认已核对本轮关系、计量和全部凭证？';
  if(hint&&!window.confirm(hint))return;
  sending.value=true;
  try{
    await submit({id:t.id,rev:t.rev,actor:actor.value,note:note.value,action,
      ...(['compare','select'].includes(action)?{report_edition:edition.value}:{}),
      ...(action==='select'?{selected:picked.value}:{}),
      ...(action==='returnRisk'?{settings:adjusted.value}:{}),
      ...(action==='rewrite'?{targets:targets.value}:{}),
      ...(action==='edit'?{edits:{[paragraph.value]:text.value}}:{})});
    const after:Record<string,string>={returnRisk:'risk',returnPlan:'derivative',returnBook:'ledger',redesign:'derivative',rewrite:'report',edit:'report',compare:'report',select:'report',skip:'report'};
    emit('reload',action==='approve'?({risk:'derivative',report:'report',designation:'ledger',entries:'ledger'} as Record<string,string>)[t.phase]:after[action]||props.page);
  }catch(e){error.value=(e as Error).message}
  finally{sending.value=false}
}
</script>

<template>
<main class="v3">
 <div class="flex intro"><div><h1>湖南裕能 · 碳酸锂套保</h1>
 <small>{{t.id}}　·　{{t.test?'本机接口测试':t.model}}　·　{{t.legacy?'V2 测算恢复':'V3 交互仿真'}}　·　修订 {{t.rev}}</small></div>
 <div class="actions"><span class="badge" :class="{amber:t.phase!=='done'}">{{status(t)}}</span>
 <button class="line" @click="emit('copy')">复制条件新建</button></div></div>
 <section class="steps">
  <button v-for="([key,title],i) in stages" :key="key" @click="emit('go',key)" :disabled="!!locked(t,key)" :class="{here:page===key}">
    <i class="tile" :class="{grey:i>currentStep,amber:i===currentStep}">{{i<currentStep && (i!==3||t.relations)?'✓':'0'+(i+1)}}</i>
    <span><b>{{title}}</b><small>{{locked(t,key)||(i===currentStep?status(t):i===0&&t.legacy?'V2 沿用':i===3&&!t.relations?'未演练':'已确认')}}</small></span>
  </button>
 </section>
 <section v-if="t.readonly" class="flex"><b>历史快照 · 只读，后续修订请以当前任务为准</b><button class="primary" @click="emit('reload')">返回当前版本</button></section>
 <section v-else-if="t.status==='failed'"><h2>本步未完成</h2><p>{{t.error}}</p>
 <p v-if="t.progress">{{t.progress.stage}} · {{t.progress.attempts}} 次请求</p>
 <div class="actions"><button class="primary" @click="act('retry')">重试本步</button><button v-if="t.phase!=='start'" class="line" @click="act('cancel')">返回上次审核</button>
 <button class="link" @click="emit('reload')">刷新状态</button></div></section>
 <section v-else-if="t.status!=='waiting'" role="status"><h2>{{status(t)}}…</h2>
 <p>{{t.progress?.stage||'任务已保存，可离开页面，稍后从历史记录继续。'}}</p>
 <small v-if="t.progress">{{t.progress.attempts}} 次请求 · {{t.progress.tokens}} Token</small></section>
 <div v-else-if="!active&&t.phase!=='done'" class="flex callout">
  <b>{{status(t)}}</b><button class="primary" @click="emit('go',current)">继续处理 →</button>
 </div>
 <div v-if="active&&t.status==='waiting'&&!t.readonly&&t.phase!=='done'" class="flex callout">
   <span>{{t.phase==='plan'?'测算已保存。查看明细后，可在审核区生成报告。':'本阶段结果已保存，下一步等待人工确认。'}}</span>
   <button class="primary" @click="jump">{{t.phase==='plan'?'审核方案与生成报告 ↓':'前往人工审核 ↓'}}</button>
 </div>
 <p v-if="error" role="alert">{{error}}</p>

 <section v-if="page==='home'&&t.archive&&!t.test" class="flex"><b>本轮已归档 · {{t.archive}}</b><div class="actions">
   <button class="primary" @click="emit('go','report')">打开本轮报告</button>
   <button v-if="t.relations" class="line" @click="emit('go','ledger')">本轮账簿</button>
 </div></section>
 <section v-if="['home','trace'].includes(page)">
  <div class="flex"><h2>本轮业务条件</h2><button class="link" @click="emit('go','trace')">来源与调用记录 →</button></div>
  <div class="figures"><div>权利金上限<strong>{{wan(t.settings.premium)}} <em>万元</em></strong></div>
  <div>新增资金上限<strong>{{wan(t.settings.liquidity)}} <em>万元</em></strong></div>
  <div>每期保护上限<strong>{{pct(t.settings.coverage)}}</strong></div><div>通过约束 / 总候选<strong>{{t.result?t.result.eligible+' / '+t.result.count:'待测算'}}</strong></div></div>
  <p v-if="selected">人工指定 · {{caption(selected)}}</p>
  <p v-else-if="t.draft">仅比较，未指定方案。</p>
 </section>
 <section v-if="['risk','home','cases'].includes(page)&&t.risk">
  <div class="flex"><h2>{{page==='cases'?'本轮案例对照':'RiskCase · 风险识别'}}</h2>
  <button v-if="page!=='cases'" class="link" @click="emit('go','cases')">查看案例库 →</button></div>
  <template v-if="page!=='cases'">
   <p>{{risk?.transmission||t.risk.facts.path||'按冻结仿真台账核对各期定价方向。'}}</p>
   <div class="windows"><div v-for="x in t.risk.facts.windows" :key="x.date"><small>{{x.date}} · {{x.direction}}</small>
    <b>净敞口 {{x.net>0?'+':''}}{{x.net}} 吨</b><span v-if="x.existing!==undefined">　已有保护 {{x.existing}} 吨</span></div></div>
   <p v-if="risk"><b>{{risk.labels.join('、')}}</b>　{{risk.requirement}}</p>
   <div v-if="t.risk.handoff" class="handoff">
    <b>→ 将数据分析包传递给衍生品智能体</b>
    <span class="badge" :class="t.risk.handoff.validated?'ok':'warn'">{{t.risk.handoff.validated?'已交付 · 下游契约校验通过':'契约校验未通过'}}</span>
    <small>包文件 {{t.risk.handoff.file.split('/').pop()}}　SHA256 {{t.risk.handoff.sha256.slice(0,16)}}…　{{t.risk.handoff.validation}}</small>
   </div>
  </template>
  <template v-if="risk">
   <p><b>可借鉴 · {{risk.reference.name}}（{{pct(risk.reference.score)}}）</b>　{{risk.lesson}}</p>
   <p><b>需警惕 · {{risk.caution.name}}（{{pct(risk.caution.score)}}）</b>　{{risk.warning}}</p>
   <p>待核实　{{risk.gap}}</p>
  </template>
  <p class="sub">冻结案例用于研究比对。{{risk?'相似度来自本轮风险包，不能直接推断套保成效。':'本轮没有在线案例研判。'}} 企业资料与仿真假设须分开核对。</p>
 </section>
 <section v-if="page==='cases'&&!t.risk">本轮暂未完成风险识别，下方为独立案例库。</section>
 <section v-if="page==='risk'&&!t.risk">本轮风险材料尚未就绪。</section>
 <template v-if="['derivative','plans'].includes(page)">
  <template v-if="t.result">
   <section class="roles">
    <div><small>程序参照</small><b>{{caption(t.result.options.find(o=>o.id===t.result?.reference))}}</b></div>
    <div><small>{{t.test?'模拟接口':'AI'}} {{t.result.recommendation?'首选':'候选'}}</small><b>{{t.result.advice?caption(t.result.options.find(o=>o.id===t.result?.advice?.candidate)):'离线模式，仅提供量化参照'}}</b>
      <template v-if="t.result.backup"><small>{{t.test?'模拟接口':'AI'}} 备选</small><b>{{caption(t.result.options.find(o=>o.id===t.result?.backup))}}</b></template></div>
    <div><small>人工指定</small><b>{{selected?caption(selected):'未指定'}}</b></div>
   </section>
   <PlanHistory :task="t"/>
   <AnalysisPane class="review-result" :task="t" :compare="page==='plans'" :viewed="picked" @inspect="inspect"
     @preview="previewing=$event" @prepare="prepare"/>
   <button class="link" @click="emit('go',page==='plans'?'derivative':'plans')">{{page==='plans'?'查看合约、敏感度和回放':'单独查看方案比较'}} →</button>
  </template>
  <section v-else>风险识别审核通过后，才会生成本轮候选方案。</section>
 </template>

 <template v-if="page==='report'">
  <section v-if="t.archive" class="flex"><div><h2>本轮报告已归档</h2><p>{{t.archive}} · {{editionLabel(t.report_edition)}} · {{selected?caption(selected):'仅比较，不指定'}}</p></div>
   <a v-if="!t.test&&t.readonly" class="link" :href="'/desk/archive/'+t.archive+'/file/report'" target="_blank" rel="noopener">只读查看归档原件 ↗</a>
   <button v-else-if="!t.test" class="primary" @click="emit('open','report',t.archive)">阅读原件、编辑与复核 →</button></section>
  <section v-else-if="t.draft&&t.status==='waiting'">
   <div class="flex"><h2>报告草稿 · {{editionLabel(t.report_edition)}} · {{t.draft.titles.length}} 章 · 尚未发布</h2><a class="link" :href="path" target="_blank">新窗口阅读 ↗</a></div>
   <p>草稿通过程序校验，等待人工核对。{{selected?'已选 '+caption(selected):'仅比较，未指定方案。'}}</p>
   <iframe title="本轮报告草稿" :src="path"></iframe>
  </section>
  <section v-else><h2>本轮报告尚未生成</h2><p>请在方案测算页审核结果，选择仅生成比较报告或指定方案。系统不会自动打开历史报告。</p>
   <button v-if="t.phase==='plan'" class="primary" @click="emit('go','derivative')">返回测算并生成报告</button></section>
 </template>
 <template v-if="page==='ledger'">
  <section><h2>套期会计 · 本轮演练</h2>
    <p>{{!t.archive?'等待报告完成审核归档。':!t.selected||t.selected==='BASELINE'?'本轮未指定新增套期关系。':t.phase==='done'&&!t.relations?'本轮暂不开展会计演练。':'指定方案 · '+caption(selected)}}</p>
    <p v-if="t.phase==='designation'">请核对指定合约的方向和数量。确认后将建立仿真关系、执行有效性测试并生成待复核凭证。</p>
    <button v-if="t.phase==='designation'" class="link" @click="emit('go','derivative')">核对原始合约 →</button>
    <button v-if="t.phase==='done'&&t.relations&&!t.test&&!t.readonly" class="primary" @click="emit('open','ledger',t.archive!)">查看账簿与会计助手 →</button>
    <button class="link" @click="emit('go','accounting')">独立演示库（与本轮无关）</button>
  </section>
  <section v-for="r in t.relations" :key="r.relationId">
    <h2>{{r.relationId}} · {{r.effectiveness?.conclusion}}</h2>
    <p>工具变动 {{cny(r.measurement.instrumentFV)}} 元　项目变动 {{cny(r.measurement.hedgedPV)}} 元　储备 {{cny(r.measurement.reserve)}} 元</p>
    <div v-for="j in r.journals" class="scroll"><table><thead><tr><th>科目</th><th>借方（元）</th><th>贷方（元）</th></tr></thead>
     <tbody><tr v-for="line in j.lines"><td>{{line.account}}</td><td>{{cny(line.debit)}}</td><td>{{cny(line.credit)}}</td></tr></tbody></table></div>
    <details v-if="r.document"><summary>查看会计备忘录</summary><p class="memo">{{r.document.markdown}}</p></details>
  </section>
 </template>

 <section v-if="t.status==='waiting'&&!t.readonly&&active&&t.phase!=='done'" class="audit" ref="audit">
  <div class="flex"><h2>人工审核 · {{status(t)}}</h2><span class="badge">本机仿真</span></div>
  <template v-if="t.phase==='plan'">
   <p v-if="previewing" role="status" class="callout">当前处于条件预览。请先在方案比较区恢复本轮，或将预设填入重算表单。</p>
   <div class="windows">
    <div><small>确认指定后采用 · 当前查看</small><b>{{caption(viewed)}}</b></div>
    <div><small>仅生成比较报告 · {{t.result?.recommendation?'首选':'程序参照'}}</small><b>{{caption(reportFocus)}}</b></div>
   </div>
   <template v-for="o in (viewed===reportFocus?[viewed]:[viewed,reportFocus])" :key="o?.id">
    <p v-if="o?.metrics?.risk_status==='REVIEW'" class="callout">
     {{o===viewed?'当前查看':'比较报告'}} · 资金需复核。固定压力峰值 {{wan(o.metrics.peak_cny)}} 万元，预算 {{wan(t.settings.liquidity)}} 万元，
     主样本 P95 {{wan(o.metrics.p95_liquidity_cny)}} 万元，超预算频率 {{pct(o.metrics.liquidity_over_budget_frequency)}}。请资金部门核对结算日可用额度。
    </p>
   </template>
   <p class="sub">仅比较或指定不新增时，不建立新套期关系。指定新增方案后，仍需审核归档并确认会计演练。</p>
   <label class="edition">报告类型<select v-model="edition" :disabled="sending"><option v-for="e in editions" :key="e.value" :value="e.value">{{e.label}}</option></select></label>
  </template>
  <label>复核人<input v-model.trim="actor" maxlength="24"></label>
  <label>审核意见（退回或修改时必填）<textarea v-model.trim="note" rows="3" maxlength="600" placeholder="请写明需调整的依据、限制或章节。在线处理时请勿输入敏感信息。"></textarea></label>
  <details v-if="['risk','plan'].includes(t.phase)" ref="adjustments"><summary>补充或调整条件 · 变更后重新审核风险</summary>
   <div class="inputs">
    <label>权利金上限（万元）<input type="number" v-model.number="cfg.premium" min="0" step="0.000001" required></label>
    <label>新增资金上限（万元）<input type="number" v-model.number="cfg.liquidity" min="0" step="0.000001" required></label>
    <label>每期保护上限（%）<input type="number" step="any" v-model.number="cfg.coverage" min="0.000001" max="100" required></label>
    <label>目标<select v-model="cfg.objective"><option value="compare">并列比较</option><option value="protection">降低极端亏损</option><option value="premium">降低权利金</option><option value="liquidity">降低资金峰值</option></select></label>
    <label><input type="checkbox" v-model="cfg.short_options">允许卖出期权</label>
    <label><input type="checkbox" v-model="cfg.path_options">允许路径期权</label>
    <label><input type="checkbox" v-model="cfg.garch">GARCH 补充评估</label>
   </div>
   <button v-if="changed" class="link" @click="cfg={...initial}">撤销表单改动</button>
  </details>
  <template v-if="t.phase==='report'&&t.online">
    <details><summary>按章节退回重写</summary>
      <div class="inputs"><label v-for="(title,i) in t.draft?.titles"><input type="checkbox" v-model="targets" :value="'S'+String(i+1).padStart(2,'0')">{{title}}</label></div>
      <button class="line" :disabled="sending||!targets.length" @click="act('rewrite')">重写所选章节并重新核验</button>
    </details>
    <details><summary>人工编辑研究段 · 保留原始引用</summary>
      <select v-model="paragraph"><option value="">选择段落</option><option v-for="(v,k) in t.paragraphs" :value="k">{{k}} · {{v.slice(0,18)}}…</option></select>
      <textarea v-model="text" rows="6" maxlength="360"></textarea>
      <button class="line" :disabled="sending||!paragraph" @click="act('edit')">保存新草稿并重新核验</button>
    </details>
  </template>
  <p v-if="t.phase==='report'&&!t.online" class="sub">离线稿使用规则排版，可退回调整方案，归档后可在独立编辑副本修订。</p>
  <div class="actions">
    <button v-if="['risk','plan','report'].includes(t.phase)" class="line" :disabled="sending||previewing" @click="act('returnRisk')">{{changed?'提交新条件并重新识别':'退回风险识别'}}</button>
    <button v-if="['report','designation','entries'].includes(t.phase)" class="line" :disabled="sending" @click="act('returnPlan')">退回方案选择</button>
    <template v-if="t.phase==='plan'">
      <button v-if="!t.legacy" class="line" :disabled="sending||changed||previewing" @click="act('redesign')">退回重新设计</button>
      <button class="line" :disabled="sending||changed||previewing" @click="act('compare')">仅生成比较报告</button>
      <button class="primary" :disabled="sending||changed||previewing||!viewed" @click="act('select')">{{picked==='BASELINE'?'确认不新增并生成草稿':'指定当前方案并生成草稿'}}</button>
    </template>
    <template v-else>
      <button v-if="t.phase==='entries'" class="line" :disabled="sending" @click="act('returnBook')">退回套期关系</button>
      <button v-if="t.phase==='designation'" class="line" :disabled="sending" @click="act('skip')">暂不演练</button>
      <button class="primary" :disabled="sending||changed" @click="act('approve')">{{({risk:'确认风险并开始测算',report:'审核通过并归档',designation:'确认关系并生成凭证',entries:'复核通过并归档凭证'} as Record<string,string>)[t.phase]}}</button>
    </template>
  </div>
  <p v-if="error" role="alert">{{error}}</p>
 </section>
 <section v-if="page==='trace'">
  <h2>来源与交接</h2>
  <dl><dt>企业资料</dt><dd>湖南裕能 · 冻结风险包 {{t.risk?.facts.source}}</dd><dt>业务假设</dt><dd>合成购销台账与已有保护 · 历史行情仅供回放</dd>
  <template v-for="src in t.sources"><dt>{{src.file}}</dt><dd>{{src.sha256}}</dd></template>
  <dt>输入摘要</dt><dd>{{t.risk?.checksum||'见原始运行'}}</dd><dt>测算编号</dt><dd>{{t.run||'待生成'}}</dd><dt>报告类型</dt><dd>{{editionLabel(t.report_edition)}}</dd>
  <dt>测算摘要</dt><dd>{{t.expect||'待生成'}}</dd><dt>报告版本</dt><dd>{{t.archive||t.draft?.stamp||'待生成'}}</dd></dl>
  <button v-if="t.archive&&!t.test&&!t.readonly" class="link" @click="emit('open','trace',t.archive)">查看报告来源与审计包 →</button>
 </section>
 <section v-if="usage?.calls?.length">
  <details :open="page==='trace'"><summary>{{t.model}} · 本版 {{usage.attempts}} 次请求 · {{usage.tokens??'未知'}} Token</summary>
    <div class="scroll"><table><thead><tr><th>阶段</th><th>校验</th><th>耗时</th><th>Token</th><th>响应编号</th></tr></thead>
     <tbody><tr v-for="c in usage.calls"><td>{{c.stage}}</td><td>{{c.ok?'通过':'未通过'}}</td><td>{{c.ms}} ms</td><td>{{c.tokens??'—'}}</td><td>{{c.id}}</td></tr></tbody></table></div>
  </details>
 </section>
 <section><h2>任务时间线</h2>
  <div class="event" v-for="e in tickets" :key="e.rev">
    <small>{{e.time.replace('T',' ')}}</small><div><b>{{e.label}}</b> · {{e.actor}}<p v-if="e.note">{{e.note}}</p></div>
    <button class="link" v-if="e.available" @click="emit('go',nextPage({...t,phase:e.phase}),e.rev)">查看修订 {{e.rev}} →</button>
  </div>
 </section>
</main>
</template>

<style scoped>
.v3 p{line-height:1.85;margin:10px 0;overflow-wrap:anywhere}.here{background:#e7f5f1}
.callout{padding:12px 18px;background:#e2f2ef;border-radius:8px}
.audit{border-top:3px solid var(--accent)}.audit label,.audit details,.audit .actions{display:block;margin-top:14px}
.audit .actions,.inputs,.windows,.roles{display:flex;gap:12px;flex-wrap:wrap}
.windows>div,.roles>div{flex:1;min-width:190px}.windows>div{background:#f3f7fa;border-radius:8px;padding:14px}
.handoff{margin-top:12px;border-left:4px solid #128d82;background:#eef7f5;border-radius:8px;padding:12px 14px;display:flex;flex-direction:column;gap:6px}
.handoff .badge.ok{background:#128d82;color:#fff}.handoff .badge.warn{background:#b45309;color:#fff}
.handoff small{color:#5b6b74;word-break:break-all}
.inputs label{flex:1;min-width:190px}input[type=checkbox]{display:inline;width:auto;margin-right:8px;accent-color:var(--accent)}
textarea,select{display:block;width:100%;max-width:100%;padding:10px;color:inherit;border:1px solid #c5d4df;border-radius:6px;margin-top:8px;background:white;font:inherit}
.audit .edition select{max-width:320px}
.event{display:grid;grid-template-columns:145px 1fr auto;padding:14px 0;border-bottom:1px solid var(--line);gap:10px;align-items:center}
[role=alert]{color:#a13927}.memo{white-space:pre-wrap}iframe{height:70vh}
button:disabled{opacity:.5;cursor:not-allowed}
@media(max-width:700px){.event{grid-template-columns:1fr}.audit .actions button{width:100%}}
</style>
