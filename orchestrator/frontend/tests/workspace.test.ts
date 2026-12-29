import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import Workspace from '../src/Workspace.vue';

const stamp = '20261215-195516-081125';
const detail = {
  stamp, company:'测试企业', summary:{model_as_of:'2026-06-22',task_id:'TEST',candidates:1,
    anchors:{valid:1,total:1},guard:{blocking:0,warnings:0},accounting:{}},
  chapters:[{title:'测试摘要',body:['测试正文']}], plans:[], exposures:[], files:['report','sheet','audit']
};
function desk(page:string, data = detail) {
  history.replaceState(null,'', '#'+page+'/'+stamp);
  const fetcher = vi.fn(async (url:string) => ({ok:true, json:async () =>
    url==='/desk/archive' ? {items:[{stamp,multi:true,relations:0}],skipped:0} : data}));
  vi.stubGlobal('fetch',fetcher);
  return mount(Workspace);
}
beforeEach(()=>vi.stubGlobal('scrollTo',vi.fn()));
afterEach(()=>{vi.unstubAllGlobals();history.replaceState(null,'','/')});

test('report links stay on the opened archive and use the complete review service',async ()=>{
  const view=desk('report');
  try {
    await flushPromises();
    expect(view.get('a[href$="/file/report"]').attributes('href')).toBe('/desk/archive/'+stamp+'/file/report');
    expect(view.text()).toContain('测试正文');
    expect(view.text()).toContain('编辑报告')
    expect(view.text()).toContain('审核与版本')
    expect(view.text()).toContain('核查中心');
    expect(view.find('iframe').exists()).toBe(false);
  } finally {view.unmount()}
});
test('report-only archive does not open a ledger even by direct link',async ()=>{
  const view=desk('book');
  try {
    await flushPromises();
    expect(view.text()).toContain('本轮未创建账簿');
    expect(view.find('iframe').exists()).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(2);
  } finally {view.unmount()}
});
test('an archive mismatch blocks the handoff',async ()=>{
  const view=desk('review',{...detail,stamp:'20261215-195516-081126'});
  try {
    await flushPromises();
    expect(view.text()).toContain('归档与当前任务不匹配');
    expect(view.find('iframe').exists()).toBe(false);
  } finally {view.unmount()}
});
test('native report and independent accounting windows survive a navigation change',async ()=>{
  const view=desk('review');
  try {
    await flushPromises();
    const original=view.get('iframe').element;
    expect(original.src).toBe('http://127.0.0.1:8791/desk/'+stamp);
    history.replaceState(null,'','#accounting/'+stamp);
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    await flushPromises();
    const frames=view.findAll('iframe');
    expect(frames[0].element).toBe(original);
    expect(original.style.display).toBe('none');
    expect(frames[1].element.src).toBe('http://127.0.0.1:8792/');
  } finally {view.unmount()}
});


test('analysis uses the selected archive without loading the last global run',async ()=>{
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}});
  const saved={...detail,policy:{objective:'liquidity',premium_budget_cny:240000,
    incremental_liquidity_budget_cny:910000,max_coverage:.75,allow_short_options:false,
    allow_path_options:true},summary:{...detail.summary,model_status:'DISABLED'}};
  const view=desk('derivative',saved);
  try{
    await flushPromises();
    expect(view.find('iframe').exists()).toBe(false);
    const root=view.get('.analysis-pane').element.shadowRoot!;
    const control=(id:string)=>root.getElementById(id) as HTMLInputElement;
    expect(control('liquidity').value).toBe('91');
    expect(control('premium').value).toBe('24');
    expect(control('coverage').value).toBe('75');
    expect(control('objective').value).toBe('liquidity');
    expect(control('short-options').checked).toBe(false);
    expect(control('garch').checked).toBe(false);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(root.querySelector('.sidebar')).toBeNull();
    expect(Array.from(root.querySelectorAll('dialog'),dialog=>dialog.id).sort()).toEqual(
      ['greeks-dialog','pricing-dialog','record-dialog','replay-dialog']);
  }finally{view.unmount()}
});

test('task navigation keeps the archive and separates the demo ledger',async ()=>{
  const view=desk('report');
  try{
    await flushPromises();
    const link=view.get('nav button[aria-label="套期会计"]');
    await link.trigger('click');
    expect(location.hash).toBe('#ledger/'+stamp+'/');
    window.dispatchEvent(new HashChangeEvent('hashchange'));
    await flushPromises();
    expect(view.find('iframe').exists()).toBe(false);
    expect(view.find('.switcher button:disabled').text()).toBe('本轮账簿');
    expect(view.text()).toContain('独立演示库');
  }finally{view.unmount()}
});

test('only the active report for this task may request an editor jump',async ()=>{
  const view=desk('verify');
  try{
    await flushPromises();
    const source=view.get('iframe').element.contentWindow;
    const jump=(origin:string,archive:string)=>window.dispatchEvent(new MessageEvent('message',{
      origin,source,data:{type:'desk-report',page:'edit',stamp:archive,block:'blk-S01-01'}
    }));
    jump('http://127.0.0.1:8792',stamp);
    jump('http://127.0.0.1:8791',stamp+'0');
    expect(location.hash).toBe('#verify/'+stamp);
    jump('http://127.0.0.1:8791',stamp);
    expect(location.hash).toBe('#edit/'+stamp+'/blk-S01-01');
  }finally{view.unmount()}
});

test('a busy service cannot replace a new calculation with a different run',async ()=>{
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}});
  const view=desk('derivative');
  try{
    await flushPromises();
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({
      id:'other',status:'running'
    }),{status:409}));
    const root=view.get('.analysis-pane').element.shadowRoot!;
    root.getElementById('run')!.click();
    await flushPromises();
    expect(root.getElementById('run-status')?.textContent).toContain('另一轮测算');
    expect(root.getElementById('results')?.hidden).toBe(true);
  }finally{view.unmount()}
});

test('online mode checks configuration without sending a model request',async ()=>{
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}});
  const view=desk('derivative');
  try{
    await flushPromises();
    const root=view.get('.analysis-pane').element.shadowRoot!;
    const mode=root.getElementById('analysis-mode') as HTMLSelectElement;
    expect(mode.value).toBe('offline');
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({configured:false})));
    mode.value='online';
    mode.dispatchEvent(new Event('change'));
    await flushPromises();
    expect(root.getElementById('model-connection')?.textContent).toContain('未配置密钥');
    expect(root.getElementById('probe-model')?.hidden).toBe(true);
    expect(vi.mocked(fetch).mock.calls.at(-1)?.[0]).toContain('/api/online');
    expect(vi.mocked(fetch).mock.calls.at(-1)?.[1]).toEqual({});
  }finally{view.unmount()}
});

test('risk view shows the selected peer pair and management priorities from the archive',async ()=>{
  const riskcase={transmission:'窗口风险',requirement:'核对预算',labels:['资金占用','基差变化'],
    lesson:'可比口径',warning:'不可照搬',gap:'核实合同',
    reference:{name:'参照档案',score:0.71},caution:{name:'警示档案',score:0.75}};
  const data={...detail, summary:{...detail.summary,online:{advice:{riskcase}}}};
  const view=desk('risk',data);
  try{
    await flushPromises();
    for (const label of ['窗口风险','核对预算','资金占用、基差变化','参照档案','警示档案','核实合同'])
      expect(view.text()).toContain(label);
    expect(fetch).toHaveBeenCalledTimes(2);
  }finally{view.unmount()}
});
