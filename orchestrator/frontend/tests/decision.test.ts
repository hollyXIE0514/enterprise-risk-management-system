import {afterEach,beforeEach,expect,test,vi} from 'vitest';
import {flushPromises,mount} from '@vue/test-utils';
import TaskView from '../src/TaskView.vue';
import PlanHistory from '../src/PlanHistory.vue';
import type {Task} from '../src/tasks';

const settings={objective:'compare',premium:350000,liquidity:850000,coverage:.58,garch:true,
  short_options:true,path_options:true};
const leg={contract_month:'2026-09',product:'FUTURE',direction:1,quantity_tonnes:11};
function option(id:string, amount:number){
  const positions=id==='BASELINE'?[]:[leg];
  return {id,positions,views:[],contract:{legs:[],greeks:{status:'NOT_APPLICABLE'}},
    historical_excerpt:null,neighbours:[],holdouts:{repeat:{liquidity_over_budget_frequency:.2}},
    metrics:{stress_contributions_cny:{UP:amount,DOWN:-amount},stress_peak_liquidity_cny:{UP:0,DOWN:0},
      net_paid_premium_budget_cny:0,peak_cny:amount,worst_contribution_cny:-amount,
      risk_status:id==='BASELINE'?'CLEAR':'REVIEW',p95_liquidity_cny:amount,liquidity_over_budget_frequency:.1}};
}
function sample(){
  const result={count:3,eligible:2,reference:'F',options:[option('BASELINE',20000),option('F',10000)],
    rules:{objective:'compare',premium_budget_cny:350000,incremental_liquidity_budget_cny:850000,max_coverage:.58},
    exposure:{'2026-08-12':-45},model:{status:'READY'},sensitivity:{},
    decision:{windows:{'2026-08-12':[{kind:'浮动采购成本',tonnes:-50},{kind:'已有期货',tonnes:5}]},
      failures:{premium_budget_exceeded:1},previews:[
        {key:'liquidity',value:600000,eligible:1,reasons:['stress_liquidity_budget_exceeded'],
         same:false,positions:[],worst:-20000,peak:0,premium:0}]}};
  return {id:'V3-current',model:'离线',status:'waiting',phase:'plan',rev:9,run:'current',online:false,test:false,
    created:'',updated:'',settings:{...settings},result,events:[]} as Task;
}
const scroll=HTMLElement.prototype.scrollIntoView;
beforeEach(()=>{
  vi.stubGlobal('scrollTo',vi.fn());
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}});
  vi.stubGlobal('fetch',vi.fn());
  HTMLElement.prototype.scrollIntoView=vi.fn();
});
afterEach(()=>{HTMLElement.prototype.scrollIntoView=scroll;vi.unstubAllGlobals(); sessionStorage.clear()});

test('只读试算与审核隔离，填表不提交，正式退回按元和小数发送',async()=>{
  const task=sample();
  const view=mount(TaskView,{props:{t:task,page:'derivative'}});
  try{
    const root=view.get('.analysis-pane').element.shadowRoot!;
    const button=(selector:string)=>root.querySelector<HTMLButtonElement>(selector)!;
    const plan=view.get('.audit .primary').element as HTMLButtonElement;
    const before=JSON.stringify(task);
    expect(root.getElementById('decision-context')!.textContent).toContain('-45 吨 · 防涨');
    expect(root.getElementById('decision-outcome')!.textContent).toContain('复测 20%');
    expect(root.getElementById('decision-outcome')!.textContent).toContain('「持续下跌」改善最多');
    expect(root.querySelectorAll('.dv-plot .dv-row')).toHaveLength(3);
    button('[data-key=liquidity]').click();
    await flushPromises();
    expect(plan.disabled).toBe(true);
    expect(root.getElementById('decision-preview')!.textContent).toContain('原参照被排除');
    expect((root.getElementById('inspect') as HTMLSelectElement).value).toBe('F');
    expect(JSON.stringify(task)).toBe(before);
    button('[data-key=""]').click();
    await flushPromises();
    expect(plan.disabled).toBe(false);
    button('[data-key=liquidity]').click();
    button('.dv-trial button').click();
    await flushPromises();
    const inputs=view.findAll('.audit input[type=number]');
    expect(inputs.map(i=>(i.element as HTMLInputElement).value)).toEqual(['35','60','58']);
    expect(plan.disabled).toBe(true);
    expect(fetch).not.toHaveBeenCalled();
    await view.get('.audit textarea').setValue('降低资金上限');
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({id:task.id})));
    await view.get('.audit .actions .line').trigger('click');
    await flushPromises();
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls[0][1]?.body))).toMatchObject(
      {action:'returnRisk',settings:{...settings,liquidity:600000},rev:9});
  }finally{view.unmount()}
});

test('旧版本只读，切换查看不影响指定和报告',async()=>{
  const t={...sample(),readonly:true,selected:'F'};
  const view=mount(TaskView,{props:{t,page:'plans'}});
  try{
    const root=view.get('.analysis-pane').element.shadowRoot!;
    root.querySelector<HTMLButtonElement>('[data-key=liquidity]')!.click();
    expect(root.querySelector('.dv-trial button')).toBeNull();
    root.querySelector<HTMLButtonElement>('#comparison tbody button')!.click();
    expect(root.getElementById('decision-outcome')!.textContent).toContain('不新增套保');
    expect(t.selected).toBe('F');
    expect(view.find('.audit').exists()).toBe(false);
    expect(fetch).not.toHaveBeenCalled();
  }finally{view.unmount()}
});

test('同一任务正式重算对比区分程序参照、AI 与历史记录，不接受其他任务',async()=>{
  const t=sample();
  t.events=[3,6,12].map(rev=>({phase:'plan',available:true,rev,label:'测算完成',time:'',actor:'',note:''}));
  const old={...sample(),readonly:true,rev:6,run:'old',online:true};
  old.settings.liquidity=600000;
  old.result!.recommendation='BASELINE';
  old.result!.advice={candidate:'BASELINE',explanation_source:'VERIFIED_METRICS',rationale:'原版核验结论'};
  const view=mount(PlanHistory,{props:{task:t}});
  try{
    expect(view.findAll('option')).toHaveLength(3);
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(old)));
    await view.get('select').setValue('6');
    await flushPromises();
    expect(view.text()).toContain('60 万元 → 85 万元');
    expect(view.text()).toContain('原版核验结论');
    expect(view.text()).toContain('离线测算');
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({...old,id:'other',rev:3})));
    await view.get('select').setValue('3');
    await flushPromises();
    expect(view.text()).toContain('无法核对');
    expect(view.text()).not.toContain('原版核验结论');
    expect(vi.mocked(fetch).mock.calls.every(call=>!call[1]?.method)).toBe(true);
  }finally{view.unmount()}
});
