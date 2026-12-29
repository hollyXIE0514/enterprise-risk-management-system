export interface TaskRow {
  id:string;rev:number;phase:string;status:string;model:string;online:boolean;test:boolean;
  created:string;updated:string;run?:string;archive?:string;op?:string;report_edition?:string;
}
export const editions=[{value:'detailed',label:'详细版（12 章）'},{value:'lite',label:'精炼版（8 章）'}];
export const editionLabel=(e?:string)=>e==='lite'?'精炼版':'详细版';
export interface Legacy {run:string;stamp:string;model:string}
export interface Settings {
  objective:string;coverage:number;premium:number;liquidity:number;garch:boolean;
  short_options:boolean;path_options:boolean;
}
interface Peer {name:string;score:number;case_id:string}
interface Usage {attempts:number;tokens:number|null;stage:string;
  calls:{stage:string;ok:boolean;tokens:number|null;ms:number;id?:string}[]}
interface Option {id:string;positions:{contract_month:string;direction:number;product:string;quantity_tonnes:number}[];
  metrics?:{worst_contribution_cny:number;peak_cny:number;net_paid_premium_budget_cny:number;risk_status:string;
    p95_liquidity_cny:number|null;liquidity_over_budget_frequency:number|null}}
export interface Task extends TaskRow {
  sources?:{file:string;sha256:string}[];
  settings:Settings;readonly?:boolean;legacy?:boolean;error?:string;selected?:string;
  progress?:Usage;usage?:Usage;expect?:string;feedback?:string;
  risk?:{checksum?:string;facts:{source?:string;path?:string;windows:{date:string;net:number;direction:string;existing?:number}[]};handoff?:{file:string;sha256:string;validated:boolean;validation:string};
    note?:{transmission:string;requirement:string;labels:string[];reference:Peer;caution:Peer;lesson:string;warning:string;gap:string};usage?:Usage};
  result?:{count:number;eligible:number;options:Option[];reference:string;recommendation?:string;backup?:string;
    advice?:{candidate:string;rationale?:string;priority?:string;explanation_source?:string};rules:object;model:object};
  events:{rev:number;time:string;label:string;actor:string;note:string;available:boolean;phase:string}[];
  draft?:{stamp:string;titles:string[]};paragraphs?:Record<string,string>;
  relations?:{relationId:string;effectiveness:{conclusion:string};measurement:{instrumentFV:number;hedgedPV:number;reserve:number};
    journals:{status:string;lines:{account:string;debit:number;credit:number}[]}[];document?:{markdown:string}}[];
}
export const phases:Record<string,string>={start:'准备识别',risk:'待审核风险识别',plan:'待决策 · 尚未出报告',
  report:'待审核报告草稿',designation:'待确认套期关系',entries:'待复核凭证',done:'已完成'};
const ops:Record<string,string>={risk:'风险识别',plan:'方案测算',draft:'生成草稿',publish:'核验归档',account:'会计处理',entries:'复核凭证'};
export function status(t:TaskRow){
  return t.status==='waiting'?phases[t.phase]:(ops[t.op||'']||'任务')+
    ({running:'中',queued:'排队中',failed:'未完成'} as Record<string,string>)[t.status];
}
export function locked(t:Task|undefined,key:string){
  if(!t)return '';
  if(['derivative','plans'].includes(key)&&!t.result&&['risk','start'].includes(t.phase))
    return '风险审核通过并完成测算后开放';
  if(key==='report'&&!t.archive&&!t.draft)return '审核方案并生成草稿后开放';
  if(key==='ledger'&&!t.relations&&!['designation','entries'].includes(t.phase))
    return t.phase==='done'?'本轮未开展会计演练':'指定新增方案并归档后开放';
  return '';
}
export function nextPage(t:TaskRow){
  const pages:Record<string,string>={start:'risk',risk:'risk',plan:'derivative',report:'report',designation:'ledger',entries:'ledger',done:'report'};
  return pages[t.phase]||'home';
}
export async function submit(data:object):Promise<string>{
  const res=await fetch('/desk/tasks',{method:'POST',headers:{'Content-Type':'application/json','X-Workbench':'v3'},body:JSON.stringify(data)});
  const body=await res.json();
  if(!res.ok)throw Error(res.status===409?'任务未提交 · '+(body.detail||'另一轮测算正在处理'):body.detail||'处理失败');
  return body.id;
}
const products:Record<string,string>={FUTURE:'期货',AMERICAN_CALL:'美式看涨',AMERICAN_PUT:'美式看跌',
  LISTED_COLLAR:'场内领口',OTC_COLLAR:'场外领口',OTC_ASIAN_CALL:'亚式看涨',OTC_ASIAN_PUT:'亚式看跌',
  OTC_BARRIER_CALL:'障碍看涨',OTC_BARRIER_PUT:'障碍看跌'};
export function caption(o?:Option){
  return o?.positions.map(p=>p.contract_month.slice(-2)+'月 '+(products[p.product]||p.product)+' '+p.quantity_tonnes+' 吨').join(' ＋ ')||'不新增套保';
}
