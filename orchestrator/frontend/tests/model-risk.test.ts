import {afterEach, expect, test, vi} from 'vitest';
import markup from '../../../derivative/frontend/index.html?raw';
import {mountAnalysis} from '../../../derivative/frontend/app.js';

let dispose: (() => void) | undefined;
afterEach(() => { dispose?.(); vi.unstubAllGlobals(); });

function render(base=100, alternate=101, over=false, partial=false, dynamic?:object) {
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}});
  const root=document.createElement('div').attachShadow({mode:'open'});
  root.innerHTML=new DOMParser().parseFromString(markup,'text/html').body.innerHTML;
  const leg={offer_id:'Q',contract_month:'2026-07',product:'AMERICAN_PUT',direction:-1,quantity_tonnes:1};
  function plan(id:string, legs:typeof leg[]) {
    return {id,views:[],positions:legs,contract:{legs,greeks:{status:'NOT_APPLICABLE'}},
      historical_excerpt:null,neighbours:[],holdouts:{},
      metrics:{stress_contributions_cny:{},net_paid_premium_budget_cny:legs.length?base:0}};
  }
  const mark=(net:number)=>({net,premium:net,legs:[{method:'AMERICAN_FUTURES_TREE_300_STEPS'}]});
  const quote={product:leg.product,month:leg.contract_month,reason:'主估值已复核',terms:{},inputs:{},
    models:{LOGNORMAL_FUTURES:mark(base),BACHELIER:mark(alternate)},selected:'LOGNORMAL_FUTURES',
    excluded:partial?{DUPIRE:'未能复核'}:{}};
  function trial(changed:boolean) {
    return {switched:[],eligible:2,replaced:changed?['Q']:[],unavailable:[],removed:[],added:[],
      eligibility_changes:{},options:{BASELINE:{issues:[],replaced_positions:0,premium:0},
        selected:{issues:changed&&over?['premium_budget_exceeded']:[],replaced_positions:changed?1:0,
          premium:changed?alternate:base}}};
  }
  const result={options:[plan('BASELINE',[]),plan('selected',[leg])],reference:'BASELINE',
    rules:{objective:'compare',premium_budget_cny:100,incremental_liquidity_budget_cny:200,max_coverage:1},
    exposure:{},model:{status:'DISABLED'},sensitivity:{},dynamic,
    pricing:{records:{Q:quote},market:{status:'NO_INDEPENDENT_QUOTES'},
      trials:{ALL_OPTIONS:trial(true),OTC_COLLAR:trial(false)}}};
  dispose=mountAnalysis(root,{service:'offline',workflow:{result,selected:'selected',viewed:'BASELINE',
    start:async()=>{}},active:()=>false,archived:()=>{}});
  return root;
}

test('分期保护随方案切换，待复核指标不能显示为零',()=>{
  const current={net:4,delta:-1,gamma:null,vega:25,move:0,vol_pp:0,forward:1000,volatility:0.3};
  const window={quote_id:'Q',before:5,current,missing:{gamma:1},adverse:null,points:[current]};
  const root=render(100,101,false,false,{price_moves:[0],plans:{selected:{near:window}}});
  const panel=root.getElementById('dynamic-risk')!;
  expect(panel.textContent).toContain('部分指标待复价');
  expect(panel.querySelector('.dr-map button')!.textContent).toBe('+4');
  const buttons=panel.querySelectorAll<HTMLButtonElement>('.dr-bar button');
  buttons[1].click();
  expect(panel.querySelector('.dr-map button')!.textContent).toBe('—');
  buttons[2].click();
  expect(panel.querySelector('.dr-map button')!.textContent).toBe('+25');
  root.querySelector<HTMLButtonElement>('#comparison tbody button')!.click();
  expect(panel.hidden).toBe(true);
  expect(panel.textContent).toBe('');
});

test('人工指定优先展示，切换基准清空图表并可返回指定方案',()=>{
  const root=render(100,99.25);
  const text=(id:string)=>root.getElementById(id)!.textContent;
  expect(text('risk-plan')).toContain('人工指定');
  expect(text('risk-methods')).toContain('CRR 二叉树模型');
  expect(text('risk-methods')).toContain('300 步');
  expect(text('risk-review')).toContain('测算结果解读');
  expect(text('risk-review')).not.toContain('AI');
  expect(text('risk-charts')).toContain('对数正态期货模型');
  expect(text('risk-charts')).toContain('-0.75');
  expect(text('risk-metrics')).toContain('实际换模 1 组');
  expect(text('pricing-summary')).toContain('2 组换模');
  expect(text('risk-notes')).toContain('缺少同期独立报价');
  root.querySelector<HTMLButtonElement>('#comparison tbody button')!.click();
  expect(text('risk-charts')).toBe('');
  expect(text('risk-methods')).toBe('');
  expect(text('risk-review')).toBe('');
  expect(text('risk-metrics')).toBe('');
  expect(text('risk-notes')).toContain('不适用');
  root.querySelector<HTMLButtonElement>('#risk-plan button')!.click();
  expect(text('risk-metrics')).toContain('0.750%');
});

test.each([[100,100.5,'低'],[100,101,'中等'],[100,105,'高']])('敏感性和预算超限独立呈现 %s → %s',(base,next,level)=>{
  const root=render(base,next,true);
  const panel=root.getElementById('risk-metrics')!;
  expect(panel.textContent).toContain('权利金敏感性'+level);
  expect(panel.textContent).toContain('1 组超限');
  expect(root.getElementById('risk-review')!.textContent).toContain('换模可能突破预算');
});

test.each([[0,false,'基数过小'],[100,true,'对照不完整']])('不对零基数或不完整对照分档 %s / %s',(base,partial,note)=>{
  const panel=render(base,base,false,partial).getElementById('risk-metrics')!;
  expect(panel.textContent).toContain(note);
  expect(panel.textContent).not.toContain('敏感性低');
});
