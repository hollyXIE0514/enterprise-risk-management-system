"use strict";
const $=q=>document.querySelector(q);
const icons={
home:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
tasks:'M3 6h7l2 2h9v12H3z M7 12h10M7 16h6',
risk:'M12 2 3 6v6q0 6 9 10 9-4 9-10V6z M12 8v4m0 4v.1',
plan:'M3 20h18M6 16v-6m6 6V4m6 12V7',
report:'M5 3h10l4 4v14H5z M14 3v5h5M9 12h6M9 16h5',
ledger:'M5 3h14v18H5z M9 7h6M9 11h1m4 0h1m-6 4h1m4 0h1',
trace:'M3 12a9 9 0 1 0 2-6L3 9m0-5v5h5 M12 7v5l4 2',
bell:'M4 17h16l-2-4V9a6 6 0 0 0-12 0v4z M10 20q2 3 4 0',
go:'M5 12h14m-6-6 6 6-6 6', right:'M9 6l6 6-6 6', check:'M5 12l5 5L20 7',
time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',
warn:'M12 3 2 21h20zM12 9v5m0 3v.1'};
const icon=k=>`<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
const labels={home:'任务总览',tasks:'任务档案',risk:'风险识别',plan:'方案比较',report:'报告中心',ledger:'套期会计',trace:'来源追溯'};
const titles=['指定防护组合','仅生成比较报告','保留已有套保'];
const product=['障碍看跌 50 吨 ＋ 场外领口 22 吨','亚式看跌 12 吨','期货多头 11 吨','美式看涨 22 吨','不新增套保'];
const views=['控制极端亏损','降低资金峰值','降低权利金','敏感性对照','比较基准'];
const scenarios={FLAT:'价格不变',UP:'持续上涨',DOWN:'持续下跌',UP_THEN_DOWN:'先涨后跌',DOWN_THEN_UP:'先跌后涨',SPOT_BASIS_UP:'基差上升',SPOT_BASIS_DOWN:'基差下降'};
const amount=x=>(x/10000).toFixed(2), pct=x=>x==null?'未启用':(+(x*100).toFixed(2))+'%';
const money=x=>x.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
const badge=(t,c='')=>`<span class="badge ${c}">${t}</span>`;
const jump=(k,t,c='link')=>`<button class="${c}" data-page="${k}">${t}${icon('go')}</button>`;
const heading=(t,r='')=>`<div class="flex"><h2>${t}</h2>${r}</div>`;
const table=(cols,rows)=>`<div class="scroll"><table><thead><tr>${cols.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const info=rows=>`<dl>${rows.map(([k,v])=>`<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>`;
let index=0, data, s, plans, active, chosen, rel, picked, chartMode='scenarios', chapter=0, detail='scenarios', period=0;
function switchTask(i){
 index=i;data=runs[i];s=data.summary;plans=data.plans;
 active=plans.findIndex(p=>p.id===s.focus_id);chosen=plans.findIndex(p=>p.id===s.selected_id);
 rel=s.accounting.relations||[];picked=active;period=0;chapter=0;chartMode=detail='scenarios';
}
function taskRows(){return table(['研究任务','分析方式','引用核验','会计关系','操作'],runs.map((r,i)=>[
 `<b>湖南裕能 · 碳酸锂</b><small>${r.summary.task_id}</small>`,
 titles[i],r.summary.anchors.valid+' / '+r.summary.anchors.total,r.summary.accounting.relations?.length||'未新增',
 `<button class="link" data-task="${i}">${i===index?'当前任务':'打开任务'} ${icon('go')}</button>`]))}
function steps(){
 const text=['2 期净敞口',s.eligible+' 个可行方案',s.anchors.valid+' 处引用通过',rel.length?'1 项需再平衡':chosen<0?'未指定方案':'不新增关系'];
 return `<section class="steps">${['risk','plan','report','ledger'].map((k,i)=>`<button data-page="${k}"><i class="tile ${i===3?(rel.length?'orange':'grey'):''}">${icon(k)}</i><span><b>${labels[k]}</b><small>${text[i]}</small></span>${icon('right')}</button>`).join('')}</section>`;
}
function bars(n){
 const f=chartMode, funding=f==='funding', base=plans[4][f], focus=plans[n][f];
 const W=680,H=224, left=48, top=15,space=88;
 const ymax=funding?100:300, ymin=funding?0:-200;
 const y=v=>top+(ymax-v)*172/(ymax-ymin);
 let svg=`<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="七个固定情景下的${funding?'新增资金峰值':'经营贡献'}，单位万元">`;
 for(let k=ymin;k<=ymax;k+=funding?25:100){
  svg+=`<line x1="${left}" y1="${y(k)}" x2="668" y2="${y(k)}" stroke="${k?'#e6edf4':'#a5b8c9'}"/><text x="38" y="${y(k)+4}" text-anchor="end">${k}</text>`;
 }
 for(const [i,key] of Object.keys(scenarios).entries()){
  const x=left+space*(i+.5);
  svg+=`<text x="${x}" y="213" text-anchor="middle">${scenarios[key]}</text>`;
  for(const [j,v] of [base[key],focus[key]].entries()){
   const pos=y(v/10000);
   svg+=`<rect x="${x+(j?2:-19)}" y="${Math.min(pos,y(0))}" height="${Math.abs(pos-y(0))}" width="17" rx="2" fill="${j?'#0c9186':'#b3c6de'}"><title>${scenarios[key]} · ${j?views[n]:'比较基准'} ${amount(v)} 万元</title></rect>`;
  }
 }
 if(funding)svg+=`<path d="M48 ${y(85)}H668" stroke="#bf701e" stroke-dasharray="5 4"/><text x="660" y="${y(85)-6}" text-anchor="end" style="fill:#ac590e">预算 85</text>`;
 return svg+'</svg>';
}
function graph(n){
 const p=plans[n];
 return `<section>${heading('固定情景对照',`<div class="seg">${['scenarios','funding'].map((f,i)=>`<button data-chart="${f}" aria-pressed="${f===chartMode}">${i?'资金峰值':'经营贡献'}</button>`).join('')}</div>`)}
 <div class="legend"><span>不新增套保</span><span>${views[n]}</span><em>单位 / 万元</em></div>
 ${bars(n)}
 <details><summary>查看七种情景的金额</summary>${table(['情景','基准贡献','方案贡献','变化','新增资金峰值'],Object.entries(scenarios).map(([k,t])=>[t,amount(plans[4].scenarios[k]),amount(p.scenarios[k]),amount(p.scenarios[k]-plans[4].scenarios[k]),amount(p.funding[k])]))}</details></section>`;
}
function warnings(){
 let items=[];
 if(plans[active].risk==='REVIEW')items.push(['plan','核对资金安排','模拟资金 P95 为 99.79 万元，高于 85 万元预算。']);
 if(rel.length)items.push(['ledger','复核八月领口','22 吨场外领口需再平衡，凭证已仿真复核。']);
 if(!items.length)items.push(['plan','补充评估已关闭','未计算随机资金超限频率，可查看固定情景。']);
 return `<section class="alerts">${heading('复核提示',badge(items.length+' 项','amber'))}
 ${items.map(([k,t,n])=>`<button data-review="${k}"><i class="tile orange">${icon('warn')}</i><span><b>${t}</b><small>${n}</small></span>${icon('right')}</button>`).join('')}
 <p class="sub">资金复核与套期有效性分别判断。</p></section>`;
}
function home(){
 const focus=plans[active], change=amount(focus.worst-plans[4].worst);
 return steps()+`<section class="summary">${heading((chosen<0?'报告参考':'本轮指定')+' · '+product[active],jump('plan','比较全部代表方案'))}
 <div class="figures">${[['最差经营贡献',amount(focus.worst),'不新增时 '+amount(plans[4].worst)+' 万元'],['较基准改善',change,'固定情景最差值之差'],['权利金占用',amount(focus.premium),'预算 35.00 万元'],['新增资金峰值',amount(focus.cash),'固定情景上限 85.00 万元']].map(([k,v,n])=>`<div>${k}<strong>${v}<em>万元</em></strong><small>${n}</small></div>`).join('')}</div></section>
 <div class="split">${graph(active)}${warnings()}</div>
 <section>${heading('分期风险与套期关系',jump('risk','核对业务来源'))}${periodTable()}</section>`;
}
function periodTable(){return table(['结算日','主要风险','净敞口','已指定的仿真工具','有效性'],['2026-07-10','2026-08-12'].map((day,i)=>[day,i?'采购成本上涨':'销售收入下降',i?'45 吨':'50 吨',rel.length?(i?'场外领口 22 吨':'障碍看跌 50 吨'):'无新增',rel.length?badge(rel[i].conclusion,i?'amber':''):'不适用']))}
function risk(){
 return `<section>${heading('风险路径与分期敞口',badge('合成业务台账'))}<p>销售与采购的定价窗口不同。两期分别核算，跨期抵销会掩盖各自的价格风险。</p>${periodTable()}<p class="sub">八月浮动采购 70 吨，扣除同期浮动销售 20 吨及已有期货保护 5 吨，剩余 45 吨。</p></section>
 <div class="split equal"><section>${heading('年报证据',badge('触及筛查线','amber'))}${info([['企业主体',data.company],['资料基准日',s.riskcase.source_date],['期末名义金额 / 成本',pct(s.riskcase.c1)],['期内购入名义金额 / 成本',pct(s.riskcase.c2)],['来源',s.riskcase.source_id]])}</section>
 <section>${heading('证据适用范围')}<p>RiskCase 按冻结资料重算风险指标。上述比例用于筛查，不能推算企业实际持仓。</p><p>台账、资金上限、期权报价及已有期货均为仿真假设。历史行情来自本机资料。</p>${jump('plan','查看分期保护方案','primary')}</section></div>`
}
function tabbar(items,now,attr){return `<div class="tabs">${Object.entries(items).map(([key,t])=>`<button data-${attr}="${key}" aria-pressed="${String(now)===key}">${t}</button>`).join('')}</div>`}
function detailView(p){
 if(detail==='scenarios')return graph(picked);
 if(detail==='history'){
 const prices=data.history.map(x=>x[1]),min=Math.min(...prices),max=Math.max(...prices);
 return `<section>${heading('碳酸锂主力连续 · 估值日前行情')}<p class="sub">${data.history[0][0]} 至 ${data.history.at(-1)[0]}，区间为 ${money(min)} 至 ${money(max)} 元 / 吨。期后回放仅用于复核。</p><svg class="trend" viewBox="0 0 850 150" role="img" aria-label="估值日及之前的历史收盘价"><path d="M${prices.map((x,i)=>[12+826*i/(prices.length-1),140-128*(x-min)/(max-min)].join(' ')).join(' L')}" stroke="#0b8c82" stroke-width="2.5" fill="none"/></svg></section>`;
 }
 const greek=detail==='greeks';
 return `<section>${heading(greek?'希腊字母 · 持仓敏感度':'示意合约 · 按腿展开')}
 ${p.legs.length?table(['到期日','合约腿','吨数',...(greek?['Delta','Gamma','Vega','Theta','Rho']:['执行价或入场价（元/吨）'])],p.legs.map(([e,side,r,q,strike,g])=>[e,(side==='LONG'?'买入':'卖出')+({PUT:'看跌',CALL:'看涨',FUTURE:'期货'}[r]),q,...(greek?g.map(x=>x==null?'—':+x.toPrecision(5)):[money(strike)])])):'<p>本方案不新增合约。</p>'}
 <p class="sub">${greek?'按合约腿列示模型结果，未跨期限加总。':'领口的买入与卖出腿合并计算保护数量。'}</p></section>`;
}
function plan(){
 const p=plans[picked];
 return `<section>${heading('方案比较',badge(s.eligible+' / '+s.candidates+' 通过约束'))}
 <p class="sub">并列比较　·　资金上限 85 万元　·　权利金上限 35 万元　·　每期保护上限 100%　·　GARCH ${s.model_status==='READY'?'已启用':'已关闭'}</p>
 ${table(['比较视角','产品与数量','最差贡献','权利金','资金峰值','资金 P95','超限频率'],plans.map((x,i)=>[`<button data-pick="${i}" aria-pressed="${picked===i}" class="link">${views[i]}</button>`,product[i]+(i===chosen?' '+badge('已指定'):''),amount(x.worst),amount(x.premium),amount(x.cash),x.p95==null?'—':amount(x.p95),x.risk==='REVIEW'?badge(pct(x.freq),'amber'):pct(x.freq)]))}
 <p class="sub">金额单位为万元。点击比较视角切换下方明细，不改变报告或会计指定。模拟超限频率不代表真实概率。</p></section>
 ${tabbar({scenarios:'情景对照',terms:'示意合约',greeks:'希腊字母',history:'历史行情'},detail,'detail')}
 <div class="split">${detailView(p)}<section>${heading('当前查看',badge(views[picked]))}<h3>${product[picked]}</h3>
 ${info([['最差经营贡献',amount(p.worst)+' 万元'],['固定情景资金峰值',amount(p.cash)+' 万元'],['资金复核',p.risk==='REVIEW'?'需复核':s.model_status==='READY'?'样本内未超限':'未做随机评估']])}
 <button class="line" data-modal="choice">预览交接选择</button><p class="sub">仿真快照只供查看，交接预览不提交任务。</p></section></div>`
}
function report(){
 return `<section>${heading('碳酸锂分期套保方案比较',badge('核验通过'))}<p class="sub">共 12 章　·　${s.anchors.valid} / ${s.anchors.total} 处引用通过　·　${s.guard.blocking} 项阻断　·　仿真自动复核</p>
 <div class="book"><div>${data.chapters.map(([name],i)=>`<button data-chapter="${i}" aria-pressed="${chapter===i}">${String(i+1).padStart(2,'0')}　${name}</button>`).join('')}</div>
 <article><small>已核验报告 · 正文摘录</small><h2>第 ${chapter+1} 章　${data.chapters[chapter][0]}</h2>
 <p>${data.chapters[chapter][1]}</p>${chapter===8?graph(active):''}
 <div class="actions">${jump('trace','核查报告来源')}${jump('ledger','查看会计状态')}</div></article></div></section>`;
}
function ledger(){
 if(!rel.length)return `<section>${heading('本轮没有新增套期关系')}<p>${chosen<0?'本轮仅生成比较报告，未指定会计方案。':'本轮明确保留已有套保，不新增关系。'}没有创建仿真账簿或凭证。</p>${jump('plan','返回方案比较')}</section>`;
 const r=rel[period], m=r.measurement;
 return `<section>${heading('分期套期关系',badge('隔离账簿 · 待复核','amber'))}${periodTable()}
 <p class="sub">报告评估日 ${s.model_as_of}　·　期后回放截至 ${s.accounting.cutoff}　·　凭证复核状态与套期有效性分别记录。</p></section>
 ${tabbar(['七月 · 障碍看跌 50 吨','八月 · 场外领口 22 吨'],period,'period')}
 <div class="split"><section>${heading('仿真凭证',badge('凭证已复核'))}<p class="sub">单位 / 元</p>
 ${table(['科目','借方','贷方'],data.journals[r.relation_id].map(j=>[j.account,money(j.debit),money(j.credit)]).concat([['合计',money(+r.balanced_cny),money(+r.balanced_cny)]]))}
 <p class="sub">关系编号　${r.relation_id}</p></section>
 <section>${heading('有效性测试',badge(r.conclusion,period?'amber':''))}${info([['结算日期',r.expiry],['合约腿数',r.legs],['指定数量',r.tonnes+' 吨'],['工具变动',money(m.instrumentFV)+' 元'],['项目变动',money(m.hedgedPV)+' 元']])}</section></div><p class="sub">${s.accounting.limits}</p>`;
}
function trace(){return `<section>${heading('任务与数据来源',badge('只读快照'))}${info([['企业名称',data.company],['企业资料日',s.riskcase.source_date],['原始风险包',s.riskcase.source_id],['方案估值日',s.model_as_of],['仿真任务',s.task_id],['分析代次',s.generation_id],['衍生品比较包',s.comparison_id],['指定方案',s.selected_id||'未指定'],['报告包',s.report_bundle],['报告 SHA-256',s.pdf_sha256],['回放代次',s.accounting.generation_id||'无'],['本机归档目录','runtime/simulation/'+data.stamp+'/'],['报告相对路径',s.pdf]])}</section>`}
function render(top=false){
 const [route,task]=location.hash.slice(1).split('/');
 const pos=runs.findIndex(x=>x.summary.task_id===task);
 if(pos<0 && task){$('#main').textContent='找不到该任务，请通过右上角切换任务。';return}
 if(index!==Math.max(0,pos))switchTask(Math.max(0,pos));
 const page=Object.hasOwn(labels,route)?route:'home';
 const nav=k=>`<button data-page="${k}" aria-current="${page===k?'page':'false'}">${icon(k)}${labels[k]}</button>`;
 $('#nav').innerHTML='<small>工作空间</small>'+nav('home')+nav('tasks')+'<small>当前任务</small>'+['risk','plan','report','ledger','trace'].map(nav).join('');
 $('#crumb').innerHTML=`企业工作台 ${icon('right')} <b>${labels[page]}</b>`;
 const tasks=()=>`<section>${heading('本地仿真记录',badge('3 份快照'))}${taskRows()}</section>`;
 $('#main').innerHTML=`<div class="intro flex"><div><h1>${page==='tasks'?'任务档案':'湖南裕能 · 碳酸锂套保'} </h1>
 <small>${page==='tasks'?'同一企业的三种任务结果，点击切换查看。':data.company+'　/　评估日 '+s.model_as_of+'　/　'+titles[index]}</small></div>
 ${page==='tasks'?'':page==='report'?jump('trace','查看来源','line'):jump('report','查看风险报告','primary')}</div>`+
 ({home,tasks,risk,plan,report,ledger,trace})[page]()+'<footer>本机仿真 · 合成台账和模拟报价，仅用于设计评审。　'+s.task_id+'</footer>';
 if(top)window.scrollTo(0,0);
}
const dialog=$('dialog');
function show(kind){
 let text,title;
 if(kind==='tasks'){title='切换任务';text=taskRows()}
 if(kind==='new'){
 title='新建企业任务';text=`<form id="draft"><label>企业名称<input required maxlength="100" placeholder="请输入企业全称" autocomplete="off"></label>
 <p>首步只需要企业名称。若存在同名主体，先确认企业，再补充风险证据和业务资料。</p>
 <button class="primary">预览下一步</button></form><div id="preview"></div>`;
 }
 if(kind==='choice'){
 title='选择交接方式';text=`<h3>${product[picked]}</h3><p>当前只预览操作路径。本轮已归档的指定保持不变。</p>
 <button data-choice="report" class="line">仅生成比较报告</button> <button class="primary" data-choice="selected">${picked===4?'确认不新增并出报告':'指定当前方案并演练会计'}</button><div id="preview" role="status"></div>`;
 }
 $('#modal').innerHTML=heading(`<span id="modalTitle">${title}</span>`,'<button class="close" aria-label="关闭" data-close>×</button>')+text+'<p class="sub">演示原型，不会向任何服务提交数据。</p>';
 dialog.showModal();
}
function gotoPage(page){dialog.close();const route=page+'/'+s.task_id;if(location.hash==='#'+route)render(true);else location.hash=route}
document.addEventListener('submit',e=>{
 e.preventDefault();const input=$('#draft input');if(!input.value.trim())return;
 $('#preview').textContent='待确认主体 · '+input.value.trim()+'。接下来核对法律主体与公告来源。原型停留在预览步骤。';
});
document.addEventListener('click',e=>{
 const el=e.target.closest('button');if(!el)return;
 const a=el.dataset;
 if(a.modal)return show(a.modal);
 if('close' in a)return dialog.close();
 if(a.page)return gotoPage(a.page);
 if(a.task){switchTask(+a.task);return gotoPage('home')}
 if(a.review){period=1;picked=active;detail='scenarios';return gotoPage(a.review)}
 if(a.choice){$('#preview').textContent=a.choice==='report'?'复算并核验比较报告，未指定会计关系。':picked===4?'保留已有保护，只生成报告。':'复算方案并核验报告，通过后按所选期限生成仿真凭证。';return}
 if(a.pick){picked=+a.pick}
 if(a.chart)chartMode=a.chart;
 if(a.chapter)chapter=+a.chapter;
 if(a.period)period=+a.period;
 if(a.detail)detail=a.detail;
 render();
 const key=Object.keys(a)[0];
 if(key)document.querySelector('[data-'+key+'="'+a[key]+'"]')?.focus({preventScroll:true});
});
addEventListener('hashchange',()=>render(true));
switchTask(0);render();
