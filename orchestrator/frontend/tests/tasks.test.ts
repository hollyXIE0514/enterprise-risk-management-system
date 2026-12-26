import {afterEach,beforeEach,test,expect,vi} from 'vitest';
import {mount,flushPromises} from '@vue/test-utils';
import Workspace from '../src/Workspace.vue';

const id='V3-20261226-120000-a4000000';
const task={id,rev:3,status:'waiting',phase:'plan',model:'离线',events:[],
  settings:{objective:'compare',coverage:1,premium:350000,liquidity:850000},
  created:'2026-12-26',updated:'2026-12-26'};
const catalog={items:[{stamp:'20261218-185240-851667',relations:2}],tasks:[task]};
beforeEach(()=>{
  vi.stubGlobal('scrollTo',vi.fn());
  vi.stubGlobal('ResizeObserver',class {observe(){} disconnect(){}});
  vi.stubGlobal('fetch',vi.fn(async(url:string)=>({ok:true,json:async()=>
    url==='/desk/archive'?catalog:url.startsWith('/desk/tasks/'+id)?{...task,readonly:url.includes('version=')}:[]})));
});
afterEach(()=>{vi.unstubAllGlobals();history.replaceState(null,'','/')});
function mountAt(hash:string){
  history.replaceState(null,'',hash);
  return mount(Workspace);
}

test('unpublished report never uses a previous complete archive',async()=>{
  const view=mountAt('#report/'+id);
  try{
    await flushPromises();
    expect(view.text()).toContain('本轮报告尚未生成');
    expect(view.text()).toContain(id);
    expect(vi.mocked(fetch).mock.calls.map(c=>c[0])).toEqual(['/desk/tasks/'+id]);
    expect(view.find('iframe').exists()).toBe(false);
    await view.get('nav button[aria-label="方案测算"]').trigger('click');
    expect(location.hash).toBe('#derivative/'+id+'/');
  }finally{view.unmount()}
});

test('historical snapshot stays read only on navigation',async()=>{
  const view=mountAt('#report/'+id+'/v3');
  try{
    await flushPromises();
    expect(view.text()).toContain('历史快照');
    expect(view.find('.audit').exists()).toBe(false);
    await view.get('nav button[aria-label="风险识别"]').trigger('click');
    expect(location.hash).toBe('#risk/'+id+'/v3');
  }finally{view.unmount()}
});

test('new simulation only submits risk identification and has no subview tabs',async()=>{
  const view=mountAt('#derivative//new-1');
  try{
    await flushPromises();
    expect(view.find('.analysis-pane').exists()).toBe(false);
    await view.get('.recommended').trigger('click');
    await view.get('form').trigger('submit');
    expect(view.get('.wizard .primary').text()).toBe('开始风险识别');
    expect(fetch).not.toHaveBeenCalled();
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({id})));
    await view.get('.wizard .primary').trigger('click');
    await flushPromises();
    const sent=vi.mocked(fetch).mock.calls.find(c=>c[0]==='/desk/tasks')!;
    expect(JSON.parse(String(sent[1]?.body))).toMatchObject({action:'create',online:false,settings:{premium:350000}});
    expect(location.hash).toBe('#risk/'+id+'/');
  }finally{view.unmount()}
});

test('feedback required for rejection and approval carries revision',async()=>{
  vi.mocked(fetch).mockImplementation(async url=>new Response(JSON.stringify(
    url==='/desk/archive'?catalog:{...task,phase:'risk'})));
  const view=mountAt('#risk/'+id);
  try{
    await flushPromises();
    await view.get('.audit .line').trigger('click');
    expect(view.text()).toContain('说明原因');
    expect(vi.mocked(fetch).mock.calls.filter(c=>c[1]?.method==='POST')).toHaveLength(0);
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify({id})));
    await view.get('.audit .primary').trigger('click');
    await flushPromises();
    const sent=vi.mocked(fetch).mock.calls.find(c=>c[0]==='/desk/tasks')!;
    expect(JSON.parse(String(sent[1]?.body))).toMatchObject({id,rev:3,action:'approve'});
  }finally{view.unmount()}
});
