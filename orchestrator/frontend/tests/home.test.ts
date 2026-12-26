import {afterEach,beforeEach,test,expect,vi} from 'vitest';
import {mount,flushPromises,type VueWrapper} from '@vue/test-utils';
import Workspace from '../src/Workspace.vue';

const task={id:'V3-20261226-120000-1234abcd',rev:6,status:'waiting',phase:'risk',online:true,model:'DeepSeek',
  updated:'2026-12-26T12:00:00',settings:{objective:'compare',premium:240000,liquidity:810000,coverage:0.8,
  garch:false,short_options:false,path_options:true},events:[]};
const cases=[{company_id:'301358.SZ',company_name:'湖南裕能',source_type:'REAL'},
  {company_id:'300769.SZ',company_name:'德方纳米',source_type:'DEMO_ASSUMPTION'}];
const rows=[task,{...task,test:true,model:'测试接口'}];
const catalog={tasks:rows,items:[{stamp:'20261226-121212-123456',company:'此前归档'}],skipped:0};
let view:VueWrapper;
beforeEach(()=>{
  vi.stubGlobal('scrollTo',vi.fn());
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>({ok:true,json:async()=>
    url==='/desk/archive'?catalog:url==='/desk/cases'?cases:url==='/desk/recent'?rows:
    url.startsWith('/desk/tasks/')?{...task,readonly:url.includes('version=')}:[]})));
});
async function open(path='/'){
  history.replaceState(null,'',path);
  view=mount(Workspace);
  await flushPromises();
}
afterEach(async()=>{
  view?.unmount();
  // Let jsdom dispatch the previous navigation before installing the next window listener.
  await new Promise(resolve=>setTimeout(resolve,0));
  vi.unstubAllGlobals();history.replaceState(null,'','/');
});
const urls=()=>vi.mocked(fetch).mock.calls.map(c=>c[0]);
async function click(name:string){
  const button=view.findAll('button').find(b=>b.text()===name);
  expect(button).toBeDefined();
  await button!.trigger('click');
  await flushPromises();
}

test.each(['/','#home','#report//','#derivative//'])('landing %s never auto-selects a result',async path=>{
  await open(path);
  expect(urls().sort()).toEqual(['/desk/cases','/desk/recent']);
  expect(view.text()).toContain('开始一次风险分析');
  expect(view.text()).toContain('继续任务');
  expect(view.text()).not.toMatch(/风险管理报告|方案测算|此前归档|测试接口/);
  expect(view.find('.analysis-pane,iframe,.audit').exists()).toBe(false);
});
test('empty library of tasks still offers creation',async()=>{
  vi.mocked(fetch).mockImplementation(async()=>new Response('[]'));
  await open();
  expect(view.text()).toContain('尚无交互任务');
  await click('＋ 创建任务');
  expect(location.hash).toBe('#new//');
});
test('old server can show summaries without fetching any detail',async()=>{
  vi.mocked(fetch).mockImplementation(async url=>url==='/desk/recent'?new Response('',{status:404}):
    new Response(JSON.stringify(url==='/desk/archive'?catalog:cases)));
  await open();
  expect(view.findAll('.recent')).toHaveLength(1);
  expect(urls().sort()).toEqual(['/desk/archive','/desk/cases','/desk/recent']);
});
test('case library separates runnable template from peer references',async()=>{
  await open('#cases//');
  expect(view.findAll('.cards .primary')).toHaveLength(1);
  await click('仅供参考');
  expect(view.find('.cards .primary').exists()).toBe(false);
  expect(view.get('.cards').text()).toContain('德方纳米');
  await click('可测算');
  await click('用此案例新建 →');
  expect(location.hash).toBe('#new//sample');
});
test('task gates and home release the active task',async()=>{
  await open('#risk/'+task.id);
  for(const name of ['方案测算','风险管理报告','套期会计']){
    expect(view.get('nav [aria-label="'+name+'"]').attributes('disabled')).toBeDefined();
  }
  await click('← 返回首页');
  expect(location.hash).toBe('#start//');
  window.dispatchEvent(new HashChangeEvent('hashchange'));
  await flushPromises();
  expect(view.find('.audit').exists()).toBe(false);
  expect(view.text()).not.toContain(task.id);
  expect(view.get('h1').text()).toBe('开始一次风险分析');
});
test('history filters combine and target the selected revision',async()=>{
  await open('#archive//');
  await view.get('select[aria-label="运行模式"]').setValue('online');
  await view.get('select[aria-label="任务状态"]').setValue('waiting');
  await view.get('input[type=date]').setValue('2026-12-25');
  expect(view.find('tbody').exists()).toBe(false);
  await view.get('input[type=date]').setValue('2026-12-26');
  expect(view.findAll('tbody tr')).toHaveLength(1);
  await click('只读回看');
  expect(location.hash).toBe('#risk/'+task.id+'/v6');
});
test('copy preserves original revision settings but clears online consent',async()=>{
  await open('#new/'+task.id+'/v6');
  expect(urls()).toEqual(['/desk/tasks/'+task.id+'?version=6']);
  expect(view.get('.modes button[aria-pressed=true]').text()).toContain('离线');
  await view.get('form').trigger('submit');
  expect(view.text()).toContain('24 万元');
  expect(view.text()).toContain('80%');
  expect(view.text()).toContain('GARCH 关');
  expect(fetch).toHaveBeenCalledTimes(1);
});
test('online config check never initiates chargeable requests on its own',async()=>{
  await open('#new//sample');
  vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({configured:true,model:'DeepSeek'})));
  await view.findAll('.modes button')[1].trigger('click');
  await flushPromises();
  expect(view.text()).toContain('已配置');
  await view.get('form').trigger('submit');
  vi.stubGlobal('confirm',vi.fn(()=>false));
  await click('开始风险识别');
  expect(confirm).toHaveBeenCalledOnce();
  expect(fetch).toHaveBeenCalledTimes(1);
  expect(vi.mocked(fetch).mock.calls[0][1]).toEqual({});
});
