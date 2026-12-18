<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref } from 'vue';
import { AccountingNotReady, confirmCompany, createRun, getAccounting, getBundles, getCompanyCandidates, getCurrentAudit, getDemoReportPreview, getEvents, getModelRuns, getReport, getRun, getRiskCaseCandidate, getRiskCaseGate, getSourceCheckpoint, getSources, getUserRiskEvidence, postAccountingAction, recordLocalRiskReview, ReportNotReady, resubmitAccounting, retryRun, submitUserRiskEvidence, updateRunInput, type AccountingAction, type AccountingRecord, type BundlesSummary, type CurrentAudit, type DemoReportPreview, type EntityCandidate, type LocalRiskReview, type ModelRunsResponse, type ReportResult, type RiskCaseCandidate, type RiskCaseGate, type RunEvent, type RunSummary, type SourceCheckpoint, type SourceLeadCatalog, type UserRiskEvidence } from './api/runs';

const companyName = ref('');
const demoMode = ref(false);
const resumeTaskId = ref('');
const run = ref<RunSummary | null>(null);
const busy = ref(false);
const error = ref('');
const reportMessage = ref('');
const correctedName = ref('');
const events = ref<RunEvent[]>([]);
const sourceCheckpoint = ref<SourceCheckpoint | null>(null);
const demoPreview = ref<DemoReportPreview | null>(null);
const sourceLeads = ref<SourceLeadCatalog | null>(null);
const currentAudit = ref<CurrentAudit | null>(null);
const riskcaseGate = ref<RiskCaseGate | null>(null);
const candidates = ref<EntityCandidate[]>([]);
const candidatesLoaded = ref(false);
const riskCommodity = ref('');
const riskRole = ref<'PURCHASE' | 'USE' | 'PRODUCE' | 'SALE'>('PURCHASE');
const riskPeriod = ref('');
const riskStatements = ref(['', '', '', '']);
const riskPremises = ref(['', '', '']);
const riskUnknowns = ref(['', '', '']);
const userRiskEvidence = ref<UserRiskEvidence | null>(null);
const riskcaseCandidate = ref<RiskCaseCandidate | null>(null);
const localReview = ref<LocalRiskReview | null>(null);
const reviewDecision = ref<LocalRiskReview['decision']>('RETURN_FOR_CORRECTION');
const reviewerReference = ref('');
const reviewRationale = ref('');
const bundlesSummary = ref<BundlesSummary | null>(null);
const modelRuns = ref<ModelRunsResponse | null>(null);
const officialReport = ref<ReportResult | null>(null);
const accounting = ref<AccountingRecord | null>(null);
const accountingMessage = ref('');
const accountingActor = ref('');
let poller: ReturnType<typeof setInterval> | undefined;
let refreshSerial = 0;
let pendingCreate: { name: string; mode: 'live' | 'demo'; key: string } | undefined;

async function refresh() {
  if (!run.value) return;
  const requestedTaskId = run.value.task_id;
  const requestedGeneration = run.value.generation_id;
  const requestedVersion = run.value.input_version;
  const requestSerial = ++refreshSerial;
  try {
    const latest = await getRun(requestedTaskId);
    if (requestSerial !== refreshSerial || !run.value || run.value.task_id !== requestedTaskId ||
        run.value.generation_id !== requestedGeneration || run.value.input_version !== requestedVersion) return;
    if (latest.generation_id !== run.value.generation_id) {
      sourceCheckpoint.value = null;
      demoPreview.value = null;
      sourceLeads.value = null;
      currentAudit.value = null;
      riskcaseGate.value = null;
      userRiskEvidence.value = null;
      riskcaseCandidate.value = null;
      localReview.value = null;
      bundlesSummary.value = null;
      modelRuns.value = null;
      officialReport.value = null;
      accounting.value = null;
      accountingMessage.value = '';
      events.value = [];
    }
    run.value = latest;
    error.value = '';
    if (!demoPreview.value && ['NEED_MORE_DATA', 'IDENTITY_AMBIGUOUS', 'REPORT_READY', 'SYSTEM_ERROR'].includes(run.value.status)) {
      clearInterval(poller);
      poller = undefined;
    }
  } catch {
    if (requestSerial === refreshSerial && run.value?.task_id === requestedTaskId &&
        run.value.generation_id === requestedGeneration && run.value.input_version === requestedVersion) {
      error.value = '状态读取失败，请稍后重试。';
    }
  }
}

async function submit() {
  const name = companyName.value.trim();
  const mode = demoMode.value ? 'demo' : 'live';
  if (!name || busy.value) return;
  busy.value = true;
  error.value = '';
  reportMessage.value = '';
  try {
    if (!pendingCreate || pendingCreate.name !== name || pendingCreate.mode !== mode) {
      pendingCreate = {
        name, mode, key: globalThis.crypto?.randomUUID?.() ?? `request-${Date.now()}-${Math.random()}`,
      };
    }
    run.value = await createRun(name, pendingCreate.key, fetch, mode);
    pendingCreate = undefined;
    events.value = [];
    sourceCheckpoint.value = null;
    demoPreview.value = null;
    sourceLeads.value = null;
    currentAudit.value = null;
    riskcaseGate.value = null;
    userRiskEvidence.value = null;
    riskcaseCandidate.value = null;
    localReview.value = null;
    bundlesSummary.value = null;
    modelRuns.value = null;
    officialReport.value = null;
    accounting.value = null;
    accountingMessage.value = '';
    candidates.value = [];
    candidatesLoaded.value = false;
    clearInterval(poller);
    poller = setInterval(refresh, 3000);
  } catch {
    error.value = '任务提交失败，请检查服务后重试。';
  } finally {
    busy.value = false;
  }
}

async function resume() {
  const taskId = resumeTaskId.value.trim();
  if (!taskId) return;
  try {
    run.value = await getRun(taskId);
    events.value = [];
    sourceCheckpoint.value = null;
    demoPreview.value = null;
    sourceLeads.value = null;
    currentAudit.value = null;
    riskcaseGate.value = null;
    userRiskEvidence.value = null;
    riskcaseCandidate.value = null;
    localReview.value = null;
    bundlesSummary.value = null;
    modelRuns.value = null;
    officialReport.value = null;
    accounting.value = null;
    accountingMessage.value = '';
    candidates.value = [];
    candidatesLoaded.value = false;
    error.value = '';
    clearInterval(poller);
    if (['CREATED', 'RESEARCHING', 'ANALYZING', 'COMPUTING', 'REPORT_VERIFYING'].includes(run.value.status)) {
      poller = setInterval(refresh, 3000);
    }
  } catch {
    error.value = '任务读取失败，请核对任务编号或稍后重试。';
  }
}

async function correctCompany() {
  if (!run.value || !correctedName.value.trim()) return;
  try {
    run.value = await updateRunInput(run.value.task_id, run.value.input_version, correctedName.value);
    correctedName.value = '';
    events.value = [];
    sourceCheckpoint.value = null;
    demoPreview.value = null;
    sourceLeads.value = null;
    currentAudit.value = null;
    riskcaseGate.value = null;
    userRiskEvidence.value = null;
    riskcaseCandidate.value = null;
    localReview.value = null;
    bundlesSummary.value = null;
    modelRuns.value = null;
    officialReport.value = null;
    accounting.value = null;
    accountingMessage.value = '';
    candidates.value = [];
    candidatesLoaded.value = false;
    error.value = '';
    clearInterval(poller);
    poller = setInterval(refresh, 3000);
  } catch {
    error.value = '企业名称更新失败。请刷新任务状态后重试。';
  }
}

async function loadCandidates() {
  if (!run.value) return;
  try {
    const result = await getCompanyCandidates(run.value.task_id);
    if (result.generation_id !== run.value.generation_id) {
      error.value = '任务输入已变化，请刷新后重新查看主体候选。';
      return;
    }
    candidates.value = result.candidates;
    candidatesLoaded.value = true;
    error.value = '';
  } catch {
    error.value = '主体候选读取失败，请稍后重试。';
  }
}

async function confirmCandidate(candidate: EntityCandidate) {
  if (!run.value) return;
  try {
    run.value = await confirmCompany(run.value.task_id, run.value.input_version, candidate.company_id);
    candidates.value = [];
    candidatesLoaded.value = false;
    events.value = [];
    sourceCheckpoint.value = null;
    demoPreview.value = null;
    sourceLeads.value = null;
    currentAudit.value = null;
    riskcaseGate.value = null;
    userRiskEvidence.value = null;
    riskcaseCandidate.value = null;
    localReview.value = null;
    bundlesSummary.value = null;
    modelRuns.value = null;
    officialReport.value = null;
    error.value = '';
    clearInterval(poller);
    poller = setInterval(refresh, 3000);
  } catch {
    error.value = '主体确认失败，请刷新任务状态和候选后重试。';
  }
}

async function retryFailedRun() {
  if (!run.value || run.value.status !== 'SYSTEM_ERROR') return;
  try {
    run.value = await retryRun(run.value.task_id, run.value.input_version);
    events.value = [];
    sourceCheckpoint.value = null;
    demoPreview.value = null;
    sourceLeads.value = null;
    currentAudit.value = null;
    riskcaseGate.value = null;
    userRiskEvidence.value = null;
    riskcaseCandidate.value = null;
    localReview.value = null;
    bundlesSummary.value = null;
    modelRuns.value = null;
    officialReport.value = null;
    accounting.value = null;
    accountingMessage.value = '';
    candidates.value = [];
    candidatesLoaded.value = false;
    reportMessage.value = '';
    error.value = '';
    clearInterval(poller);
    poller = setInterval(refresh, 3000);
  } catch {
    error.value = '重试失败，请刷新任务状态后再试。';
  }
}

async function loadEvents() {
  if (!run.value) return;
  try {
    events.value = await getEvents(run.value.task_id);
    error.value = '';
  } catch {
    error.value = '事件记录读取失败，请稍后重试。';
  }
}

async function loadSource() {
  if (!run.value) return;
  try {
    sourceCheckpoint.value = await getSourceCheckpoint(run.value.task_id);
    error.value = '';
  } catch {
    error.value = '来源检查点读取失败，请稍后重试。';
  }
}

async function loadDemoPreview() {
  if (!run.value || run.value.run_mode !== 'demo') return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  const inputVersion = run.value.input_version;
  try {
    const preview = await getDemoReportPreview(taskId);
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId ||
        run.value.input_version !== inputVersion || preview.generation_id !== generationId) return;
    demoPreview.value = preview;
    error.value = '';
    clearInterval(poller);
    poller = setInterval(refresh, 3000);
  } catch {
    if (run.value?.task_id === taskId && run.value.generation_id === generationId) {
      demoPreview.value = null;
      error.value = '演示预览尚未就绪，请先运行演示 worker 并刷新任务。';
    }
  }
}

async function loadSourceLeads() {
  if (!run.value) return;
  try {
    const catalog = await getSources(run.value.task_id);
    if (catalog.generation_id !== run.value.generation_id) {
      error.value = '输入已变化，请刷新后重新查看来源线索。';
      sourceLeads.value = null;
      return;
    }
    sourceLeads.value = catalog;
    error.value = '';
  } catch {
    error.value = '来源线索读取失败，请稍后重试。';
  }
}

async function loadCurrentAudit() {
  if (!run.value) return;
  try {
    const audit = await getCurrentAudit(run.value.task_id);
    if (audit.generation_id !== run.value.generation_id) {
      currentAudit.value = null;
      error.value = '输入已变化，请刷新后重新查看追溯信息。';
      return;
    }
    currentAudit.value = audit;
    error.value = '';
  } catch {
    error.value = '当前代次追溯信息读取失败，请稍后重试。';
  }
}

const gateMessages: Record<string, string> = {
  NO_AUTHORIZED_SOURCE: '没有获准使用的真实来源',
  DEMO_ASSUMPTION_NOT_EVIDENCE: '演示假设不能作为企业证据',
  ENTITY_NOT_CONFIRMED: '主体身份尚未确认',
  COMMODITY_LINK_NOT_VERIFIED: '具体商品业务关联缺少证据',
  RISK_PATH_NOT_ASSESSED: '风险传导路径尚未评估',
};

async function loadRiskCaseGate() {
  if (!run.value) return;
  try {
    riskcaseGate.value = await getRiskCaseGate(run.value.task_id);
    error.value = '';
  } catch {
    error.value = '风险证据门槛读取失败，请稍后重试。';
  }
}

async function submitRiskEvidence() {
  if (!run.value || run.value.identity_status !== 'CONFIRMED') return;
  try {
    run.value = await submitUserRiskEvidence(run.value.task_id, run.value.input_version, {
      commodity: riskCommodity.value.trim(), commodity_role: riskRole.value, period: riskPeriod.value.trim(),
      links: riskStatements.value.map((statement, index) => index === 0
        ? { support_type: 'USER_PROVIDED' as const, statement: statement.trim() }
        : { support_type: 'CONDITIONAL_INFERENCE' as const, statement: statement.trim(),
            premises: [riskPremises.value[index - 1].trim()], unknowns: [riskUnknowns.value[index - 1].trim()] }),
    });
    userRiskEvidence.value = null;
    sourceLeads.value = null;
    currentAudit.value = null;
    riskcaseCandidate.value = null;
    localReview.value = null;
    bundlesSummary.value = null;
    modelRuns.value = null;
    officialReport.value = null;
    riskcaseGate.value = null;
    events.value = [];
    error.value = '';
    clearInterval(poller);
    poller = setInterval(refresh, 3000);
  } catch {
    error.value = '风险资料提交失败，请检查四环节、主体和当前输入版本。';
  }
}

async function loadUserRiskEvidence() {
  if (!run.value) return;
  try {
    userRiskEvidence.value = await getUserRiskEvidence(run.value.task_id);
    error.value = '';
  } catch {
    error.value = '当前代次没有用户风险资料，或读取失败。';
  }
}

async function loadRiskCaseCandidate() {
  if (!run.value) return;
  try {
    const candidate = await getRiskCaseCandidate(run.value.task_id);
    if (candidate.generation_id !== run.value.generation_id) {
      error.value = '输入已变化，请刷新后重新查看风险路径。';
      return;
    }
    riskcaseCandidate.value = candidate;
    localReview.value = candidate.local_review ?? null;
    error.value = '';
  } catch {
    error.value = '当前代次尚无可查看的风险路径候选。';
  }
}

async function submitLocalReview() {
  if (!run.value || !riskcaseCandidate.value || !reviewerReference.value.trim() || !reviewRationale.value.trim()) return;
  try {
    localReview.value = await recordLocalRiskReview(run.value.task_id, run.value.input_version,
      riskcaseCandidate.value.generation_id, reviewDecision.value, reviewerReference.value.trim(), reviewRationale.value.trim());
    riskcaseCandidate.value.status = reviewDecision.value === 'ACCEPT_AS_USER_PROVIDED'
      ? 'LOCAL_ACCEPT_RECORDED' : 'LOCAL_RETURN_RECORDED';
    riskcaseCandidate.value.gap_codes = reviewDecision.value === 'ACCEPT_AS_USER_PROVIDED'
      ? ['REVIEWER_AUTHENTICATION_NOT_VERIFIED'] : ['LOCAL_REVIEW_RETURNED'];
    currentAudit.value = null;
    error.value = '';
  } catch {
    error.value = '复核意见未能登记。请核对当前代次、结构检查状态及是否已有记录。';
  }
}

async function checkReport() {
  if (!run.value) return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  try {
    const report = await getReport(taskId);
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId ||
        report.generation_id !== generationId) return;
    officialReport.value = report;
    reportMessage.value = '';
    error.value = '';
  } catch (cause) {
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId) return;
    officialReport.value = null;
    reportMessage.value = cause instanceof ReportNotReady
      ? ({
          PROVIDE_AUTHORIZED_SOURCE: 'REPORT_NOT_READY：请提供获准使用的资料，或等待数据渠道接入。',
          CONFIRM_LEGAL_ENTITY: 'REPORT_NOT_READY：请先确认企业法律主体。',
          RETRY_LATER: 'REPORT_NOT_READY：服务暂时不可用，请稍后重试。',
          WAIT_FOR_BUSINESS_REVIEW: 'REPORT_NOT_READY：用户提供的风险路径尚待业务复核。',
          CORRECT_INPUT_AND_RETRY: 'REPORT_NOT_READY：研究校验未通过；请更正输入后以新代次重跑。',
        }[cause.nextAction || ''] || 'REPORT_NOT_READY：研究尚未完成，请稍后查看。')
      : '报告读取失败，请稍后重试。';
  }
}

async function loadBundles() {
  if (!run.value) return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  try {
    const summary = await getBundles(taskId);
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId ||
        summary.generation_id !== generationId) {
      bundlesSummary.value = null;
      return;
    }
    bundlesSummary.value = summary;
    error.value = '';
  } catch {
    if (run.value?.task_id === taskId && run.value.generation_id === generationId) {
      bundlesSummary.value = null;
      error.value = '当前代次尚无研究结果（研究阶段包未就绪）。';
    }
  }
}

async function loadModelRuns() {
  if (!run.value) return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  try {
    const body = await getModelRuns(taskId);
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId ||
        body.generation_id !== generationId) {
      modelRuns.value = null;
      return;
    }
    modelRuns.value = body;
    error.value = '';
  } catch {
    if (run.value?.task_id === taskId && run.value.generation_id === generationId) {
      modelRuns.value = null;
      error.value = '当前代次尚无模型运行结果。';
    }
  }
}

const accountingStatusLabels: Record<string, string> = {
  NOT_SUBMITTED: '未提交（基座未配置会计服务或报告未就绪）',
  IMPORTED: '已导入会计系统，待人工审批',
  INPUT_BLOCKED: '输入不满足会计导入条件（不插补，按缺口补数）',
  SERVICE_UNAVAILABLE: '会计服务不可用，可稍后重新提交',
};

async function loadAccounting() {
  if (!run.value) return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  try {
    const record = await getAccounting(taskId);
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId ||
        record.generation_id !== generationId) {
      accounting.value = null;
      return;
    }
    accounting.value = record;
    accountingMessage.value = '';
    error.value = '';
  } catch (cause) {
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId) return;
    accounting.value = null;
    accountingMessage.value = cause instanceof AccountingNotReady
      ? ({
          ACCOUNTING_NOT_SUBMITTED: '会计阶段尚未提交：报告未就绪或基座未配置会计服务。',
          ACCOUNTING_NOT_IMPORTED: '会计包尚未成功导入，暂无关系可操作。',
          ACCOUNTING_NOT_CONFIGURED: '基座未配置会计服务地址（HEDGE_ACCOUNTING_BASE_URL）。',
          ACCOUNTING_ALREADY_SUBMITTED: '该代次已提交过会计导入，不能重复提交。',
          ACCOUNTING_NOT_READY: '报告未就绪，会计阶段等待报告完成。',
        }[cause.code] || '会计阶段尚未就绪。')
      : '会计状态读取失败，请稍后重试。';
  }
}

async function resubmit() {
  if (!run.value) return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  try {
    const record = await resubmitAccounting(taskId);
    if (!run.value || run.value.task_id !== taskId || run.value.generation_id !== generationId ||
        record.generation_id !== generationId) return;
    accounting.value = record;
    accountingMessage.value = '';
  } catch (cause) {
    if (cause instanceof AccountingNotReady) {
      accountingMessage.value = `重新提交被拒：${cause.code}。`;
    } else if (run.value?.task_id === taskId && run.value.generation_id === generationId) {
      accountingMessage.value = '重新提交失败，请稍后重试。';
    }
  }
}

async function runAccountingAction(action: AccountingAction, relationId?: string, decision?: string) {
  if (!run.value) return;
  const target = relationId ?? accounting.value?.relation_ids?.[0];
  if (!target) return;
  const taskId = run.value.task_id;
  const generationId = run.value.generation_id;
  try {
    await postAccountingAction(taskId, target, action, accountingActor.value, { decision });
    accountingMessage.value = `${action} 已由 ${accountingActor.value} 执行并记入审计。`;
    await loadAccounting();
  } catch (cause) {
    accountingMessage.value = cause instanceof Error && cause.message.includes('操作人')
      ? cause.message
      : `${action} 执行失败，请稍后重试。`;
  }
}

onMounted(() => {
  const task = new URLSearchParams(location.search).get('task');
  if (task) { resumeTaskId.value = task; void resume(); }
});
onUnmounted(() => clearInterval(poller));

// 管线脊柱：四棒串联的可视化派生状态（纯只读，不影响任何业务逻辑）
const spineStages = computed(() => {
  const s = run.value;
  const stages = bundlesSummary.value?.stages ?? {};
  const acct = accounting.value?.accounting_status;
  const late = s ? ['COMPUTING', 'REPORT_VERIFYING', 'REPORT_READY'].includes(s.status) : false;
  return [
    { key: 'riskcase', index: '壹', label: '风险诊断', agent: 'RiskCase',
      state: !s ? 'idle' : late || !!stages.riskcase ? 'done'
        : ['CREATED', 'RESEARCHING', 'ANALYZING'].includes(s.status) ? 'active'
        : s.status === 'NEED_MORE_DATA' ? 'blocked' : 'idle' },
    { key: 'derivative', index: '贰', label: '产品与合约', agent: 'Derivative',
      state: !s ? 'idle' : !!stages.derivative || s.status === 'REPORT_VERIFYING' || late ? 'done'
        : s.status === 'COMPUTING' ? 'active' : 'idle' },
    { key: 'derivreport', index: '叁', label: '综合报告', agent: 'DerivReport',
      state: !s ? 'idle' : s.status === 'REPORT_READY' ? 'done'
        : s.status === 'REPORT_VERIFYING' ? 'active'
        : s.status === 'VALIDATION_FAILED' ? 'blocked' : 'idle' },
    { key: 'accounting', index: '肆', label: '套期会计', agent: 'HedgeAccounting',
      state: acct === 'IMPORTED' ? 'done' : acct === 'INPUT_BLOCKED' || acct === 'SERVICE_UNAVAILABLE' ? 'blocked'
        : s?.status === 'REPORT_READY' ? 'active' : 'idle' },
  ];
});
</script>

<template>
  <main class="shell">
    <div class="grain" aria-hidden="true"></div>
    <aside class="spine" aria-hidden="true">
      <div class="spine-rail"></div>
      <div v-for="stage in spineStages" :key="stage.key" class="spine-node" :data-state="stage.state">
        <span class="spine-dot"></span>
        <span class="spine-index">{{ stage.index }}</span>
        <span class="spine-label">{{ stage.label }}</span>
        <span class="spine-agent">{{ stage.agent }}</span>
      </div>
    </aside>
    <div class="flow">
    <header class="masthead">
      <p class="eyebrow">企业智能风险管理系统 · 四智能体编排基座</p>
      <h1>商品价格风险研究</h1>
      <p class="intro">输入企业名称，启动可追溯的研究任务。资料不足时，系统会明确列出待补内容。</p>
    </header>
    <section class="card" aria-label="创建研究任务">
      <h2>创建任务</h2>
      <form @submit.prevent="submit">
        <label for="company">企业名称</label>
        <div class="input-row">
          <input id="company" v-model="companyName" name="company_name" autocomplete="organization" placeholder="例如：湖南裕能" required>
          <button type="submit" :disabled="busy">{{ busy ? '提交中…' : '开始研究' }}</button>
        </div>
        <label class="check-row"><input v-model="demoMode" name="demo_mode" type="checkbox">使用湖南裕能演示数据测试流程（演示假设不能作为真实企业报告）</label>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
    </section>
    <section class="card" aria-label="继续已有任务">
      <h2>继续已有任务</h2>
      <form name="resume" @submit.prevent="resume">
        <label for="resume-task">任务编号</label>
        <div class="input-row">
          <input id="resume-task" v-model="resumeTaskId" name="task_id" placeholder="输入已有任务编号" required>
          <button type="submit" class="secondary">打开任务</button>
        </div>
      </form>
    </section>
    <section v-if="run" class="card" aria-label="任务进度">
      <div class="section-head">
        <h2>任务进度</h2>
        <button name="refresh" class="secondary" type="button" @click="refresh">刷新状态</button>
      </div>
      <dl>
        <div><dt>企业</dt><dd>{{ run.company_name }}</dd></div>
        <div><dt>任务编号</dt><dd class="mono">{{ run.task_id }}</dd></div>
        <div><dt>状态</dt><dd class="status">{{ run.status }}</dd></div>
        <div><dt>输入版本</dt><dd>{{ run.input_version }}</dd></div>
        <div><dt>代次</dt><dd class="mono">{{ run.generation_id }}</dd></div>
        <div><dt>模式</dt><dd>{{ run.run_mode === 'demo' ? '演示任务' : '真实研究任务' }}</dd></div>
        <div><dt>法律主体</dt><dd>{{ run.identity_status === 'CONFIRMED' ? `主体已确认（${run.company_id}）` : '尚未确认' }}</dd></div>
      </dl>
      <p v-if="run.gap_code === 'DEMO_ONLY_SOURCE'" class="notice">演示假设仅用于流程测试，不能作为真实企业报告。当前仍需获准使用的真实来源数据。原因：DEMO_ONLY_SOURCE。</p>
      <p v-else-if="run.gap_code === 'RISKCASE_REVIEW_PENDING'" class="notice">四环节风险路径的结构检查已通过；用户资料未独立核实，尚需业务复核。报告仍未生成。</p>
      <p v-else-if="run.status === 'NEED_MORE_DATA'" class="notice">当前缺少可用的真实来源数据，研究不能继续。原因：{{ run.gap_code || '待确认' }}。请提供获准使用的资料，或等待数据渠道接入。</p>
      <p v-if="run.status === 'IDENTITY_AMBIGUOUS'" class="notice">企业主体存在歧义，需要确认法律主体后才能继续。</p>
      <div v-if="run.status === 'SYSTEM_ERROR'" class="notice">
        <p>来源处理暂时失败：{{ run.gap_code || '待确认' }}。任务已安全暂停，可重试当前输入。</p>
        <button name="retry" class="secondary" type="button" @click="retryFailedRun">重试研究</button>
      </div>
      <p class="demo-note">当前流程仅验证任务处理。尚无经核验的企业研究报告。</p>
      <form name="correction" class="correction" @submit.prevent="correctCompany">
        <label for="corrected-company">更正企业名称</label>
        <div class="input-row">
          <input id="corrected-company" v-model="correctedName" name="corrected_company_name" placeholder="填写确认后的企业全称" required>
          <button type="submit" class="secondary">更新输入</button>
        </div>
      </form>
      <form v-if="run.identity_status === 'CONFIRMED' && run.run_mode !== 'demo'" name="risk-evidence" class="correction" @submit.prevent="submitRiskEvidence">
        <h3>补充商品风险路径</h3>
        <p class="notice">以下内容作为用户提供资料保存，未独立核实。结构检查通过也不会自动生成报告。请勿填写密钥或敏感合同原文。</p>
        <label for="risk-commodity">具体商品</label>
        <input id="risk-commodity" v-model="riskCommodity" name="risk_commodity" required placeholder="例如：碳酸锂">
        <label for="risk-role">商品与企业的关系</label>
        <select id="risk-role" v-model="riskRole" name="risk_role">
          <option value="PURCHASE">采购</option><option value="USE">使用</option>
          <option value="PRODUCE">生产</option><option value="SALE">销售</option>
        </select>
        <label for="risk-period">适用期间或业务范围</label>
        <input id="risk-period" v-model="riskPeriod" name="risk_period" required placeholder="例如：当前采购业务">
        <div v-for="(_, index) in riskStatements" :key="index" class="risk-link">
          <label :for="`risk-statement-${index + 1}`">{{ ['企业与商品的业务关联', '敞口方向', '价格传导机制', '经营或现金流影响'][index] }}</label>
          <input :id="`risk-statement-${index + 1}`" v-model="riskStatements[index]" :name="`risk_statement_${index + 1}`" required :placeholder="index === 0 ? '写明企业如何采购、使用、生产或销售该商品' : '写明可能的风险路径'">
          <template v-if="index > 0">
            <input v-model="riskPremises[index - 1]" :name="`risk_premise_${index + 1}`" required placeholder="成立的前提（例如：若合同随市价调整）">
            <input v-model="riskUnknowns[index - 1]" :name="`risk_unknown_${index + 1}`" required placeholder="尚未知晓的条件（例如：实际合同定价未知）">
          </template>
        </div>
        <button type="submit" class="secondary">保存并重新检查风险路径</button>
      </form>
      <button v-if="run.identity_status === 'CONFIRMED' && run.run_mode !== 'demo'" name="user-risk-evidence" class="secondary" type="button" @click="loadUserRiskEvidence">查看当前用户资料</button>
      <div v-if="userRiskEvidence" class="notice">
        <strong>用户提供，未独立核实：{{ userRiskEvidence.commodity }}</strong>
        <p>适用范围：{{ userRiskEvidence.period }}；代次：{{ userRiskEvidence.generation_id }}</p>
        <ol><li v-for="link in userRiskEvidence.links" :key="link.reference_id">{{ link.statement }}（{{ link.support_type }}；{{ link.reference_id }}）</li></ol>
      </div>
      <button v-if="run.identity_status === 'CONFIRMED' && run.run_mode !== 'demo'" name="riskcase-candidate" class="secondary" type="button" @click="loadRiskCaseCandidate">查看风险路径候选</button>
      <div v-if="riskcaseCandidate" class="notice">
        <strong>RiskCase 候选：{{ riskcaseCandidate.commodity }}（{{ riskcaseCandidate.company_name }}）</strong>
        <p>期间／业务范围：{{ riskcaseCandidate.period }}。仅完成结构整理，尚非已核实的企业结论；报告仍未生成。</p>
        <ol><li v-for="link in riskcaseCandidate.links" :key="link.input_reference_id">
          {{ link.statement }}；{{ link.allowed_claim_scope === 'CONDITIONAL_ONLY' ? '仅可条件性表述' : '仅可标作用户陈述' }}；引用 {{ link.input_reference_id }}
          <span v-if="link.premises?.length">；前提：{{ link.premises.join('、') }}</span>
          <span v-if="link.unknowns?.length">；未知：{{ link.unknowns.join('、') }}</span>
        </li></ol>
        <p>本机复核记录不验证复核人身份，也不会将用户陈述变成公开证实事实。</p>
        <p v-if="riskcaseCandidate.gap_codes?.length">仍有缺口：{{ riskcaseCandidate.gap_codes.join('、') }}</p>
        <div v-if="localReview">
          <strong>已登记本机复核意见：{{ localReview.decision === 'ACCEPT_AS_USER_PROVIDED' ? '接受为用户提供的条件性路径' : '退回更正' }}</strong>
          <p>复核标识：{{ localReview.reviewer_reference }}；身份未认证；理由：{{ localReview.rationale }}</p>
        </div>
        <form v-else-if="run.status === 'NEED_MORE_DATA'" name="riskcase-review" class="correction" @submit.prevent="submitLocalReview">
          <h3>登记整条路径的本机复核意见</h3>
          <p>复核标识由填写者自行提供，身份未认证；此操作不批准报告。</p>
          <label for="reviewer-reference">复核标识</label>
          <input id="reviewer-reference" v-model="reviewerReference" name="reviewer_reference" required maxlength="80" placeholder="例如：内部复核编号">
          <label for="review-decision">复核意见</label>
          <select id="review-decision" v-model="reviewDecision" name="review_decision">
            <option value="RETURN_FOR_CORRECTION">退回更正</option>
            <option value="ACCEPT_AS_USER_PROVIDED">接受为用户提供的条件性路径</option>
          </select>
          <label for="review-rationale">理由</label>
          <textarea id="review-rationale" v-model="reviewRationale" name="review_rationale" required minlength="10" maxlength="1000" placeholder="说明已核对的范围与仍未知的条件"></textarea>
          <button type="submit" class="secondary">登记意见</button>
        </form>
      </div>
      <button v-if="run.status === 'IDENTITY_AMBIGUOUS'" name="candidates" class="secondary" type="button" @click="loadCandidates">查看主体候选</button>
      <div v-if="candidatesLoaded" class="notice">
        <p v-if="!candidates.length">当前没有可核对的主体候选，请更正名称或等待来源接入。</p>
        <div v-for="candidate in candidates" :key="candidate.company_id">
          <strong>{{ candidate.legal_name }}（{{ candidate.company_id }}）</strong>
          <p>人工定位：{{ candidate.source_locator }}；
            <a :href="candidate.source_url" target="_blank" rel="noopener noreferrer">查看原始公告</a>
          </p>
          <p>确认仅确定法律主体；商品风险、敞口和报告仍需另行核验。</p>
          <button name="confirm-company" class="secondary" type="button" @click="confirmCandidate(candidate)">确认该主体</button>
        </div>
      </div>
      <button name="events" class="secondary" type="button" @click="loadEvents">查看任务事件</button>
      <button name="audit" class="secondary" type="button" @click="loadCurrentAudit">查看当前代次追溯</button>
      <div v-if="currentAudit" class="notice">
        <strong>当前代次追溯：{{ currentAudit.generation_id }}</strong>
        <p>法律主体：{{ currentAudit.identity.status === 'CONFIRMED' ? currentAudit.identity.company_id : '未确认' }}；身份来源：{{ currentAudit.identity.source_id || '无' }}。</p>
        <p>来源目录：{{ currentAudit.source_catalog.source_ids.length }} 项人工定位线索；{{ currentAudit.source_catalog.gap_codes.includes('SOURCE_RIGHTS_UNKNOWN') ? '来源权限未知' : '无可用来源权限结论' }}；尚未由目录自动取得正文。</p>
        <p>风险资料：{{ currentAudit.user_risk_evidence ? '用户提供、未独立核实' : '当前代次未提供' }}<span v-if="currentAudit.user_risk_evidence">；引用 {{ currentAudit.user_risk_evidence.reference_ids.join('、') }}</span>。</p>
        <p>结构检查：{{ currentAudit.riskcase_gate ? (currentAudit.riskcase_gate.structural_eligible ? '结构满足门槛，仍需独立核查' : currentAudit.riskcase_gate.gap_codes.join('、')) : '尚未完成' }}。</p>
        <p>本机复核：{{ currentAudit.local_review ? `${currentAudit.local_review.decision}；复核身份未认证` : '尚无当前代次记录' }}。</p>
        <p>{{ currentAudit.report_status === 'NOT_GENERATED' ? '报告未生成' : `报告状态：${currentAudit.report_status}` }}。</p>
      </div>
      <ol v-if="events.length"><li v-for="(event, index) in events" :key="index">{{ event.status }}<span v-if="event.gap_code">：{{ event.gap_code }}</span><time v-if="event.occurred_at" :datetime="event.occurred_at">（{{ event.occurred_at }}）</time></li></ol>
      <button v-if="run.gap_code === 'DEMO_ONLY_SOURCE'" name="source" class="secondary" type="button" @click="loadSource">查看演示来源</button>
      <button v-if="run.run_mode === 'demo' && run.gap_code === 'DEMO_ONLY_SOURCE'" name="demo-preview" class="secondary" type="button" @click="loadDemoPreview">查看 12 章模拟报告预览</button>
      <section v-if="demoPreview" class="demo-preview" aria-label="模拟报告预览">
        <h3>模拟定性报告预览</h3>
        <p class="notice">模拟情景，非企业事实；正式报告尚未生成。该预览不含企业适用产品、估值或回测。</p>
        <p>演示数量：{{ demoPreview.scenario_quantity.value }} {{ demoPreview.scenario_quantity.unit }}；{{ demoPreview.scenario_quantity.source_type }}；引用 {{ demoPreview.scenario_quantity.reference_id }}。</p>
        <p>校验：{{ demoPreview.validation.status }}；当前代次 {{ demoPreview.generation_id }}。</p>
        <h4>四环节模拟风险路径</h4>
        <ol><li v-for="step in demoPreview.risk_path" :key="step.step">
          <strong>{{ step.title }}（{{ step.support_type }}）</strong>：{{ step.statement }}
          <span v-if="step.premises.length"> 前提：{{ step.premises.join('、') }}。</span>
          <span v-if="step.unknowns.length"> 未知：{{ step.unknowns.join('、') }}。</span>
          <span> 情景来源：{{ step.reference_ids.join('、') }}。</span>
        </li></ol>
        <h4>情景主张与合成来源</h4>
        <ul><li v-for="claim in demoPreview.claims" :key="claim.claim_id">
          {{ claim.claim_id }}：{{ claim.statement }}；引用 {{ claim.reference_ids.join('、') }}
        </li></ul>
        <p>来源类型均为演示假设：{{ demoPreview.synthetic_sources.map((source) => `${source.source_id}（${source.scope}）`).join('、') }}。</p>
        <article v-for="chapter in demoPreview.chapters" :key="chapter.number" data-demo-chapter>
          <h4>第 {{ chapter.number }} 章 {{ chapter.title }}</h4>
          <p class="demo-label">{{ chapter.label }}</p>
          <p v-for="(paragraph, index) in chapter.paragraphs" :key="index">{{ paragraph }}</p>
          <small v-if="chapter.claim_ids.length">情景主张：{{ chapter.claim_ids.join('、') }}</small>
        </article>
        <p>待补信息：{{ demoPreview.data_gaps.join('、') }}</p>
      </section>
      <button v-if="run.run_mode !== 'demo'" name="sources" class="secondary" type="button" @click="loadSourceLeads">查看官方资料线索</button>
      <div v-if="sourceLeads" class="notice">
        <strong>人工定位的来源线索，尚未进入证据库</strong>
        <p>目录版本：{{ sourceLeads.catalog_version }}；任务代次：{{ sourceLeads.generation_id }}。公开链接不代表自动获取、留存或模型使用已获授权。</p>
        <p v-if="!sourceLeads.sources.length">{{ sourceLeads.gap_codes.includes('ENTITY_NOT_CONFIRMED') ? '法律主体未确认，不能列出企业专属资料。' : '该主体暂无人工定位的官方资料线索。' }}</p>
        <ul><li v-for="lead in sourceLeads.sources" :key="lead.source_id">
          <a :href="lead.url" target="_blank" rel="noopener noreferrer">{{ lead.title }}</a>
          （{{ lead.coverage_period }}；{{ lead.locator }}；{{ lead.source_id }}）
          <p>自动获取：未知；原文留存：未知；模型传输：未知；报告导出：未知。只可作为人工核查入口。</p>
        </li></ul>
      </div>
      <div v-if="sourceCheckpoint" class="notice">
        <strong>演示假设，不能用于真实企业结论</strong>
        <p>模拟数量：{{ sourceCheckpoint.quantity.value }} {{ sourceCheckpoint.quantity.unit }}</p>
        <p>来源类型：{{ sourceCheckpoint.quantity.source_type }}；字段状态：{{ sourceCheckpoint.quantity.field_status }}；引用：{{ sourceCheckpoint.quantity.reference_id }}</p>
      </div>
      <button v-if="run.status === 'NEED_MORE_DATA'" name="riskcase" class="secondary" type="button" @click="loadRiskCaseGate">查看风险研究缺口</button>
      <div v-if="riskcaseGate" class="notice">
        <strong>{{ riskcaseGate.eligible ? '风险路径结构门槛已通过，仍待业务与来源复核' : '证据门槛未通过，不能形成企业风险结论' }}</strong>
        <ul><li v-for="code in riskcaseGate.gap_codes" :key="code">{{ gateMessages[code] || code }}</li></ul>
      </div>
      <button v-if="run.run_mode !== 'demo'" name="bundles" class="secondary" type="button" @click="loadBundles">查看研究结果（当前代次）</button>
      <div v-if="bundlesSummary" class="notice">
        <strong>当前代次研究阶段状态：{{ bundlesSummary.generation_id }}</strong>
        <ol>
          <li v-for="(stage, key) in bundlesSummary.stages" :key="key">
            {{ key }}：{{ stage.kind }}；包 {{ stage.bundle_id }}
            <span v-if="stage.outcome">；结果 {{ stage.outcome }}</span>
            <span v-if="stage.report_status">；报告 {{ stage.report_status }}</span>
            <span v-if="stage.accounting_status">；会计 {{ stage.accounting_status }}</span>
            <span v-if="stage.recorded_as_gap">；以缺口记录（{{ stage.recorded_as_gap }}）</span>
          </li>
        </ol>
        <p v-if="bundlesSummary.run_status === 'VALIDATION_FAILED'">校验未通过（{{ bundlesSummary.gap_code }}）；请更正输入后重跑。</p>
        <p>以下结果按当前代次读取；输入更正后旧结果不再显示。</p>
      </div>
      <button v-if="bundlesSummary?.stages.derivative && !bundlesSummary.stages.derivative.recorded_as_gap" name="model-runs" class="secondary" type="button" @click="loadModelRuns">查看模型运行</button>
      <div v-if="modelRuns" class="notice">
        <strong>模型运行（研究估值，不是市场报价）</strong>
        <div v-for="run_item in modelRuns.model_runs" :key="run_item.model_run_id">
          <strong>{{ run_item.model_run_id }}：{{ run_item.model_version }}</strong>
          <p>行情基准日：{{ run_item.market_as_of }}；核验状态：{{ run_item.validation_status }}。</p>
          <ul><li v-for="(value, key) in run_item.results" :key="key">{{ key }}：{{ value.value }} {{ value.unit }}</li></ul>
          <p v-if="run_item.limitations.length">局限：{{ run_item.limitations.join('；') }}</p>
        </div>
        <p v-if="modelRuns.data_gaps.length">产品缺口：{{ modelRuns.data_gaps.join('、') }}</p>
      </div>
      <button name="report" class="secondary" type="button" @click="checkReport">查看报告状态</button>
      <p v-if="reportMessage" role="status">{{ reportMessage }}</p>
      <section aria-label="套期会计">
        <button name="accounting" class="secondary" type="button" @click="loadAccounting">查看套期会计状态（第四阶段）</button>
        <p v-if="accountingMessage" role="status">{{ accountingMessage }}</p>
        <div v-if="accounting" class="notice">
          <strong>套期会计（{{ accountingStatusLabels[accounting.accounting_status] || accounting.accounting_status }}）</strong>
          <p v-if="accounting.demo_only">演示数据链路：会计导入同样只承载演示假设，不得用于真实记账。</p>
          <p v-if="accounting.accounting_bundle_id">会计包：{{ accounting.accounting_bundle_id }}<span v-if="accounting.batch_id">；导入批次 {{ accounting.batch_id }}</span></p>
          <ul v-if="accounting.relation_ids?.length"><li v-for="relationId in accounting.relation_ids" :key="relationId">套期关系 {{ relationId }}</li></ul>
          <ul v-if="accounting.gaps?.length"><li v-for="(gap, index) in accounting.gaps" :key="index">{{ gap.path }}：{{ gap.issue }}</li></ul>
          <ul v-if="accounting.warnings?.length"><li v-for="(warning, index) in accounting.warnings" :key="index">提示：{{ warning.path }}：{{ warning.issue }}</li></ul>
          <template v-if="accounting.accounting_status === 'IMPORTED' && accounting.relation_ids?.length">
            <span class="seal-stamp" aria-hidden="true">已<br>导<br>入</span>
            <label>操作人（必填，记入审计）：<input v-model="accountingActor" name="accounting-actor" type="text" placeholder="真实操作人姓名" /></label>
            <div v-for="relationId in accounting.relation_ids" :key="relationId">
              <b>{{ relationId }}</b>
              <button class="secondary" type="button" @click="runAccountingAction('approve', relationId, 'approved')">审批关系</button>
              <button class="secondary" type="button" @click="runAccountingAction('test', relationId)">运行有效性测试</button>
              <button class="secondary" type="button" @click="runAccountingAction('entries', relationId)">生成凭证草稿</button>
              <button class="secondary" type="button" @click="runAccountingAction('entries_review', relationId)">复核凭证</button>
            </div>
            <p>
              <button class="secondary" type="button" @click="runAccountingAction('close', undefined)">期间关账</button>
            </p>
            <p class="notice">人工环节：审批需复核角色、测试与凭证需会计角色、关账需复核角色；基座只记录操作人并转发，不替任何人审批。</p>
          </template>
          <button v-if="accounting.accounting_status === 'SERVICE_UNAVAILABLE'" class="secondary" type="button" @click="resubmit">重新提交会计导入</button>
        </div>
      </section>
      <section v-if="officialReport" class="demo-preview" aria-label="正式研究报告">
        <h3>研究报告（{{ officialReport.report_type === 'QUANTITATIVE_RESEARCH' ? '定量研究' : '定性研究' }}）</h3>
        <p class="notice">报告按当前代次文本展示；正文中的来源文本不作为代码执行。条件性推断与合成标记均以原文呈现。</p>
        <p>报告状态：{{ officialReport.report_status }}；核验：{{ officialReport.validation_results.join('、') }}；代次 {{ officialReport.generation_id }}。</p>
        <p>分支状态：<span v-for="branch in officialReport.branch_statuses" :key="branch.proposal_id">{{ branch.proposal_id }}＝{{ branch.branch_status }}；</span></p>
        <article v-for="chapter in officialReport.chapters" :key="chapter.chapter_number" data-report-chapter>
          <h4>第 {{ chapter.chapter_number }} 章 {{ chapter.title }}</h4>
          <template v-if="chapter.status === 'CONTENT'">
            <p v-for="(paragraph, index) in [chapter.content]" :key="index">{{ paragraph }}</p>
          </template>
          <template v-else>
            <p class="demo-label">本章为缺口说明</p>
            <p>缺口：{{ chapter.gap?.description }}；所需输入：{{ chapter.gap?.needed_inputs }}；下一步：{{ chapter.gap?.next_action }}</p>
          </template>
        </article>
      </section>
    </section>
    </div>
  </main>
</template>

<style>
/* ============================================================
   企业智能套保风险系统 · 编排基座
   设计语言：账册 × 墨蓝 × 朱砂 —— 机构风控审计终端
   ============================================================ */
:root {
  --ink-950: #0a0e15;
  --ink-900: #0e1420;
  --ink-800: #121926;
  --panel: #111927;
  --panel-2: #151e2c;
  --line: #26303e;
  --line-soft: #1b2431;
  --paper: #e6e1d4;
  --paper-dim: #8d96a1;
  --paper-faint: #5c646e;
  --seal: #c4453a;
  --seal-deep: #933125;
  --gold: #c9a86a;
  --jade: #6fa08a;
  --mono: "IBM Plex Mono", ui-monospace, "SFMono-Regular", Menlo, Consolas, monospace;
  --serif: "Noto Serif SC", "Songti SC", "STSong", SimSun, serif;
  --sans: "PingFang SC", "Microsoft YaHei", "Noto Sans SC", system-ui, sans-serif;
  font-family: var(--sans);
  color: var(--paper);
  background: var(--ink-900);
}
* { box-sizing: border-box; }
body {
  margin: 0;
  background:
    repeating-linear-gradient(180deg, transparent 0 27px, rgba(255,255,255,.018) 27px 28px),
    radial-gradient(1200px 600px at 70% -10%, #16202e 0%, var(--ink-900) 60%),
    var(--ink-950);
  min-height: 100vh;
}
::selection { background: rgba(196, 69, 58, .35); }

/* ---------- 骨架 ---------- */
.shell {
  max-width: 980px; margin: 0 auto; padding: 72px 28px 96px;
  display: grid; grid-template-columns: 96px 1fr; gap: 40px;
  position: relative;
}
.grain {
  position: fixed; inset: 0; pointer-events: none; z-index: 5; opacity: .05;
  background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='160' height='160'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2'/%3E%3C/filter%3E%3Crect width='160' height='160' filter='url(%23n)' opacity='0.5'/%3E%3C/svg%3E");
}
.flow { min-width: 0; }

/* ---------- 脊柱（四棒管线） ---------- */
.spine { position: relative; padding-top: 172px; display: flex; flex-direction: column; gap: 96px; }
.spine-rail {
  position: absolute; left: 17px; top: 150px; bottom: 60px; width: 1px;
  background: linear-gradient(180deg, var(--line) 0%, var(--line) 100%);
  transform-origin: top; animation: rail-draw 1.4s ease .3s both;
}
@keyframes rail-draw { from { transform: scaleY(0); } to { transform: scaleY(1); } }
.spine-node { position: relative; display: grid; grid-template-columns: 36px 1fr; gap: 0 10px; }
.spine-dot {
  width: 13px; height: 13px; border-radius: 50%;
  border: 1px solid var(--line); background: var(--ink-900);
  margin-top: 4px; position: relative; z-index: 1; transition: all .4s ease;
}
.spine-node[data-state="active"] .spine-dot { border-color: var(--jade); background: var(--jade); animation: breathe 2.2s ease-in-out infinite; }
.spine-node[data-state="done"] .spine-dot { border-color: var(--gold); background: var(--gold); box-shadow: 0 0 12px rgba(201,168,106,.35); }
.spine-node[data-state="blocked"] .spine-dot { border-color: var(--seal); background: var(--seal); box-shadow: 0 0 12px rgba(196,69,58,.35); }
@keyframes breathe { 0%,100% { box-shadow: 0 0 0 0 rgba(111,160,138,.4); } 50% { box-shadow: 0 0 0 7px rgba(111,160,138,0); } }
.spine-index { font-family: var(--serif); font-size: 1.05rem; color: var(--paper-dim); }
.spine-node[data-state="done"] .spine-index,
.spine-node[data-state="active"] .spine-index { color: var(--paper); }
.spine-label { font-family: var(--serif); font-size: .82rem; color: var(--paper-dim); letter-spacing: .08em; }
.spine-agent { font-family: var(--mono); font-size: .62rem; color: var(--paper-faint); letter-spacing: .04em; }

/* ---------- 报头 ---------- */
.masthead { padding-bottom: 8px; animation: rise .6s ease both; }
.eyebrow {
  font-family: var(--mono); font-size: .68rem; letter-spacing: .34em;
  color: var(--gold); text-transform: uppercase; margin: 0;
  border-bottom: 1px solid var(--line); padding-bottom: 14px;
}
h1 {
  font-family: var(--serif); font-weight: 600;
  font-size: clamp(2.1rem, 4.6vw, 3.3rem); letter-spacing: .04em;
  margin: 22px 0 14px; color: var(--paper);
  text-shadow: 0 2px 24px rgba(0,0,0,.5);
}
.intro { color: var(--paper-dim); line-height: 1.9; max-width: 620px; font-size: .95rem; }

/* ---------- 卡片（账册页） ---------- */
.card, .demo-preview {
  position: relative;
  background: linear-gradient(178deg, var(--panel-2), var(--panel));
  border: 1px solid var(--line); border-radius: 3px;
  padding: 30px 32px; margin-top: 26px;
  animation: rise .6s ease both;
}
.card:nth-of-type(1) { animation-delay: .1s; }
.card:nth-of-type(2) { animation-delay: .18s; }
.card:nth-of-type(3) { animation-delay: .26s; }
.card::before {
  content: ""; position: absolute; inset: 5px;
  border: 1px solid var(--line-soft); border-radius: 2px;
  pointer-events: none;
}
.card > *, .demo-preview > * { position: relative; z-index: 1; }
@keyframes rise { from { opacity: 0; transform: translateY(14px); } to { opacity: 1; transform: none; } }

h2 {
  font-family: var(--serif); font-weight: 600; letter-spacing: .1em;
  font-size: 1.15rem; margin: 0 0 22px; color: var(--paper);
  display: flex; align-items: center; gap: 12px;
}
h2::before { content: "§"; font-family: var(--serif); color: var(--seal); font-size: .9rem; }
h3 { font-family: var(--serif); font-weight: 600; letter-spacing: .06em; color: var(--paper); }
.intro, .demo-note { color: var(--paper-dim); }
.demo-note { font-size: .88rem; border-top: 1px dashed var(--line); padding-top: 12px; margin-top: 16px; }

/* ---------- 表单 ---------- */
label, dt { font-weight: 600; color: var(--paper-dim); font-size: .86rem; letter-spacing: .05em; }
.input-row, .section-head { display: flex; gap: 12px; align-items: center; justify-content: space-between; }
input, select, textarea {
  background: var(--ink-800); color: var(--paper);
  border: 1px solid var(--line); border-radius: 2px;
  padding: 11px 13px; font: inherit; transition: border-color .25s ease, box-shadow .25s ease;
}
input:focus, select:focus, textarea:focus {
  outline: none; border-color: var(--gold);
  box-shadow: 0 0 0 1px rgba(201,168,106,.25);
}
input::placeholder, textarea::placeholder { color: var(--paper-faint); }
input { flex: 1; min-width: 0; }
textarea { display: block; width: 100%; min-height: 90px; resize: vertical; }
button {
  font-family: var(--sans); font-size: .9rem; letter-spacing: .08em;
  background: transparent; color: var(--paper);
  border: 1px solid var(--paper-dim); border-radius: 2px;
  padding: 11px 20px; cursor: pointer;
  transition: all .25s ease;
}
button:hover { border-color: var(--gold); color: var(--gold); }
button:disabled { opacity: .5; cursor: wait; }
.secondary { color: var(--paper-dim); border-color: var(--line); }
.secondary:hover { color: var(--gold); border-color: var(--gold); }

/* ---------- 账目表 ---------- */
dl { margin: 0; }
dl div {
  display: grid; grid-template-columns: 120px 1fr; gap: 12px;
  padding: 11px 2px; border-bottom: 1px dashed var(--line-soft);
}
dl div:last-child { border-bottom: none; }
dt { letter-spacing: .12em; }
dd { margin: 0; overflow-wrap: anywhere; color: var(--paper); }
.mono { font-family: var(--mono); font-size: .88em; letter-spacing: .02em; }
.status { font-family: var(--mono); font-weight: 700; color: var(--gold); letter-spacing: .05em; }
.error { color: var(--seal); font-family: var(--mono); font-size: .88rem; }

/* ---------- 提示（批注） ---------- */
.notice {
  background: rgba(201,168,106,.05);
  border-left: 2px solid var(--gold);
  padding: 14px 16px; line-height: 1.8; font-size: .92rem;
  color: var(--paper);
  margin: 14px 0;
}
.notice strong { font-family: var(--serif); letter-spacing: .04em; }
.demo-note, .demo-label { color: var(--gold); }
.demo-label { font-family: var(--mono); font-size: .78rem; letter-spacing: .1em; }

/* ---------- 朱砂印（会计导入完成） ---------- */
.seal-stamp {
  position: absolute; top: 18px; right: 22px;
  width: 58px; height: 58px;
  border: 2px solid var(--seal); border-radius: 3px;
  color: var(--seal);
  font-family: var(--serif); font-size: .95rem; font-weight: 700; line-height: 1.25;
  display: flex; align-items: center; justify-content: center;
  transform: rotate(8deg); opacity: .85;
  text-align: center; letter-spacing: .05em;
  box-shadow: inset 0 0 10px rgba(196,69,58,.15);
  pointer-events: none;
  animation: stamp .45s cubic-bezier(.2, 2.4, .4, 1) both;
}
@keyframes stamp { from { opacity: 0; transform: rotate(8deg) scale(1.9); } to { opacity: .85; transform: rotate(8deg) scale(1); } }

/* ---------- 报告 / 预览正文 ---------- */
.demo-preview { margin-top: 26px; animation: rise .6s ease both; }
.demo-preview article, .demo-preview article[data-demo-chapter], [data-report-chapter] {
  border-top: 1px dashed var(--line); padding: 18px 0;
}
.demo-preview h4, [data-report-chapter] h4 {
  font-family: var(--serif); font-weight: 600; letter-spacing: .06em;
  color: var(--gold); margin: 0 0 10px;
}
ol, ul { line-height: 1.9; color: var(--paper); padding-left: 1.4em; }
li::marker { color: var(--paper-faint); }
a { color: var(--gold); text-decoration: none; border-bottom: 1px dashed rgba(201,168,106,.4); }
a:hover { border-bottom-style: solid; }

/* ---------- 杂项 ---------- */
.risk-link { display: grid; gap: 8px; margin: 16px 0; }
.risk-link input { width: 100%; }
.correction > input, .correction > select { display: block; width: 100%; margin: 6px 0 12px; }
.correction { margin: 20px 0; }
.correction label { display: block; margin-bottom: 8px; }
.check-row { display: flex; align-items: center; gap: 8px; margin-top: 14px; font-weight: 400; line-height: 1.5; color: var(--paper-dim); }
.check-row input { flex: none; accent-color: var(--seal); }
.section-head h2 { margin-bottom: 0; }
time { font-family: var(--mono); font-size: .82rem; color: var(--paper-faint); }

@media (max-width: 760px) {
  .shell { grid-template-columns: 1fr; padding: 48px 18px 72px; }
  .spine { flex-direction: row; gap: 12px; padding: 0 0 22px; }
  .spine-rail { display: none; }
  .spine-node { grid-template-columns: auto; justify-items: center; gap: 4px; }
  .spine-agent { display: none; }
  .input-row, .section-head { align-items: stretch; flex-direction: column; }
  .input-row button { width: 100%; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; }
}
html.desk-study{--ink-950:#f3f6fa;--ink-900:#f3f6fa;--ink-800:#f9fbfd;--panel:#fff;--panel-2:#fff;--line:#dde6ee;--line-soft:#edf1f6;--paper:#142b46;--paper-dim:#536981;--paper-faint:#667b92;--gold:#087d74;--jade:#087d74;--serif:var(--sans);font-size:14px}
.desk-study body{background:#f3f6fa}
.desk-study :is(.grain,.eyebrow,.spine-index,.spine-rail,.spine-agent),.desk-study .card::before,.desk-study h2::before{display:none}
.desk-study :is(.masthead,.card,.demo-preview){animation:none}
.desk-study .shell{max-width:1360px;padding:22px 2.55%;display:block}
.desk-study .masthead h1{font-size:22px;letter-spacing:0;margin:0;text-shadow:none}
.desk-study .intro{margin:6px 0 0}
.desk-study :is(.card,.demo-preview){padding:20px;margin-top:14px;border-radius:10px;background:white;box-shadow:none}
.desk-study :is(input,textarea,button,select){border-radius:6px;letter-spacing:0}
.desk-study button[type=submit]{background:#087d74;color:white;border-color:#087d74}
.desk-study .spine{display:flex;flex-direction:row;flex-wrap:wrap;gap:12px 26px;align-items:center;padding:0 0 16px;margin-bottom:18px;border-bottom:1px solid var(--line)}
.desk-study .spine-node{display:flex;align-items:center;gap:8px}
.desk-study .spine-dot{width:9px;height:9px;position:static;margin:0;box-shadow:none;border:1px solid #96aabf}
.desk-study .spine-label{font-size:13px;letter-spacing:0}
.desk-study .spine-node[data-state=active] .spine-label{color:var(--jade);font-weight:650}
.desk-study .spine-node[data-state=blocked] .spine-label{color:var(--seal)}
</style>
