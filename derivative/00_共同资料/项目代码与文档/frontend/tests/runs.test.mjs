import test from 'node:test';
import assert from 'node:assert/strict';
import { confirmCompany, createRun, getCompanyCandidates, getRun, ReportNotReady, retryRun } from '../src/api/runs.ts';

test('createRun sends only company name and idempotency key', async () => {
  let seen;
  const fetcher = async (url, options) => {
    seen = { url, options };
    return { ok: true, json: async () => ({ task_id: 'run-1', status: 'CREATED', generation_id: 'gen-1' }) };
  };
  const run = await createRun('湖南裕能', 'key-1', fetcher);
  assert.equal(seen.url, '/api/v1/runs');
  assert.equal(seen.options.headers['Idempotency-Key'], 'key-1');
  assert.deepEqual(JSON.parse(seen.options.body), { company_name: '湖南裕能' });
  assert.equal(run.task_id, 'run-1');
});

test('getRun preserves missing-data status from API', async () => {
  const fetcher = async () => ({ ok: true, json: async () => ({ task_id: 'run-1', status: 'NEED_MORE_DATA', generation_id: 'gen-1' }) });
  const run = await getRun('run-1', fetcher);
  assert.equal(run.status, 'NEED_MORE_DATA');
});

test('report gate reports 409 as not ready', async () => {
  const { getReport } = await import('../src/api/runs.ts');
  const fetcher = async () => ({ ok: false, status: 409, json: async () => ({ code: 'REPORT_NOT_READY' }) });
  await assert.rejects(() => getReport('run-1', fetcher), ReportNotReady);
});

test('report gate preserves next action for missing authorized source', async () => {
  const { getReport } = await import('../src/api/runs.ts');
  const fetcher = async () => ({ ok: false, status: 409, json: async () => ({
    code: 'REPORT_NOT_READY', status: 'NEED_MORE_DATA',
    next_action: 'PROVIDE_AUTHORIZED_SOURCE', gap_code: 'LIVE_SOURCE_UNAVAILABLE',
  }) });
  await assert.rejects(() => getReport('run-1', fetcher), (error) =>
    error instanceof ReportNotReady && error.nextAction === 'PROVIDE_AUTHORIZED_SOURCE');
});

test('candidate lookup and confirmation use current task and input version', async () => {
  const seen = [];
  const fetcher = async (url, options) => {
    seen.push({ url, options });
    return { ok: true, status: 200, json: async () => (
      options ? { task_id: 'run-1', input_version: 2, identity_status: 'CONFIRMED' }
        : { task_id: 'run-1', generation_id: 'gen-1', candidates: [{ company_id: '301358.SZ' }] }
    ) };
  };
  const candidates = await getCompanyCandidates('run-1', fetcher);
  const confirmed = await confirmCompany('run-1', 1, '301358.SZ', fetcher);
  assert.equal(candidates.candidates[0].company_id, '301358.SZ');
  assert.equal(confirmed.identity_status, 'CONFIRMED');
  assert.equal(seen[0].url, '/api/v1/runs/run-1/company-candidates');
  assert.equal(seen[1].url, '/api/v1/runs/run-1/company-confirmation');
  assert.deepEqual(JSON.parse(seen[1].options.body), {
    expected_version: 1, company_id: '301358.SZ',
  });
});

test('retry sends only current input version and returns a new generation', async () => {
  let seen;
  const fetcher = async (url, options) => {
    seen = { url, options };
    return { ok: true, status: 200, json: async () => ({
      task_id: 'run-1', input_version: 2, generation_id: 'gen-2', status: 'CREATED',
    }) };
  };
  const run = await retryRun('run-1', 1, fetcher);
  assert.equal(seen.url, '/api/v1/runs/run-1/retry');
  assert.deepEqual(JSON.parse(seen.options.body), { expected_version: 1 });
  assert.equal(run.generation_id, 'gen-2');
});
