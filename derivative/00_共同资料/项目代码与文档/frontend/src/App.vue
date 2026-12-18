<script setup lang="ts">
import { onUnmounted, ref } from 'vue';
import { confirmCompany, createRun, getCompanyCandidates, getCurrentAudit, getDemoReportPreview, getEvents, getReport, getRun, getRiskCaseCandidate, getRiskCaseGate, getSourceCheckpoint, getSources, getUserRiskEvidence, recordLocalRiskReview, ReportNotReady, retryRun, submitUserRiskEvidence, updateRunInput, type CurrentAudit, type DemoReportPreview, type EntityCandidate, type LocalRiskReview, type RiskCaseCandidate, type RiskCaseGate, type RunEvent, type RunSummary, type SourceCheckpoint, type SourceLeadCatalog, type UserRiskEvidence } from './api/runs';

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
  try {
    await getReport(run.value.task_id);
    reportMessage.value = '报告已就绪。';
  } catch (cause) {
    reportMessage.value = cause instanceof ReportNotReady
      ? ({
          PROVIDE_AUTHORIZED_SOURCE: 'REPORT_NOT_READY：请提供获准使用的资料，或等待数据渠道接入。',
          CONFIRM_LEGAL_ENTITY: 'REPORT_NOT_READY：请先确认企业法律主体。',
          RETRY_LATER: 'REPORT_NOT_READY：服务暂时不可用，请稍后重试。',
          WAIT_FOR_BUSINESS_REVIEW: 'REPORT_NOT_READY：用户提供的风险路径尚待业务复核。',
        }[cause.nextAction || ''] || 'REPORT_NOT_READY：研究尚未完成，请稍后查看。')
      : '报告读取失败，请稍后重试。';
  }
}

onUnmounted(() => clearInterval(poller));
</script>

<template>
  <main class="shell">
    <header>
      <p class="eyebrow">企业智能风险管理系统</p>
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
      <button name="report" class="secondary" type="button" @click="checkReport">查看报告状态</button>
      <p v-if="reportMessage" role="status">{{ reportMessage }}</p>
    </section>
  </main>
</template>

<style>
:root { font-family: system-ui, "Microsoft YaHei", sans-serif; color: #182b3d; background: #f3f6f8; }
* { box-sizing: border-box; }
body { margin: 0; }
.shell { max-width: 900px; margin: 0 auto; padding: 64px 24px; }
.eyebrow { color: #2e677b; font-weight: 700; letter-spacing: .12em; }
h1 { font-size: clamp(2rem, 5vw, 3.5rem); margin: 12px 0; }
h2 { margin: 0 0 22px; }
.intro { color: #536775; line-height: 1.7; max-width: 650px; }
.card { background: white; border: 1px solid #d9e3e9; border-radius: 16px; padding: 28px; margin-top: 28px; box-shadow: 0 12px 30px #173a4b0a; }
label, dt { font-weight: 700; }
.input-row, .section-head { display: flex; gap: 12px; align-items: center; justify-content: space-between; }
input { flex: 1; min-width: 0; border: 1px solid #aac0cc; border-radius: 8px; padding: 12px 14px; font: inherit; }
select { border: 1px solid #aac0cc; border-radius: 8px; padding: 12px 14px; font: inherit; }
textarea { display: block; width: 100%; min-height: 90px; border: 1px solid #aac0cc; border-radius: 8px; padding: 12px 14px; font: inherit; }
.risk-link { display: grid; gap: 8px; margin: 16px 0; }
.risk-link input { width: 100%; }
.correction > input, .correction > select { display: block; width: 100%; margin: 6px 0 12px; }
.check-row { display: flex; align-items: center; gap: 8px; margin-top: 14px; font-weight: 400; line-height: 1.5; }
.check-row input { flex: none; }
button { background: #14627b; color: white; border: 1px solid #14627b; border-radius: 8px; padding: 12px 18px; font: inherit; cursor: pointer; }
button:disabled { opacity: .6; cursor: wait; }
.secondary { background: white; color: #14627b; }
dl { margin: 0; }
dl div { display: grid; grid-template-columns: 110px 1fr; gap: 10px; padding: 10px 0; border-bottom: 1px solid #edf1f3; }
dt { color: #536775; } dd { margin: 0; overflow-wrap: anywhere; }
.mono { font-family: ui-monospace, Consolas, monospace; }
.status { font-weight: 800; color: #14627b; }
.error { color: #ad2831; }
.notice { background: #fff8e8; border-left: 4px solid #d49422; padding: 14px; line-height: 1.6; }
.demo-note { color: #536775; font-size: .92rem; }
.demo-preview article { border-top: 1px solid #d9e3e9; padding: 16px 0; }
.demo-preview h4 { margin: 0 0 8px; }
.demo-label { color: #9a5713; font-weight: 700; }
.correction { margin: 20px 0; }
.correction label { display: block; margin-bottom: 8px; }
ol { line-height: 1.8; }
@media (max-width: 580px) { .input-row, .section-head { align-items: stretch; flex-direction: column; } .input-row button { width: 100%; } }
</style>
