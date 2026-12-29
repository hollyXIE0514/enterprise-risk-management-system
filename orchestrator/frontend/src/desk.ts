export interface Archive {
  online?:boolean; workbench?:string;
  stamp: string; task: string; date: string; company: string; multi: boolean;
  status: string; model: string; selected?: string; focus?: string; anchors: number; relations: number;
  edition?: string;
}
export interface Study { task_id: string; run_mode: string; company_name: string; status: string }
export interface Case { period:string;direction_code:string; company_id:string;company_name:string;commodity:string;main_business:string;source_type:string }
export interface Plan {
  id:string;label:string;views:string[];risk_status:string;peak_cny:number;worst_contribution_cny:number;
  net_paid_premium_budget_cny:number;p95_liquidity_cny:number|null;liquidity_over_budget_frequency:number|null;
  stress_contributions_cny:Record<string,number>;stress_peak_liquidity_cny:Record<string,number>;
  legs:{label:string;structure:{quantity_tonnes:number;expiry:string};components:{side:string;right:string;
        quantity_tonnes:number;strike_cny_per_tonne?:number;entry_cny_per_tonne?:number;settlement:string}[]}[];
}
export interface Relation {
  relation_id:string;expiry:string;product:string;tonnes:number;legs:number;conclusion:string;balanced_cny:string;
  measurement:{instrumentFV:number;hedgedPV:number;reserve:number};
}
export interface Detail {
  stamp:string; company:string; date:string; files:string[]; plans:Plan[]; chapters:{title:string;body:string[]}[];
  policy?:{incremental_liquidity_budget_cny:number;premium_budget_cny:number;max_coverage:number};
  exposures:{maturity:string;net_sensitive_tonnes:number;hedge_existing:{value:number}}[];
  journals:Record<string,{account:string;debit:number;credit:number}[]>;
  summary:{task_id:string;generation_id:string;model_as_of:string;model_status?:string;comparison_id?:string;
    online?:{model:string;attempts:number;accepted:number;elapsed_ms:number;tokens:number|null;test:boolean;
      advice:{need:string;candidate:string;reason:string;review:string;
        version?:string;backup?:string;rationale?:string;backup_when?:string;
        riskcase?:{transmission:string;labels:string[];requirement:string;lesson:string;warning:string;gap:string;
          reference:{name:string;score:number};caution:{name:string;score:number}}};
      calls:{stage:string;ok:boolean;ms:number;tokens:number|null;id?:string}[]};
    candidates:number;eligible?:number;focus_id?:string;selected_id?:string;source_run?:string;pdf_sha256:string;
    riskcase?:{source_date:string;source_id:string;c1:number;c2:number;status:string};
    guard:{blocking:number;warnings:number};anchors:{valid:number;total:number};report_bundle:string;
    report_edition?:string;
    accounting:{status:string;relations?:Relation[];journal?:string;reserve?:number;conclusion?:string;limits?:string;generation_id?:string}};
}
export async function request<T>(path:string, post=false):Promise<T>{
  const res=await fetch('/desk/'+path,post?{method:'POST',headers:{'X-Workbench':'open'}}:{});
  if(!res.ok)throw new Error((await res.json().catch(()=>({}))).detail||'服务暂不可用，请检查工作台日志。');
  return res.json();
}
export const mode=(a:Archive)=>!a.multi?'期货回归':a.selected==='BASELINE'?'保留原套保':!a.selected?'仅报告':'已仿真指定';
export const editionLabel=(e?:string)=>e==='lite'?'精炼版':'详细版';
export const stampText=(s:string)=>s.slice(0,4)+'-'+s.slice(4,6)+'-'+s.slice(6,8)+' '+s.slice(9,11)+':'+s.slice(11,13)+':'+s.slice(13,15);
export const wan=(n:number|null)=>n==null?'—':(n/10000).toFixed(2);
export const pct=(n:number|null)=>n==null?'未计算':+(n*100).toFixed(2)+'%';
export const cny=(n:number)=>n.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
export function planName(p:Plan){
  return p.legs.map(l=>l.label+' '+l.structure.quantity_tonnes+' 吨').join(' ＋ ')||'不新增套保';
}
export const scenarios:Record<string,string>={FLAT:'价格不变',UP:'持续上涨',DOWN:'持续下跌',UP_THEN_DOWN:'先涨后跌',
 DOWN_THEN_UP:'先跌后涨',SPOT_BASIS_UP:'基差上升',SPOT_BASIS_DOWN:'基差下降'};
