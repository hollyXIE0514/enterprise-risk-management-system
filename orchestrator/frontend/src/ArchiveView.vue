<script setup lang="ts">
import ReportReader from './ReportReader.vue';
import {ref,computed} from 'vue';
import {cny,wan,pct,planName,scenarios,stampText,editionLabel,type Detail,type Plan} from './desk';
const {data,page}=defineProps<{data:Detail;page:string}>();
const emit=defineEmits<{go:[page:string,target?:string]}>();
const s=data.summary,account=s.accounting,relations=account.relations||[];
const risk=s.online?.advice.riskcase;
const baseline=data.plans.find(x=>x.id==='BASELINE'),focus=data.plans.find(x=>x.id===s.focus_id);
const period=defineModel<number>('period',{default:0});
const picked=ref(focus),funding=ref(false);
const plan=computed(()=>page==='home'?focus:picked.value);
const active=computed(()=>relations[period.value]);
const file=(kind:string)=>'/desk/archive/'+data.stamp+'/file/'+kind;
const types:Record<string,string>={report:'报告 PDF',sheet:'核查单',audit:'审计包',receipt:'运行回执',journal:'仿真凭证',memo:'会计备忘录',accounting:'会计结果包'};
const names:Record<string,string>={protection:'控制极端亏损',liquidity:'降低资金峰值',premium:'降低权利金'};
const label=(p:Plan)=>p.id===s.online?.advice.candidate?(s.online?.advice.version?'AI 首选':'模型候选'):p.id===s.online?.advice.backup?'AI 备选':p.id==='BASELINE'?'比较基准':p.views.map(v=>names[v]).join(' · ')||'敏感性对照';
const steps=[['risk','风险识别',data.exposures.length?data.exposures.length+' 期净敞口':'采购期货案例'],['plans','方案比较',(s.eligible??s.candidates)+(s.eligible?' 个可行方案':' 个候选')],
 ['report','报告交付',s.anchors.valid+' 处引用通过'],['ledger','套期关系',relations.length?relations.length+' 条仿真关系':account.journal?'期货凭证已复核':s.selected_id?'不新增关系':'未指定方案']];
const charts=computed(()=>{
 if(!plan.value||!baseline)return [];
 const key=funding.value?'stress_peak_liquidity_cny':'stress_contributions_cny';
 return Object.entries(scenarios).map(([k,title])=>({k,title,values:[baseline[key][k]/10000,plan.value![key][k]/10000]}));
});
const axis=computed(()=>{
 const values=charts.value.flatMap(x=>x.values);
 if(funding.value&&data.policy)values.push(data.policy.incremental_liquidity_budget_cny/10000);
 const lo=Math.min(0,...values),hi=Math.max(0,...values),raw=(hi-lo)/5||1;
 const mag=10**Math.floor(Math.log10(raw)),step=([1,2,2.5,5,10].find(x=>x*mag>=raw)||10)*mag;
 const bottom=Math.floor(lo/step)*step,top=Math.max(step,Math.ceil(hi/step)*step);
 return {y:(v:number)=>188-167*(v-bottom)/(top-bottom), ticks:Array.from({length:Math.round((top-bottom)/step)+1},(_,i)=>bottom+step*i)};
});
const role=()=>s.selected_id?'本轮指定':'报告参考';
function inspectFunds(){picked.value=focus;funding.value=true;emit('go','plans')}
function inspectRelation(i:number){period.value=i;emit('go','ledger')}
</script>
<template>
<div v-if="!['report','ledger'].includes(page)" class="intro flex"><div><h1>{{data.company.replace('新能源电池材料股份有限公司','')}} · 碳酸锂套保 <span class="badge">仿真</span></h1>
<small>{{data.company}}　/　评估日 {{s.model_as_of}}</small></div>
<button class="primary" @click="emit('go','report')">查看风险报告　→</button></div>
<template v-if="page==='home'">
 <section class="steps"><button v-for="([k,name,n],i) in steps" :key="k" @click="emit('go',k)"><i class="tile">{{'0'+(i+1)}}</i><span><b>{{name}}</b><small>{{n}}</small></span><span class="arrow">›</span></button></section>
 <section v-if="focus&&baseline&&data.policy" class="summary">
 <div class="flex"><h2>{{role()}} · {{planName(focus)}}</h2><button class="link" @click="emit('go','plans')">比较代表方案 →</button></div>
 <div class="figures"><div>最差经营贡献<strong>{{wan(focus.worst_contribution_cny)}}<em>万元</em></strong><small>不新增时 {{wan(baseline.worst_contribution_cny)}} 万元</small></div>
 <div>较基准改善<strong>{{wan(focus.worst_contribution_cny-baseline.worst_contribution_cny)}}<em>万元</em></strong><small>固定情景最差值之差</small></div>
 <div>权利金占用<strong>{{wan(focus.net_paid_premium_budget_cny)}}<em>万元</em></strong><small>预算 {{wan(data.policy.premium_budget_cny)}} 万元</small></div>
 <div>新增资金峰值<strong>{{wan(focus.peak_cny)}}<em>万元</em></strong><small>固定情景上限 {{wan(data.policy.incremental_liquidity_budget_cny)}} 万元</small></div></div></section>
</template>
<section v-if="page==='risk'&&s.riskcase"><div class="flex"><h2>年报证据 · RiskCase</h2><button class="link" @click="emit('go','cases')">查看企业案例库 →</button></div>
 <dl><dt>企业资料基准日</dt><dd>{{s.riskcase.source_date}}</dd><dt>期末名义金额 / 成本</dt><dd>{{pct(s.riskcase.c1)}}</dd><dt>期内购入名义金额 / 成本</dt><dd>{{pct(s.riskcase.c2)}}</dd><dt>风险筛查</dt><dd>{{s.riskcase.status==='hit'?'触及筛查线':s.riskcase.status==='clear'?'未触及筛查线':'待补资料'}}</dd><dt>风险包</dt><dd>{{s.riskcase.source_id}}</dd></dl>
 <p>以上年报指标用于风险识别。经营台账、合约及已有保护均为仿真假设。</p></section>
<section v-if="page==='risk'&&risk">
 <div class="flex"><h2>RiskCase · 仿真研判</h2><button class="link" @click="emit('go','plans')">查看方案比较 →</button></div>
 <p>{{risk.transmission}}</p>
 <h3>管理重点 · {{risk.labels.join('、')}}</h3><p>{{risk.requirement}}</p>
 <h3>可借鉴 · {{risk.reference.name}}（相似度 {{pct(risk.reference.score)}}）</h3><p>{{risk.lesson}}</p>
 <h3>需警惕 · {{risk.caution.name}}（相似度 {{pct(risk.caution.score)}}）</h3><p>{{risk.warning}}</p>
 <p class="sub">待核实　{{risk.gap}}</p>
 <p class="sub">以上解读基于冻结的仿真档案，不能据此判断企业实际套保成效。</p>
</section>
<section v-if="page==='plans'&&focus"><div class="flex"><h2>方案比较 · {{s.eligible}} / {{s.candidates}} 通过约束</h2><button class="primary" @click="emit('go','derivative')">调整条件并重新测算 →</button></div>
 <p class="sub">单位为万元。点击比较视角查看明细，原报告和指定保持不变。GARCH {{s.model_status==='READY'?'已启用，仅用于补充复核':'本轮无模拟指标'}}。</p>
 <div class="scroll"><table><thead><tr><th>比较视角</th><th>产品与数量</th><th>最差贡献</th><th>权利金</th><th>资金峰值</th><th>模拟 P95</th><th>超限频率</th></tr></thead>
 <tbody><tr v-for="p in data.plans" :key="p.id" :class="{selected:p.id===picked?.id}"><td><button class="link" @click="picked=p">{{label(p)}}</button></td><td>{{planName(p)}} <span v-if="s.selected_id===p.id" class="badge">已指定</span></td><td>{{wan(p.worst_contribution_cny)}}</td><td>{{wan(p.net_paid_premium_budget_cny)}}</td><td>{{wan(p.peak_cny)}}</td><td>{{wan(p.p95_liquidity_cny)}}</td><td><span :class="{'badge amber':p.risk_status==='REVIEW'}">{{pct(p.liquidity_over_budget_frequency)}}</span></td></tr></tbody></table></div></section>
<div v-if="(page==='home'||page==='plans')&&plan&&baseline" class="split">
 <section><div class="flex"><h2>固定情景对照</h2><div class="seg"><button :aria-pressed="!funding" @click="funding=false">经营贡献</button><button :aria-pressed="funding" @click="funding=true">资金峰值</button></div></div>
 <div class="legend"><span>不新增套保</span><span>{{label(plan)}}</span><em>单位 / 万元</em></div>
 <svg viewBox="0 0 680 224" class="chart" role="img" :aria-label="funding?'新增资金峰值':'经营贡献'">
 <g v-for="v in axis.ticks" :key="v"><line x1="48" :y1="axis.y(v)" x2="668" :y2="axis.y(v)" :stroke="v?'#e6edf4':'#a5b8c9'"/><text x="38" :y="axis.y(v)+4" text-anchor="end">{{v}}</text></g>
 <g v-for="(r,i) in charts" :key="r.k" :transform="'translate('+(92+i*88)+' 0)'"><text y="213" text-anchor="middle">{{r.title}}</text>
 <rect v-for="(n,j) in r.values" :key="j" :x="j?2:-19" :y="Math.min(axis.y(n),axis.y(0))" :height="Math.abs(axis.y(n)-axis.y(0))" width="17" rx="2" :fill="j?'#0c9186':'#b3c6de'"><title>{{r.title}} · {{j?label(plan):'比较基准'}} {{n.toFixed(2)}} 万元</title></rect></g>
 <g v-if="funding&&data.policy" :transform="'translate(0 '+axis.y(data.policy.incremental_liquidity_budget_cny/10000)+')'"><path d="M48 0H668" stroke="#bf701e" stroke-dasharray="5 4"/><text x="660" y="-5" text-anchor="end">预算 {{wan(data.policy.incremental_liquidity_budget_cny)}}</text></g></svg>
 <details><summary>逐情景金额</summary><div class="scroll"><table><thead><tr><th>情景</th><th>基准</th><th>当前查看</th><th>变化</th></tr></thead><tbody><tr v-for="x in charts" :key="x.k"><td>{{x.title}}</td><td>{{x.values[0].toFixed(2)}}</td><td>{{x.values[1].toFixed(2)}}</td><td>{{(x.values[1]-x.values[0]).toFixed(2)}}</td></tr></tbody></table></div></details></section>
 <section class="alerts"><h2>{{page==='home'?'复核提示':'当前查看 · '+label(plan)}}</h2>
 <button v-if="plan.risk_status==='REVIEW'" @click="page==='home'?inspectFunds():funding=true"><i class="tile orange">!</i><span><b>核对资金安排</b><small>模拟资金 P95 为 {{wan(plan.p95_liquidity_cny)}} 万元，样本超限频率 {{pct(plan.liquidity_over_budget_frequency)}}。</small></span></button>
 <p v-else>{{plan.p95_liquidity_cny==null?'未计算随机资金超限频率。':'该方案模拟样本内未观察到资金超限。'}}</p>
 <template v-if="page==='home'"><template v-for="(r,i) in relations" :key="r.relation_id"><button v-if="r.conclusion!=='有效'" @click="inspectRelation(i)"><i class="tile orange">!</i><span><b>{{r.expiry}} · {{r.conclusion}}</b><small>{{r.tonnes}} 吨套期关系，查看独立测试及凭证 →</small></span></button></template>
 <p v-if="!relations.length">{{s.selected_id?'保留已有保护，本轮不新增关系。':'本轮仅生成比较报告，未指定方案。'}}</p>
 <p class="sub">资金复核和套期有效性分别判断。</p></template>
 <template v-else><p>{{planName(plan)}}</p><p class="sub">历史结果只读。指定新方案请进入方案测算，按新一轮结果确认交接。</p></template></section>
</div>
<section v-if="page==='plans'&&plan"><h2>示意合约</h2><p v-if="!plan.legs.length">本方案不新增工具。</p>
 <div v-for="l in plan.legs" :key="l.structure.expiry"><h3>{{l.structure.expiry}} · {{l.label}} {{l.structure.quantity_tonnes}} 吨</h3>
 <p v-for="(c,i) in l.components" :key="i">{{c.side==='LONG'?'买入':'卖出'}}{{c.right==='PUT'?'看跌期权':c.right==='CALL'?'看涨期权':'期货'}}　{{c.strike_cny_per_tonne??c.entry_cny_per_tonne}} 元/吨　{{c.settlement}}</p></div></section>
<section v-if="['home','risk'].includes(page)&&data.exposures.length"><div class="flex"><h2>分期敞口</h2><button class="link" @click="emit('go',page==='risk'?'plans':'risk')">{{page==='risk'?'查看方案':'查看风险依据'}} →</button></div>
 <div class="scroll"><table><thead><tr><th>业务结算日</th><th>不利变化</th><th>已有保护</th><th>净敞口</th><th>新增指定</th></tr></thead><tbody>
 <tr v-for="x in data.exposures" :key="x.maturity"><td>{{x.maturity}}</td><td>{{x.net_sensitive_tonnes>0?'销售收入下降':'采购成本上涨'}}</td><td>{{x.hedge_existing.value}} 吨</td><td>{{Math.abs(x.net_sensitive_tonnes)}} 吨</td><td>{{relations.find(r=>r.expiry===x.maturity)?.tonnes??0}} 吨</td></tr></tbody></table></div></section>
<section v-if="!focus&&['home','risk','plans'].includes(page)"><h2>原采购期货回归案例</h2><p>该批次使用独立的期货演练数据。请在原报告中查看数量依据和压力结果。</p><p>{{data.chapters[0]?.body.join(' ')}}</p><button class="link" @click="emit('go','ledger')">查看会计交接 →</button></section>
<template v-if="page==='report'">
 <section class="delivery">
 <div class="flex"><h2>风险管理报告 · 归档原件</h2>
 <div class="actions"><span class="badge">{{s.anchors.valid}} / {{s.anchors.total}} 处引用通过</span>
 <a class="link" :href="file('report')" target="_blank" rel="noopener">打开报告 PDF ↗</a>
 </div></div>
 <p class="sub">本机仿真 · {{editionLabel(s.report_edition)}} · {{data.chapters.length}} 章 · {{s.guard.blocking}} 项阻断 · {{s.guard.warnings}} 项警告。编辑在独立复核稿中保存，原件保持不变。</p>
 <details v-if="s.online" class="online-receipt">
  <summary>{{s.online.test?'本机接口测试':'在线分析与写作'}} · {{s.online.model}} · {{s.online.attempts}} 次请求 · {{s.online.tokens?.toLocaleString()??'未返回'}} Token · 接口耗时 {{(s.online.elapsed_ms/1000).toFixed(1)}} 秒</summary>
  <p><b>{{s.online.advice.version?'AI 首选':'模型候选'}}</b>　{{data.plans.find(p=>p.id===s.online?.advice.candidate)?.label}} · {{s.online.advice.candidate===s.focus_id?'本次展示':'本次另选方案'}}</p>
  <p v-if="s.online.advice.rationale">{{s.online.advice.rationale}}</p>
  <p v-if="s.online.advice.backup"><b>AI 备选</b>　{{data.plans.find(p=>p.id===s.online?.advice.backup)?.label}} · {{s.online.advice.backup_when}}</p>
  <p>{{s.online.advice.need}}</p><p>{{s.online.advice.reason}}</p><p>{{s.online.advice.review}}</p>
  <div class="scroll"><table><thead><tr><th>调用阶段</th><th>校验</th><th>耗时</th><th>Token</th><th>响应编号</th></tr></thead>
  <tbody><tr v-for="(call,i) in s.online.calls" :key="i"><td>{{call.stage}}</td><td>{{call.ok?'通过':'未通过'}}</td><td>{{(call.ms/1000).toFixed(1)}} 秒</td><td>{{call.tokens??'未返回'}}</td><td>{{call.id||'—'}}</td></tr></tbody></table></div>
 </details>
 <p v-else class="sub">离线仿真归档 · 本轮未调用在线写作模型</p>
 <ReportReader :key="data.stamp" :data="data" :source="file('report')"/>
 </section>
 <section><div class="flex"><h2>交付文件</h2><button class="link" @click="emit('go','trace')">查看来源与版本 →</button></div>
 <div class="actions"><a v-for="f in data.files" :key="f" class="line" :href="file(f)" target="_blank" rel="noopener">{{types[f]}}</a></div></section>
</template>
<template v-if="page==='ledger'">
 <section v-if="!data.files.includes('accounting')"><h2>未建立新增套期关系</h2><p>{{account.status==='PENDING_DESIGNATION'?'该报告已选定方案，尚未归档凭证。请从所属任务查看处理状态。':s.selected_id==='BASELINE'?'已明确保留原套保，不新增关系。':'本次仅生成比较报告，未指定方案。'}}</p><button class="link" @click="emit('go','plans')">查看方案 →</button></section>
 <template v-else><section><div class="flex"><h2>套期关系 · 归档回执</h2><button class="primary" @click="emit('go','book')">进入本轮账簿 →</button></div><p class="sub">本轮账簿使用独立可写副本。每次进入同一任务复用已保存副本，归档凭证不随之更改。</p>
 <div class="actions"><a v-for="k in ['journal','memo','accounting']" :key="k" class="line" :href="file(k)">{{types[k]}}</a></div></section>
 <template v-if="active"><div class="tabs"><button v-for="(r,i) in relations" :key="r.relation_id" :aria-pressed="period===i" @click="period=i">{{r.expiry}} · {{r.tonnes}} 吨　{{r.conclusion}}</button></div>
 <div class="split"><section><h2>凭证 · 元</h2><div class="scroll"><table><thead><tr><th>科目</th><th>借方</th><th>贷方</th></tr></thead><tbody><tr v-for="(line,i) in data.journals[active.relation_id]" :key="i"><td>{{line.account}}</td><td>{{cny(line.debit)}}</td><td>{{cny(line.credit)}}</td></tr></tbody></table></div><p class="sub">{{active.relation_id}}</p></section>
 <section><h2>有效性 · {{active.conclusion}}</h2><dl><dt>保护数量</dt><dd>{{active.tonnes}} 吨 / {{active.legs}} 腿</dd><dt>工具变动</dt><dd>{{cny(active.measurement.instrumentFV)}} 元</dd><dt>项目变动</dt><dd>{{cny(active.measurement.hedgedPV)}} 元</dd></dl><button class="link" @click="emit('go','book',active.relation_id)">打开此关系的有效性档案 →</button><button class="line" @click="emit('go','book','assistant:'+active.relation_id)">套期会计助手</button></section></div>
 <p class="sub">{{account.limits}}</p></template>
 <section v-else><h2>期货仿真结果 · {{account.conclusion}}</h2><p>仿真储备 {{cny(account.reserve||0)}} 元</p></section></template>
</template>
<section v-if="page==='trace'"><h2>来源与版本</h2><dl><dt>企业主体</dt><dd>{{data.company}}</dd><dt>报告类型</dt><dd>{{editionLabel(s.report_edition)}}</dd><dt>归档时间</dt><dd>{{stampText(data.stamp)}}</dd><dt>原始运行</dt><dd>{{s.source_run||'本机脚本'}}</dd><dt>任务编号</dt><dd>{{s.task_id}}</dd><dt>分析代次</dt><dd>{{s.generation_id}}</dd><dt>报告包</dt><dd>{{s.report_bundle}}</dd><dt>原报告 SHA-256</dt><dd>{{s.pdf_sha256}}</dd><dt>回放代次</dt><dd>{{account.generation_id||'无独立回放代次'}}</dd></dl><a class="link" :href="file('audit')">下载审计包</a></section>
<footer>本机仿真 · 合成业务台账与模拟合约，不用于交易或真实记账　/　{{s.task_id}}</footer>
</template>
