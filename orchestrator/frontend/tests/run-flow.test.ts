import { afterEach, expect, test, vi } from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import App from '../src/App.vue';

afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); });

test('demo preview shows twelve labeled chapters and stays separate from official report', async () => {
  const demo = { task_id: 'run-demo', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'NEED_MORE_DATA', gap_code: 'DEMO_ONLY_SOURCE',
    run_mode: 'demo', report_status: 'NOT_GENERATED' };
  const fetcher = vi.fn().mockImplementation(async (url: string) => ({ ok: true, status: 200,
    json: async () => url.endsWith('/demo-report-preview') ? {
      task_id: 'run-demo', generation_id: 'gen-1', input_hash: 'hash',
      report_type: 'DEMO_QUALITATIVE_PREVIEW', status: 'PREVIEW_ONLY',
      label: '模拟情景，非企业事实',
      scenario_quantity: { value: 2000, unit: '吨/月', source_type: 'DEMO_ASSUMPTION',
                           field_status: 'UNKNOWN', reference_id: 'mvp-fixture-v1' },
      risk_path: [{ step: 1, title: '商品业务关联', support_type: 'DEMO_ASSUMPTION',
        statement: '假设采购合成商品', premises: [], unknowns: ['真实业务'],
        reference_ids: ['demo-scenario-v1'] }],
      synthetic_sources: [{ source_id: 'mvp-fixture-v1', scope: '固定演示数量' },
                          { source_id: 'demo-scenario-v1', scope: '固定情景模板' }],
      claims: [{ claim_id: 'DEMO-PATH-1', statement: '假设采购合成商品',
        reference_ids: ['demo-scenario-v1'] },
        { claim_id: 'DEMO-QUANTITY', statement: '演示数量 2000 吨/月',
          reference_ids: ['mvp-fixture-v1'] }],
      chapters: Array.from({ length: 12 }, (_, index) => ({ number: index + 1, title: `章节${index + 1}`,
        label: '模拟情景，非企业事实', paragraphs: [`内容${index + 1}`], claim_ids: [] })),
      data_gaps: ['净敞口'], validation: { status: 'PASS' },
    } : demo }));
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-demo');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-demo'));
  await wrapper.get('button[name="demo-preview"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('章节12'));
  expect(wrapper.findAll('[data-demo-chapter]')).toHaveLength(12);
  expect(wrapper.text()).toContain('DEMO_ASSUMPTION');
  expect(wrapper.text()).toContain('模拟情景，非企业事实');
  expect(wrapper.text()).toContain('正式报告尚未生成');
  expect(wrapper.text()).toContain('假设采购合成商品');
  expect(wrapper.text()).toContain('真实业务');
  expect(wrapper.text()).toContain('demo-scenario-v1');
  expect(wrapper.text()).toContain('DEMO-QUANTITY');
  expect(fetcher).toHaveBeenCalledWith('/api/v1/runs/run-demo/demo-report-preview');
});

test('displayed demo preview is removed after another client changes the generation', async () => {
  const oldRun = { task_id: 'run-demo', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'NEED_MORE_DATA', gap_code: 'DEMO_ONLY_SOURCE',
    run_mode: 'demo', report_status: 'NOT_GENERATED' };
  let runReads = 0;
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/demo-report-preview')) return { ok: true, status: 200, json: async () => ({
      task_id: 'run-demo', generation_id: 'gen-1', input_version: 1,
      chapters: [{ number: 1, title: '旧预览', label: '模拟情景，非企业事实',
        paragraphs: ['旧内容'], claim_ids: [] }],
      scenario_quantity: { value: 2000, unit: '吨/月', source_type: 'DEMO_ASSUMPTION',
                           reference_id: 'mvp-fixture-v1' },
      risk_path: [], claims: [], synthetic_sources: [], data_gaps: [], validation: { status: 'PASS' },
    }) };
    runReads++;
    return { ok: true, status: 200, json: async () => runReads === 1 ? oldRun : {
      ...oldRun, generation_id: 'gen-2', input_version: 2, status: 'CREATED', gap_code: null,
    } };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-demo');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-1'));
  vi.useFakeTimers();
  await wrapper.get('button[name="demo-preview"]').trigger('click');
  await flushPromises();
  expect(wrapper.text()).toContain('旧预览');
  await vi.advanceTimersByTimeAsync(3000);
  await flushPromises();
  expect(wrapper.text()).toContain('gen-2');
  expect(wrapper.text()).not.toContain('旧预览');
});

test('late demo preview response cannot appear after a new generation', async () => {
  let resolvePreview: ((value: unknown) => void) | undefined;
  const demo = { task_id: 'run-demo', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'NEED_MORE_DATA', gap_code: 'DEMO_ONLY_SOURCE',
    run_mode: 'demo', report_status: 'NOT_GENERATED' };
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/demo-report-preview')) return new Promise((resolve) => { resolvePreview = resolve; });
    if (url.endsWith('/inputs')) return { ok: true, status: 200, json: async () => ({
      ...demo, generation_id: 'gen-2', input_version: 2, status: 'CREATED', gap_code: null,
    }) };
    return { ok: true, status: 200, json: async () => demo };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-demo');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-1'));
  await wrapper.get('button[name="demo-preview"]').trigger('click');
  await wrapper.get('input[name="corrected_company_name"]').setValue('牧原股份');
  await wrapper.get('form[name="correction"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  resolvePreview?.({ ok: true, status: 200, json: async () => ({
    task_id: 'run-demo', generation_id: 'gen-1', chapters: [{ number: 1, title: '旧内容',
      label: '模拟情景，非企业事实', paragraphs: ['旧内容'], claim_ids: [] }],
  }) });
  await flushPromises();
  expect(wrapper.text()).not.toContain('旧内容');
});

test('late refresh cannot roll back a locally updated generation', async () => {
  let resolveOldRefresh: ((value: unknown) => void) | undefined;
  const oldRun = { task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'NEED_MORE_DATA', report_status: 'NOT_GENERATED' };
  let reads = 0;
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/inputs')) return { ok: true, status: 200, json: async () => ({
      ...oldRun, company_name: '牧原股份', generation_id: 'gen-2', input_version: 2, status: 'CREATED',
    }) };
    reads++;
    if (reads === 1) return { ok: true, status: 200, json: async () => oldRun };
    return new Promise((resolve) => { resolveOldRefresh = resolve; });
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-1'));
  await wrapper.get('button[name="refresh"]').trigger('click');
  await wrapper.get('input[name="corrected_company_name"]').setValue('牧原股份');
  await wrapper.get('form[name="correction"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  resolveOldRefresh?.({ ok: true, status: 200, json: async () => oldRun });
  await flushPromises();
  expect(wrapper.text()).toContain('gen-2');
  expect(wrapper.text()).not.toContain('代次gen-1');
});

test('late refresh failure cannot replace the current task message', async () => {
  let rejectOldRefresh: ((reason?: unknown) => void) | undefined;
  const oldRun = { task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'NEED_MORE_DATA', report_status: 'NOT_GENERATED' };
  let reads = 0;
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/inputs')) return { ok: true, status: 200, json: async () => ({
      ...oldRun, company_name: '牧原股份', generation_id: 'gen-2', input_version: 2, status: 'CREATED',
    }) };
    reads++;
    if (reads === 1) return { ok: true, status: 200, json: async () => oldRun };
    return new Promise((_resolve, reject) => { rejectOldRefresh = reject; });
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-1'));
  await wrapper.get('button[name="refresh"]').trigger('click');
  await wrapper.get('input[name="corrected_company_name"]').setValue('牧原股份');
  await wrapper.get('form[name="correction"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  rejectOldRefresh?.(new Error('old request failed'));
  await flushPromises();
  expect(wrapper.text()).not.toContain('状态读取失败');
});

test('submitting revised risk evidence clears older audit and source views', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, options?: RequestInit) => {
    if (url.endsWith('/audit')) return { ok: true, status: 200, json: async () => ({
      generation_id: 'gen-1', identity: { status: 'CONFIRMED', company_id: '301358.SZ' },
      source_catalog: { source_ids: [], gap_codes: [] }, user_risk_evidence: null,
      riskcase_gate: null, local_review: null, report_status: 'NOT_GENERATED',
    }) };
    if (url.endsWith('/sources')) return { ok: true, status: 200, json: async () => ({
      generation_id: 'gen-1', catalog_version: 'v1', sources: [], gap_codes: [],
    }) };
    const updated = url.endsWith('/risk-evidence') && options?.method === 'POST';
    return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能新能源电池材料股份有限公司',
      generation_id: updated ? 'gen-2' : 'gen-1', input_version: updated ? 2 : 1,
      status: 'NEED_MORE_DATA', report_status: 'NOT_GENERATED',
      identity_status: 'CONFIRMED', company_id: '301358.SZ',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="audit"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('当前代次追溯：gen-1'));
  await wrapper.get('button[name="sources"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('人工定位的来源线索'));
  await wrapper.get('input[name="risk_commodity"]').setValue('碳酸锂');
  await wrapper.get('input[name="risk_period"]').setValue('当前业务');
  for (let i = 1; i <= 4; i++) await wrapper.get(`input[name="risk_statement_${i}"]`).setValue(`环节 ${i}`);
  for (let i = 2; i <= 4; i++) {
    await wrapper.get(`input[name="risk_premise_${i}"]`).setValue('若价格变化');
    await wrapper.get(`input[name="risk_unknown_${i}"]`).setValue('合同未知');
  }
  await wrapper.get('form[name="risk-evidence"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  expect(wrapper.text()).not.toContain('当前代次追溯：gen-1');
  expect(wrapper.text()).not.toContain('人工定位的来源线索');
});

test('current audit shows provenance gaps and keeps report blocked', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => ({ ok: true, status: 200,
    json: async () => url.endsWith('/audit') ? {
      task_id: 'run-1', generation_id: 'gen-2', input_version: 2,
      run_status: 'NEED_MORE_DATA', report_status: 'NOT_GENERATED',
      identity: { status: 'CONFIRMED', company_id: '301358.SZ', source_id: 'HYNE-2026-Q3' },
      source_catalog: { catalog_version: 'pilot-manual-leads-2026-11-02',
        status: 'MANUAL_LEADS_ONLY', source_ids: ['HYNE-2026-Q3'],
        gap_codes: ['SOURCE_RIGHTS_UNKNOWN', 'CONTENT_NOT_INGESTED'],
        permissions: { 'HYNE-2026-Q3': { AUTOMATED_FETCH: 'UNKNOWN', RAW_RETENTION: 'UNKNOWN',
                                        MODEL_TRANSFER: 'UNKNOWN', REPORT_EXPORT: 'UNKNOWN' } } },
      user_risk_evidence: { verification_status: 'USER_PROVIDED_UNCORROBORATED',
                            reference_ids: ['run-1:gen-2:user-risk:1'] },
      riskcase_gate: { structural_eligible: true, gap_codes: [] },
      riskcase_candidate: { status: 'LOCAL_ACCEPT_RECORDED', report_ready: false,
                            gap_codes: ['REVIEWER_AUTHENTICATION_NOT_VERIFIED'] },
      local_review: { decision: 'ACCEPT_AS_USER_PROVIDED', reviewer_authentication: 'NOT_VERIFIED' },
      events: [],
    } : { task_id: 'run-1', company_name: '湖南裕能新能源电池材料股份有限公司',
          generation_id: 'gen-2', input_version: 2, status: 'NEED_MORE_DATA',
          report_status: 'NOT_GENERATED', identity_status: 'CONFIRMED', company_id: '301358.SZ' },
  })));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="audit"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('当前代次追溯：gen-2'));
  expect(wrapper.text()).toContain('来源权限未知');
  expect(wrapper.text()).toContain('用户提供、未独立核实');
  expect(wrapper.text()).toContain('复核身份未认证');
  expect(wrapper.text()).toContain('报告未生成');
});

test('official source leads show unknown rights without claiming admitted evidence', async () => {
  const fetcher = vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/sources')) return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', generation_id: 'gen-1', catalog_version: 'pilot-manual-leads-2026-11-02',
      status: 'MANUAL_LEADS_ONLY', gap_codes: ['SOURCE_RIGHTS_UNKNOWN', 'CONTENT_NOT_INGESTED'],
      sources: [{ source_id: 'HYNE-2026-Q3', title: '湖南裕能 2026 年第三季度报告',
                  url: 'https://static.cninfo.com.cn/finalpage/2026-10-29/1225634382.PDF',
                  coverage_period: '2026 年第三季度', locator: '第 1 页',
                  record_status: 'MANUALLY_LOCATED_NOT_INGESTED',
                  permissions: { AUTOMATED_FETCH: 'UNKNOWN', RAW_RETENTION: 'UNKNOWN',
                                 MODEL_TRANSFER: 'UNKNOWN', REPORT_EXPORT: 'UNKNOWN' } }],
    }) };
    return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能新能源电池材料股份有限公司',
      generation_id: 'gen-1', input_version: 1, status: 'NEED_MORE_DATA',
      report_status: 'NOT_GENERATED', identity_status: 'CONFIRMED', company_id: '301358.SZ',
    }) };
  });
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="sources"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('湖南裕能 2026 年第三季度报告'));
  expect(wrapper.text()).toContain('自动获取：未知');
  expect(wrapper.text()).toContain('尚未进入证据库');
  expect(wrapper.get('a[href="https://static.cninfo.com.cn/finalpage/2026-10-29/1225634382.PDF"]')
    .attributes('rel')).toContain('noopener');
});

test('stale source lead response is not shown after generation changes', async () => {
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => ({ ok: true, status: 200,
    json: async () => url.endsWith('/sources')
      ? { generation_id: 'gen-old', sources: [{ title: '旧公告' }] }
      : { task_id: 'run-1', company_name: '湖南裕能新能源电池材料股份有限公司',
          generation_id: 'gen-new', input_version: 2, status: 'NEED_MORE_DATA',
          report_status: 'NOT_GENERATED', identity_status: 'CONFIRMED', company_id: '301358.SZ' },
  })));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="sources"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('输入已变化'));
  expect(wrapper.text()).not.toContain('旧公告');
});

test('riskcase candidate shows conditional scope and local review is not an approval', async () => {
  const calls: Array<{ url: string; options?: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, options?: RequestInit) => {
    calls.push({ url, options });
    if (url.endsWith('/audit')) return { ok: true, status: 200, json: async () => ({
      generation_id: 'gen-2', identity: { status: 'CONFIRMED', company_id: '301358.SZ' },
      source_catalog: { source_ids: [], gap_codes: [] }, user_risk_evidence: null,
      riskcase_gate: null, local_review: null, report_status: 'NOT_GENERATED',
    }) };
    if (url.endsWith('/riskcase-review')) return { ok: true, status: 200, json: async () => ({
      generation_id: 'gen-2', decision: 'ACCEPT_AS_USER_PROVIDED',
      reviewer_authentication: 'NOT_VERIFIED',
    }) };
    if (url.endsWith('/riskcase-candidate')) return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', generation_id: 'gen-2', status: 'STRUCTURAL_COMPLETE_UNREVIEWED',
      company_name: '湖南裕能新能源电池材料股份有限公司', company_id: '301358.SZ',
      commodity: '碳酸锂', period: '当前采购业务', report_ready: false,
      links: [{ kind: 'COMMODITY_BUSINESS_LINK', statement: '采购碳酸锂',
                allowed_claim_scope: 'USER_ASSERTION_ONLY', input_reference_id: 'ref-1' },
              { kind: 'EXPOSURE_DIRECTION', statement: '成本方向',
                allowed_claim_scope: 'CONDITIONAL_ONLY', input_reference_id: 'ref-2' }],
    }) };
    return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能新能源电池材料股份有限公司',
      generation_id: 'gen-2', input_version: 2, status: 'NEED_MORE_DATA',
      gap_code: 'RISKCASE_REVIEW_PENDING', report_status: 'NOT_GENERATED',
      identity_status: 'CONFIRMED', company_id: '301358.SZ',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="riskcase-candidate"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('仅可条件性表述'));
  await wrapper.get('button[name="audit"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('当前代次追溯：gen-2'));
  expect(wrapper.text()).toContain('身份未认证');
  await wrapper.get('input[name="reviewer_reference"]').setValue('reviewer-A');
  await wrapper.get('textarea[name="review_rationale"]').setValue('仅接受为用户陈述及条件性风险路径');
  await wrapper.get('form[name="riskcase-review"]').trigger('submit');
  await vi.waitFor(() => expect(calls.some((call) => call.url.endsWith('/riskcase-review'))).toBe(true));
  await vi.waitFor(() => expect(wrapper.text()).not.toContain('当前代次追溯：gen-2'));
  expect(wrapper.text()).toContain('报告仍未生成');
  expect(JSON.parse(String(calls.find((call) => call.url.endsWith('/riskcase-review'))?.options?.body))
    .expected_version).toBe(2);
});

test('confirmed task accepts a clearly uncorroborated four-link risk path', async () => {
  const calls: Array<{ url: string; options?: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, options?: RequestInit) => {
    calls.push({ url, options });
    return { ok: true, status: calls.length === 1 ? 201 : 200, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能新能源电池材料股份有限公司',
      generation_id: calls.length === 1 ? 'gen-1' : 'gen-2', input_version: calls.length,
      identity_status: 'CONFIRMED', company_id: '301358.SZ', status: 'CREATED',
      report_status: 'NOT_GENERATED',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  expect(wrapper.text()).toContain('未独立核实');
  await wrapper.get('input[name="risk_commodity"]').setValue('碳酸锂');
  await wrapper.get('input[name="risk_period"]').setValue('当前业务');
  for (let i = 1; i <= 4; i++) {
    await wrapper.get(`input[name="risk_statement_${i}"]`).setValue(`第 ${i} 环节`);
  }
  for (let i = 2; i <= 4; i++) {
    await wrapper.get(`input[name="risk_premise_${i}"]`).setValue(`若条件 ${i} 成立`);
    await wrapper.get(`input[name="risk_unknown_${i}"]`).setValue(`条件 ${i} 尚未核实`);
  }
  await wrapper.get('form[name="risk-evidence"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  expect(calls[1].url).toBe('/api/v1/runs/run-1/risk-evidence');
  const body = JSON.parse(String(calls[1].options?.body));
  expect(body.expected_version).toBe(1);
  expect(body.payload.links).toHaveLength(4);
  expect(body.payload.links[0].support_type).toBe('USER_PROVIDED');
  expect(body.payload.links[3].support_type).toBe('CONDITIONAL_INFERENCE');
});

test('submitting a company displays the durable task id', async () => {
  const fetcher = vi.fn().mockResolvedValue({
    ok: true, status: 201, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'CREATED', report_status: 'NOT_GENERATED',
    }),
  });
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  expect(fetcher).toHaveBeenCalledWith('/api/v1/runs', expect.objectContaining({ method: 'POST' }));
});

test('refresh shows missing data and report gate reason from API', async () => {
  const responses = [
    { ok: true, status: 201, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'CREATED', report_status: 'NOT_GENERATED',
    }) },
    { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'NEED_MORE_DATA', report_status: 'NOT_GENERATED',
    }) },
    { ok: false, status: 409, json: async () => ({
      code: 'REPORT_NOT_READY', status: 'NEED_MORE_DATA',
    }) },
  ];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => responses.shift()));
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="refresh"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('NEED_MORE_DATA'));
  await wrapper.get('button[name="report"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('REPORT_NOT_READY'));
});

test('correcting company name sends the current input version and shows new generation', async () => {
  const calls: Array<{ url: string; options?: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, options?: RequestInit) => {
    calls.push({ url, options });
    const changed = calls.length === 2;
    return { ok: true, status: changed ? 200 : 201, json: async () => ({
      task_id: 'run-1', company_name: changed ? '牧原股份' : '湖南裕能',
      generation_id: changed ? 'gen-2' : 'gen-1', input_version: changed ? 2 : 1,
      status: 'CREATED', report_status: 'NOT_GENERATED',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('input[name="corrected_company_name"]').setValue('牧原股份');
  await wrapper.get('form[name="correction"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('牧原股份'));
  expect(calls[1].url).toBe('/api/v1/runs/run-1/inputs');
  expect(JSON.parse(String(calls[1].options?.body))).toEqual({
    expected_version: 1, payload: { company_name: '牧原股份' },
  });
  expect(wrapper.text()).toContain('gen-2');
});

test('event history shows current generation events', async () => {
  const responses = [
    { ok: true, status: 201, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'CREATED', report_status: 'NOT_GENERATED',
    }) },
    { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', generation_id: 'gen-1',
      events: [{ status: 'CREATED', generation_id: 'gen-1' }, { status: 'RESEARCHING', generation_id: 'gen-1' }],
    }) },
  ];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => responses.shift()));
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="events"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.findAll('ol li').length).toBe(2));
  expect(wrapper.find('ol').text()).toContain('RESEARCHING');
});

test('retry after lost create response keeps the same idempotency key', async () => {
  const seen: string[] = [];
  const fetcher = vi.fn().mockImplementation(async (_url: string, options: RequestInit) => {
    seen.push(String((options.headers as Record<string, string>)['Idempotency-Key']));
    if (seen.length === 1) throw new Error('response lost');
    return { ok: true, status: 201, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'CREATED', report_status: 'NOT_GENERATED',
    }) };
  });
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('任务提交失败'));
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  expect(seen).toHaveLength(2);
  expect(seen[1]).toBe(seen[0]);
});

test('existing task can be reopened by task id after page reload', async () => {
  const fetcher = vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({
    task_id: 'run-existing', company_name: '牧原股份', generation_id: 'gen-2',
    input_version: 2, status: 'NEED_MORE_DATA', gap_code: 'LIVE_SOURCE_UNAVAILABLE',
    report_status: 'NOT_GENERATED',
  }) });
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-existing');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-existing'));
  expect(wrapper.text()).toContain('NEED_MORE_DATA');
  expect(fetcher).toHaveBeenCalledWith('/api/v1/runs/run-existing');
});

test('demo source is visibly labeled and does not look like a ready report', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 200, json: async () => ({
    task_id: 'run-demo', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'NEED_MORE_DATA', gap_code: 'DEMO_ONLY_SOURCE',
    report_status: 'NOT_GENERATED',
  }) }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-demo');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('DEMO_ONLY_SOURCE'));
  expect(wrapper.text()).toContain('演示假设');
  expect(wrapper.text()).toContain('不能作为真实企业报告');
});

test('explicit demo option is sent with task creation', async () => {
  const calls: RequestInit[] = [];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (_url: string, options: RequestInit) => {
    calls.push(options);
    return { ok: true, status: 201, json: async () => ({
      task_id: 'run-demo', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'CREATED', run_mode: 'demo', report_status: 'NOT_GENERATED',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('input[name="demo_mode"]').setValue(true);
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-demo'));
  expect(JSON.parse(String(calls[0].body))).toEqual({ company_name: '湖南裕能', run_mode: 'demo' });
  expect(wrapper.text()).toContain('演示任务');
});

test('demo checkpoint shows value together with its source and verification labels', async () => {
  const responses = [
    { ok: true, status: 200, json: async () => ({
      task_id: 'run-demo', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'NEED_MORE_DATA', gap_code: 'DEMO_ONLY_SOURCE',
      run_mode: 'demo', report_status: 'NOT_GENERATED',
    }) },
    { ok: true, status: 200, json: async () => ({
      task_id: 'run-demo', generation_id: 'gen-1', demo_only: true,
      quantity: { value: 2000, unit: '吨/月', source_type: 'DEMO_ASSUMPTION',
                  field_status: 'UNKNOWN', reference_id: 'mvp-fixture-v1' },
    }) },
  ];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => responses.shift()));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-demo');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-demo'));
  await wrapper.get('button[name="source"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('2000 吨/月'));
  expect(wrapper.text()).toContain('DEMO_ASSUMPTION');
  expect(wrapper.text()).toContain('UNKNOWN');
  expect(wrapper.text()).toContain('mvp-fixture-v1');
});

test('riskcase gate explains why enterprise risk conclusions are blocked', async () => {
  const responses = [
    { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', company_name: '湖南裕能', generation_id: 'gen-1',
      input_version: 1, status: 'NEED_MORE_DATA', run_mode: 'demo',
      gap_code: 'DEMO_ONLY_SOURCE', report_status: 'NOT_GENERATED',
    }) },
    { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', generation_id: 'gen-1', eligible: false,
      identity_status: 'UNCONFIRMED', commodity_link_status: 'UNKNOWN',
      risk_path_status: 'NOT_ASSESSED', assessment_mode: 'DEMO_ONLY',
      gap_codes: ['DEMO_ASSUMPTION_NOT_EVIDENCE', 'ENTITY_NOT_CONFIRMED',
                  'COMMODITY_LINK_NOT_VERIFIED', 'RISK_PATH_NOT_ASSESSED'],
      reference_ids: ['mvp-fixture-v1'],
    }) },
  ];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async () => responses.shift()));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="riskcase"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('主体身份尚未确认'));
  expect(wrapper.text()).toContain('具体商品业务关联缺少证据');
  expect(wrapper.text()).toContain('风险传导路径尚未评估');
  expect(wrapper.text()).toContain('不能形成企业风险结论');
});

test('ambiguous identity shows anchored candidates and accepts a choice without releasing a report', async () => {
  const calls: string[] = [];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string) => {
    calls.push(url);
    if (url.endsWith('/company-candidates')) return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', generation_id: 'gen-1',
      candidates: [{ company_id: 'A', legal_name: '甲公司',
        source_id: 'SRC-A',
        source_url: 'https://static.cninfo.com.cn/finalpage/2026-10-29/1225634382.PDF',
        source_locator: '第 1 页', verification_method: 'MANUALLY_LOCATED' },
        { company_id: 'B', legal_name: '乙公司', source_id: 'SRC-B',
          source_url: 'https://example.test/b', source_locator: '第 1 页',
          verification_method: 'MANUALLY_LOCATED' }],
    }) };
    return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', company_name: calls.length >= 3 ? '甲公司' : '同名企业',
      generation_id: calls.length >= 3 ? 'gen-2' : 'gen-1',
      input_version: calls.length >= 3 ? 2 : 1,
      identity_status: calls.length >= 3 ? 'CONFIRMED' : 'UNCONFIRMED',
      company_id: calls.length >= 3 ? 'A' : null,
      status: calls.length >= 3 ? 'CREATED' : 'IDENTITY_AMBIGUOUS',
      report_status: 'NOT_GENERATED',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-1');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-1'));
  await wrapper.get('button[name="candidates"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('甲公司'));
  expect(wrapper.text()).toContain('乙公司');
  expect(wrapper.get('a[href*="static.cninfo.com.cn"]').attributes('href')).toContain('1225634382.PDF');
  await wrapper.get('button[name="confirm-company"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('主体已确认'));
  expect(wrapper.text()).toContain('gen-2');
  expect(wrapper.text()).toContain('尚无经核验的企业研究报告');
});

test('unique verified pilot identity is shown as confirmed without a choice button', async () => {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, status: 201, json: async () => ({
    task_id: 'run-pilot', company_name: '湖南裕能新能源电池材料股份有限公司',
    company_id: '301358.SZ', identity_status: 'CONFIRMED',
    generation_id: 'gen-1', input_version: 1, status: 'CREATED',
    report_status: 'NOT_GENERATED',
  }) }));
  const wrapper = mount(App);
  await wrapper.get('input[name="company_name"]').setValue('湖南裕能');
  await wrapper.get('form').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('主体已确认'));
  expect(wrapper.find('button[name="candidates"]').exists()).toBe(false);
});

test('source stage system error offers a versioned retry', async () => {
  const seen: Array<{ url: string; options?: RequestInit }> = [];
  vi.stubGlobal('fetch', vi.fn().mockImplementation(async (url: string, options?: RequestInit) => {
    seen.push({ url, options });
    return { ok: true, status: 200, json: async () => ({
      task_id: 'run-error', company_name: '湖南裕能新能源电池材料股份有限公司',
      company_id: '301358.SZ', identity_status: 'CONFIRMED',
      generation_id: seen.length === 2 ? 'gen-2' : 'gen-1',
      input_version: seen.length === 2 ? 2 : 1,
      status: seen.length === 2 ? 'CREATED' : 'SYSTEM_ERROR',
      gap_code: seen.length === 2 ? null : 'SOURCE_STAGE_ERROR',
      report_status: 'NOT_GENERATED',
    }) };
  }));
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-error');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('SOURCE_STAGE_ERROR'));
  await wrapper.get('button[name="retry"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  expect(seen[1].url).toBe('/api/v1/runs/run-error/retry');
  expect(JSON.parse(String(seen[1].options?.body))).toEqual({ expected_version: 1 });
});

function readyRunFixture() {
  return { task_id: 'run-pipe', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'REPORT_READY', report_status: 'REPORT_READY',
    gap_code: null, run_mode: 'live', company_id: '301358.SZ', identity_status: 'CONFIRMED' };
}

function reportFixture() {
  return { kind: 'DerivReportResult', bundle_id: 'REPORT-gen-1', task_id: 'run-pipe',
    generation_id: 'gen-1', case_bundle_id: 'CASE-BUNDLE-gen-1',
    derivatives_bundle_id: 'DERIV-BUNDLE-gen-1',
    report_type: 'QUANTITATIVE_RESEARCH', report_status: 'REPORT_READY',
    chapters: Array.from({ length: 12 }, (_, index) => index === 3
      ? { chapter_number: 4, title: '需求与敞口', status: 'GAP',
          gap: { description: '期限未知', needed_inputs: '采购期限', next_action: '补充条款' } }
      : { chapter_number: index + 1, title: `章节${index + 1}`, status: 'CONTENT',
          content: `合成内容${index + 1}；条件性研究结果` }),
    claim_mappings: [{ claim_id: 'C-1', chapter_number: 1, anchor_type: 'EVIDENCE',
                       anchor_id: 'SYNTHETIC-EVIDENCE-1', model_run_id: null }],
    branch_statuses: [{ proposal_id: 'SYNTHETIC-PROPOSAL-1', exposure_id: 'SYNTHETIC-EXPOSURE-1',
                        branch_status: 'QUANTIFIED' }],
    validation_results: ['PASS'] };
}

test('official report renders current-generation chapters with conditional and synthetic markers', async () => {
  const run = readyRunFixture();
  const fetcher = vi.fn().mockImplementation(async (url: string) => ({ ok: true, status: 200,
    json: async () => url.endsWith('/report') ? reportFixture() : run }));
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-pipe');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-pipe'));
  await wrapper.get('button[name="report"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('第 12 章'));
  expect(wrapper.findAll('[data-report-chapter]')).toHaveLength(12);
  expect(wrapper.text()).toContain('合成内容1');
  expect(wrapper.text()).toContain('条件性研究结果');
  expect(wrapper.text()).toContain('QUANTIFIED');
  expect(wrapper.text()).toContain('定量研究');
  expect(wrapper.text()).toContain('缺口：期限未知');
  expect(wrapper.text()).toContain('所需输入：采购期限');
  expect(fetcher).toHaveBeenCalledWith('/api/v1/runs/run-pipe/report');
});

test('official report endpoint keeps 409 and explains corrected-input next action', async () => {
  const run = { task_id: 'run-blocked', company_name: '湖南裕能', generation_id: 'gen-1',
    input_version: 1, status: 'VALIDATION_FAILED', report_status: 'REPORT_BLOCKED',
    gap_code: 'CONTRACT_MISMATCH', run_mode: 'live', identity_status: 'CONFIRMED' };
  const fetcher = vi.fn().mockImplementation(async (url: string) => url.endsWith('/report')
    ? { ok: false, status: 409, json: async () => ({
        code: 'REPORT_NOT_READY', status: 'VALIDATION_FAILED', gap_code: 'CONTRACT_MISMATCH',
        next_action: 'CORRECT_INPUT_AND_RETRY' }) }
    : { ok: true, status: 200, json: async () => run });
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-blocked');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-blocked'));
  await wrapper.get('button[name="report"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('REPORT_NOT_READY'));
  expect(wrapper.text()).toContain('更正输入后以新代次重跑');
  expect(wrapper.findAll('[data-report-chapter]')).toHaveLength(0);
});

test('research summary and report are cleared when the generation changes', async () => {
  let generation = 'gen-1';
  const fetcher = vi.fn().mockImplementation(async (url: string) => {
    if (url.endsWith('/bundles')) {
      return { ok: true, status: 200, json: async () => generation === 'gen-1'
        ? { task_id: 'run-pipe', generation_id: 'gen-1', run_status: 'REPORT_READY', gap_code: null,
            stages: { riskcase: { kind: 'CaseAnalysisBundle', bundle_id: 'CASE-BUNDLE-gen-1',
                                  outcome: 'SUCCESS' },
                      derivreport: { kind: 'DerivReportResult', bundle_id: 'REPORT-gen-1',
                                     report_status: 'REPORT_READY' } } }
        : { ok: false, status: 409, json: async () => ({ code: 'BUNDLES_NOT_READY' }) } };
    }
    return { ok: true, status: 200, json: async () => ({
      ...readyRunFixture(), generation_id: generation,
      input_version: generation === 'gen-1' ? 1 : 2,
      status: generation === 'gen-1' ? 'REPORT_READY' : 'CREATED',
      report_status: generation === 'gen-1' ? 'REPORT_READY' : 'NOT_GENERATED' }) };
  });
  vi.stubGlobal('fetch', fetcher);
  const wrapper = mount(App);
  await wrapper.get('input[name="task_id"]').setValue('run-pipe');
  await wrapper.get('form[name="resume"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('run-pipe'));
  await wrapper.get('button[name="bundles"]').trigger('click');
  await vi.waitFor(() => expect(wrapper.text()).toContain('CASE-BUNDLE-gen-1'));
  // Another client corrects the input; the local view must drop stale results.
  generation = 'gen-2';
  await wrapper.get('input[name="corrected_company_name"]').setValue('牧原股份');
  await wrapper.get('form[name="correction"]').trigger('submit');
  await vi.waitFor(() => expect(wrapper.text()).toContain('gen-2'));
  await new Promise((resolve) => setTimeout(resolve, 0));
  expect(wrapper.text()).not.toContain('CASE-BUNDLE-gen-1');
  expect(wrapper.text()).not.toContain('REPORT-gen-1');
});
