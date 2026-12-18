export type RunStatus =
  | 'CREATED' | 'RESEARCHING' | 'ANALYZING' | 'COMPUTING'
  | 'REPORT_VERIFYING' | 'REPORT_READY' | 'IDENTITY_AMBIGUOUS'
  | 'NEED_MORE_DATA' | 'OUT_OF_SCOPE' | 'VALIDATION_FAILED'
  | 'SYSTEM_ERROR' | 'REJECTED';

export interface RunSummary {
  task_id: string;
  company_name: string;
  generation_id: string;
  input_version: number;
  status: RunStatus;
  report_status: string;
  gap_code?: string | null;
  run_mode?: 'live' | 'demo';
  company_id?: string | null;
  identity_status?: 'UNCONFIRMED' | 'CONFIRMED';
  identity_source_id?: string | null;
}

export interface EntityCandidate {
  company_id: string;
  legal_name: string;
  aliases: string[];
  source_id: string;
  source_url: string;
  source_locator: string;
  verification_method: string;
}

export interface CompanyCandidates {
  task_id: string;
  generation_id: string;
  candidates: EntityCandidate[];
}

export interface RunEvent {
  status: string;
  generation_id: string;
  gap_code?: string;
  occurred_at?: string;
}

export interface SourceCheckpoint {
  generation_id: string;
  demo_only: boolean;
  quantity: {
    value: number;
    unit: string;
    source_type: string;
    field_status: string;
    reference_id: string;
  };
}

export interface DemoReportPreview {
  task_id: string;
  generation_id: string;
  input_version: number;
  input_hash: string;
  report_type: 'DEMO_QUALITATIVE_PREVIEW';
  status: 'PREVIEW_ONLY';
  label: '模拟情景，非企业事实';
  scenario_quantity: { value: number; unit: string; source_type: 'DEMO_ASSUMPTION';
                       field_status: 'UNKNOWN'; reference_id: string };
  synthetic_sources: Array<{ source_id: string; source_type: 'DEMO_ASSUMPTION'; scope: string }>;
  risk_path: Array<{ step: number; title: string; support_type: string; statement: string;
                     premises: string[]; unknowns: string[]; reference_ids: string[] }>;
  claims: Array<{ claim_id: string; statement: string; support_type: string; reference_ids: string[] }>;
  chapters: Array<{ number: number; title: string; label: string;
                    paragraphs: string[]; claim_ids: string[] }>;
  data_gaps: string[];
  validation: { status: 'PASS'; checks: string[] };
}

export async function getDemoReportPreview(taskId: string, fetcher: Fetcher = fetch): Promise<DemoReportPreview> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/demo-report-preview`);
  return (await readResponse(response)) as DemoReportPreview;
}

export interface SourceLeadCatalog {
  task_id: string;
  generation_id: string;
  catalog_version: string;
  status: 'MANUAL_LEADS_ONLY' | 'NO_CURATED_LEADS' | 'IDENTITY_NOT_CONFIRMED' | 'DISABLED_FOR_DEMO';
  gap_codes: string[];
  sources: Array<{
    source_id: string; title: string; url: string; published_on: string;
    coverage_period: string; locator: string; company_id: string;
    record_status: 'MANUALLY_LOCATED_NOT_INGESTED';
    permissions: Record<'AUTOMATED_FETCH' | 'RAW_RETENTION' | 'MODEL_TRANSFER' | 'REPORT_EXPORT', 'UNKNOWN'>;
    content_hash: null; snapshot_ref: null;
  }>;
}

export interface CurrentAudit {
  task_id: string;
  generation_id: string;
  input_version: number;
  run_status: RunStatus;
  report_status: string;
  identity: { status: string; company_id: string | null; source_id: string | null };
  source_catalog: { catalog_version: string; status: string; source_ids: string[];
                    gap_codes: string[]; permissions: Record<string, Record<string, string>> };
  user_risk_evidence: { verification_status: string;
                        reference_ids: string[] } | null;
  riskcase_gate: { structural_eligible: boolean; assessment_mode: string; gap_codes: string[] } | null;
  riskcase_candidate: { status: string; report_ready: false; gap_codes: string[] } | null;
  local_review: { decision: string; reviewer_authentication: string } | null;
  events: RunEvent[];
}

export async function getCurrentAudit(taskId: string, fetcher: Fetcher = fetch): Promise<CurrentAudit> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/audit`);
  return (await readResponse(response)) as CurrentAudit;
}

export async function getSources(taskId: string, fetcher: Fetcher = fetch): Promise<SourceLeadCatalog> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/sources`);
  return (await readResponse(response)) as SourceLeadCatalog;
}

export interface RiskCaseGate {
  generation_id: string;
  eligible: boolean;
  identity_status: string;
  commodity_link_status: string;
  risk_path_status: string;
  assessment_mode: string;
  gap_codes: string[];
  reference_ids: string[];
}

export interface UserRiskEvidence {
  task_id: string;
  generation_id: string;
  commodity: string;
  commodity_role: 'PURCHASE' | 'USE' | 'PRODUCE' | 'SALE';
  period: string;
  verification_status: 'USER_PROVIDED_UNCORROBORATED';
  links: Array<{ support_type: 'USER_PROVIDED' | 'CONDITIONAL_INFERENCE'; statement: string;
                 premises: string[]; unknowns: string[]; reference_id: string }>;
}

export interface LocalRiskReview {
  generation_id: string;
  decision: 'ACCEPT_AS_USER_PROVIDED' | 'RETURN_FOR_CORRECTION';
  reviewer_reference: string;
  reviewer_authentication: 'NOT_VERIFIED';
  rationale: string;
}

export interface RiskCaseCandidate {
  task_id: string;
  generation_id: string;
  company_name: string;
  company_id: string;
  commodity: string;
  period: string;
  status: 'STRUCTURAL_COMPLETE_UNREVIEWED' | 'LOCAL_ACCEPT_RECORDED' | 'LOCAL_RETURN_RECORDED';
  report_ready: false;
  gap_codes: string[];
  links: Array<{ kind: string; statement: string; input_reference_id: string;
                 allowed_claim_scope: 'USER_ASSERTION_ONLY' | 'CONDITIONAL_ONLY';
                 premises: string[]; unknowns: string[] }>;
  local_review?: LocalRiskReview;
}

export async function getRiskCaseCandidate(taskId: string, fetcher: Fetcher = fetch): Promise<RiskCaseCandidate> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/riskcase-candidate`);
  return (await readResponse(response)) as RiskCaseCandidate;
}

export async function recordLocalRiskReview(taskId: string, expectedVersion: number, generationId: string,
                                            decision: LocalRiskReview['decision'], reviewerReference: string,
                                            rationale: string, fetcher: Fetcher = fetch): Promise<LocalRiskReview> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/riskcase-review`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: expectedVersion, generation_id: generationId,
                           decision, reviewer_reference: reviewerReference, rationale }),
  });
  return (await readResponse(response)) as LocalRiskReview;
}

export async function submitUserRiskEvidence(taskId: string, expectedVersion: number,
                                             payload: Pick<UserRiskEvidence, 'commodity' | 'commodity_role' | 'period'> &
                                             { links: Array<{ support_type: 'USER_PROVIDED' | 'CONDITIONAL_INFERENCE';
                                                               statement: string; premises?: string[]; unknowns?: string[] }> },
                                             fetcher: Fetcher = fetch): Promise<RunSummary> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/risk-evidence`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: expectedVersion, payload }),
  });
  return (await readResponse(response)) as RunSummary;
}

export async function getUserRiskEvidence(taskId: string, fetcher: Fetcher = fetch): Promise<UserRiskEvidence> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/risk-evidence`);
  return (await readResponse(response)) as UserRiskEvidence;
}

type ResponseLike = { ok: boolean; status?: number; json(): Promise<unknown> };
type Fetcher = (url: string, options?: RequestInit) => Promise<ResponseLike>;

export class ReportNotReady extends Error {
  readonly nextAction?: string;

  constructor(nextAction?: string) {
    super('REPORT_NOT_READY');
    this.name = 'ReportNotReady';
    this.nextAction = nextAction;
  }
}

async function readResponse(response: ResponseLike): Promise<unknown> {
  if (response.status === 409) {
    const body = await response.json();
    if (typeof body === 'object' && body !== null && 'code' in body && body.code === 'REPORT_NOT_READY') {
      throw new ReportNotReady('next_action' in body && typeof body.next_action === 'string'
        ? body.next_action : undefined);
    }
  }
  if (!response.ok) throw new Error(`API request failed: ${response.status ?? 'unknown'}`);
  return response.json();
}

export async function createRun(companyName: string, idempotencyKey: string, fetcher: Fetcher = fetch,
                                runMode: 'live' | 'demo' = 'live'): Promise<RunSummary> {
  const name = companyName.trim();
  if (!name || !idempotencyKey) throw new Error('company name and idempotency key are required');
  const response = await fetcher('/api/v1/runs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'Idempotency-Key': idempotencyKey },
    body: JSON.stringify(runMode === 'demo' ? { company_name: name, run_mode: 'demo' } : { company_name: name }),
  });
  return (await readResponse(response)) as RunSummary;
}

export async function getRun(taskId: string, fetcher: Fetcher = fetch): Promise<RunSummary> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}`);
  return (await readResponse(response)) as RunSummary;
}

export async function getReport(taskId: string, fetcher: Fetcher = fetch): Promise<unknown> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/report`);
  return readResponse(response);
}

export async function updateRunInput(taskId: string, expectedVersion: number, companyName: string,
                                     fetcher: Fetcher = fetch): Promise<RunSummary> {
  const name = companyName.trim();
  if (!name) throw new Error('company name is required');
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/inputs`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: expectedVersion, payload: { company_name: name } }),
  });
  return (await readResponse(response)) as RunSummary;
}

export async function getEvents(taskId: string, fetcher: Fetcher = fetch): Promise<RunEvent[]> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/events`);
  const body = (await readResponse(response)) as { events: RunEvent[] };
  return body.events;
}

export async function getSourceCheckpoint(taskId: string, fetcher: Fetcher = fetch): Promise<SourceCheckpoint> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/source-checkpoint`);
  return (await readResponse(response)) as SourceCheckpoint;
}

export async function getRiskCaseGate(taskId: string, fetcher: Fetcher = fetch): Promise<RiskCaseGate> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/riskcase-gate`);
  return (await readResponse(response)) as RiskCaseGate;
}

export async function getCompanyCandidates(taskId: string, fetcher: Fetcher = fetch): Promise<CompanyCandidates> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/company-candidates`);
  return (await readResponse(response)) as CompanyCandidates;
}

export async function confirmCompany(taskId: string, expectedVersion: number, companyId: string,
                                     fetcher: Fetcher = fetch): Promise<RunSummary> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/company-confirmation`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: expectedVersion, company_id: companyId }),
  });
  return (await readResponse(response)) as RunSummary;
}

export async function retryRun(taskId: string, expectedVersion: number,
                               fetcher: Fetcher = fetch): Promise<RunSummary> {
  const response = await fetcher(`/api/v1/runs/${encodeURIComponent(taskId)}/retry`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ expected_version: expectedVersion }),
  });
  return (await readResponse(response)) as RunSummary;
}
