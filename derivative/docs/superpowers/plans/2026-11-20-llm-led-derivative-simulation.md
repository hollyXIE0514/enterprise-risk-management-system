# LLM 自主提案的 Derivative 单案例仿真实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在一套冻结的湖南裕能背景合成案例上，让真实 LLM 提出企业假设、合约候选并作最终选择，由确定性代码完成至少一期权候选的定价、企业效果核验和测试用途交付。

**Architecture:** 隔离仿真入口先冻结 LLM 企业假设及版本化市场数据，再让 LLM 提出结构化候选条款。代码逐项检查、定价、复核与比较；LLM 只能从合格候选中选择并引用计算指标。输出独立的测试运行记录和维持停估状态的 v2 形状包，不启用正式产品路线。

**Tech Stack:** Python >=3.13；现有 `unittest` 与 `backend/app/derivative` 纯计算模块；注入式 LLM 接口，首个网络适配器使用项目显式依赖的 OpenAI Python SDK；JSON 仿真夹具。

**Spec:** [LLM 自主提案的 Derivative 单案例仿真链路设计](../specs/2026-11-20-llm-led-derivative-simulation-design.md)

## Global Constraints

- 企业私有字段可由 LLM 假设，逐字段标 `AI_ASSUMPTION`；市场报价只来自版本化仿真包，所有输出标 `SYNTHETIC_TEST_ONLY`。
- LLM 不产生或改写价格、现金流、Greeks、企业损益、压力指标及核验状态；最终选择只能落在代码确认的合格候选集合。
- 正式产品/模型/方法路线保持 `PLANNED`；不把测试记录冒充正式 `ModelRun`、`QUANTIFIED`、完整待审合同或 DerivReport 交接。
- 仿真时点为 2030 年；合约是遵照已核对规则构造的假设合约，不宣称届时实际挂牌或可成交。
- 不批量或递归删除文件、目录；仅在本项目根目录写入；保留现有工作区改动。
- 每项任务先写会失败的行为测试，再实现、运行本项和相关回归；独立答案不能由被测定价器生成。

## 文件职责

| 路径 | 职责 |
| --- | --- |
| `backend/app/derivative/simulation_assumptions.py` | 校验、冻结、哈希和追踪 LLM 企业假设 |
| `backend/app/derivative/simulation_llm.py` | 注入式 LLM 端口、真实网络适配器、三段结构化响应与有限重试 |
| `backend/app/derivative/simulation_candidates.py` | 解析 LLM 逐腿条款，匹配测试行情并给出可追溯拒绝原因 |
| `backend/app/derivative/simulation_american_call.py` | 美式碳酸锂期货看涨的条款映射、树价与独立 FD 交叉检查、冻结行权现金流 |
| `backend/app/derivative/simulation_evaluation.py` | 同情景企业现金流、成本与资金压力、合格集合及 LLM 选择复核 |
| `backend/app/derivative/simulation_output.py` | 测试用途草案、完整测试运行记录和停估 v2 包的组装与引用检查 |
| `backend/app/derivative/simulation_runner.py` | 按冻结代次串联各步骤；无网络和文件写入副作用的核心入口 |
| `仿真数据/run_llm_simulation.py` | 显式调用真实 LLM 的命令入口；输出位置和凭证只从环境读取 |
| `仿真数据/共享补充数据/`、`仿真数据/共享预期答案/` | 首条美式期权的非零波动率、提前行权及资金反例和独立基准 |

## Review Focus

1. LLM 更改采购量或价格公式后，旧 40 吨答案不能被复用；Task 1 的可变输入测试核对独立敞口恒等式。
2. LLM 对不存在的月份/执行价/报价提出条款时，不能从相邻报价猜值；Task 3 的缺报价测试须拒绝。
3. 期权到期行权后的期货头寸不能重复算作到期收益和后续头寸；Task 4 的行权现金流测试须对账。
4. 价格相同但权利金、卖方保证金或基差不同的候选不能被当成同一企业效果；Task 5 的资金与成本测试须分列。
5. LLM 可选尾部指标较差的合格方案，但不能选不合格方案或改写任何指标；Task 5 的两类选择测试须区分。

---

### Task 1: 冻结企业假设与测试身份

**Files:** Create `backend/app/derivative/simulation_assumptions.py` and `backend/tests/test_derivative_simulation_assumptions.py`; reuse `仿真数据/单企业业务基线.json`.

**Interfaces:** Produce `freeze_assumptions(raw: Mapping, market_bundle: Mapping, *, prompt_version: str, response_id: str) -> FrozenSimulationInput`; the result carries `generation_id`, `input_hash`, per-field `AI_ASSUMPTION`, `SYNTHETIC_TEST_ONLY`, original market hash and frozen objectives/constraints. Expose `build_exposure_input(frozen: FrozenSimulationInput) -> Mapping` for existing `exposure_assessment`.

- [ ] **Step 1: Write failing tests** `test_fixed_llm_response_reproduces_40_tonne_oracle`, `test_changed_quantity_uses_new_hash_and_independent_identity`, `test_market_quote_in_llm_assumptions_rejected`, `test_missing_budget_or_unit_rejected`. Keep the fixed LLM response as a literal test fixture independent of the computation under test.
- [ ] **Step 2: Run** `python -B -m unittest backend.tests.test_derivative_simulation_assumptions -v`; expect failures for missing functions.
- [ ] **Step 3: Implement** the two interfaces. Validate finite numbers, quantity bounds, price formula shape, timestamps and allowed field ownership; hash canonical JSON after freezing. For changed values compare separately computed leg contributions, never the old 40-tonne expected value.
- [ ] **Step 4: Run** the test command and `python -B -m unittest discover -s backend/tests -p 'test_derivative*.py' -q`; require zero failures.
- [ ] **Step 5: Commit** only this task's named files after checking `git diff --check`; never stage unrelated workspace changes.

### Task 2: 真实 LLM 端口与三段响应

**Files:** Create `backend/app/derivative/simulation_llm.py`, `backend/tests/test_derivative_simulation_llm.py`; modify `backend/pyproject.toml` to declare the SDK dependency. The live command is created with the core runner in Task 6.

**Interfaces:** Produce `SimulationLlmPort.complete_json(stage: str, payload: Mapping) -> Mapping`, `OpenAiSimulationPort(client: object, model: str)`, and `request_stage(port: SimulationLlmPort, stage: str, payload: Mapping, *, max_revisions: int = 1) -> Mapping`. Stages are `ASSUMPTIONS`, `CANDIDATES`, `SELECTION`; callers pass only the permitted information for that stage and retain model/response IDs.

- [ ] **Step 1: Write failing tests** for three calls in order, no oracle or future scenario result in `ASSUMPTIONS`/`CANDIDATES`, numeric result fields rejected, malformed JSON rejected, one bounded revision then suspension, and absence of credentials failing before a network request.
- [ ] **Step 2: Run** `python -B -m unittest backend.tests.test_derivative_simulation_llm -v`; expect missing interface failures.
- [ ] **Step 3: Implement** the port and adapter using structured JSON output, explicit model ID, timeout and error categories. Inject a scripted port in tests; never log credentials, full prompts containing private future inputs or raw provider errors into the result package.
- [ ] **Step 4: Run** the focused and backend regression commands from Task 1; require zero failures.
- [ ] **Step 5: Commit** only this task's named files after `git diff --check`.

### Task 3: LLM 合约条款与行情门槛

**Files:** Create `backend/app/derivative/simulation_candidates.py`, `backend/tests/test_derivative_simulation_candidates.py`; extend `backend/app/derivative/proposals.py` only where the existing term-ID-only parser cannot accept newly proposed economic terms.

**Interfaces:** Produce `check_candidate_terms(raw: Mapping, frozen: FrozenSimulationInput, market: Mapping) -> CandidateDecision`; it returns immutable normalized future or American call legs, or typed issue paths. The accepted decision includes product, contract month, direction, quantity, strike when applicable, exercise/settlement rules, quote IDs, costs and input hash.

- [ ] **Step 1: Write failing tests** for accepted long future and long American call; reject unsupported structure, fabricated quote ID, wrong month/strike unit, European exercise on the listed-rule-like route, candidate over the frozen exposure or budget, and candidate claiming a numeric price.
- [ ] **Step 2: Run** `python -B -m unittest backend.tests.test_derivative_simulation_candidates -v`; expect failures.
- [ ] **Step 3: Implement** normalized terms and deterministic checks against the frozen input, product matrix, rule version and market quote IDs. Preserve rejected candidates with reasons; do not silently change LLM strikes or product types.
- [ ] **Step 4: Run** focused and backend regression commands; require zero failures.
- [ ] **Step 5: Commit** this task's files only.

### Task 4: 美式期权估值与独立基准

**Files:** Create `backend/app/derivative/simulation_american_call.py`, `backend/tests/test_derivative_simulation_american_call.py`; add a versioned nonzero-volatility fixture and an independent expected-result file under the two `仿真数据/共享*` directories; extend those directories' usage notes.

**Interfaces:** Produce `value_american_call(candidate: CandidateDecision, market: Mapping, scenarios: Sequence[Mapping]) -> CheckedSimulationValue | SuspendedSimulationValue`. Use existing `price_binomial_option` with futures drift `0`; independently cross-check the same lognormal futures-price assumption through `price_spot_fd` with `carry_rate == rate`, checking grid convergence and recorded tolerance. Return per-scenario option/underlying cash flows, premium, fee, model diagnostics and limitations.

- [ ] **Step 1: Write failing tests** for nonzero-volatility value against the independent FD method, zero-volatility and expiry boundaries, wrong exercise style, unstable FD grid, and expiry ITM/OTM. Verify that exercise creates a futures position and the same-time offset closes it exactly once.
- [ ] **Step 2: Run** `python -B -m unittest backend.tests.test_derivative_simulation_american_call -v`; expect failures.
- [ ] **Step 3: Implement** term mapping, explicit numerical settings, convergence checks and the frozen “hold to expiry, exercise if ITM, immediately offset the resulting future” scenario rule. A failed cross-check suspends this candidate; no code path may relabel it verified.
- [ ] **Step 4: Run** focused tests, `python -B -m unittest discover -s 仿真数据 -p 'test_*.py' -q`, and backend regression; require zero failures.
- [ ] **Step 5: Commit** only named code, tests and fixture files.

### Task 5: 企业效果、硬约束与 LLM 最终选择

**Files:** Create `backend/app/derivative/simulation_evaluation.py`, `backend/tests/test_derivative_simulation_evaluation.py`; reuse `enterprise_pnl.py`, `liquidity.py`, `scenario_analysis.py`, `pricing_futures.py`.

**Interfaces:** Produce `evaluate_candidates(frozen: FrozenSimulationInput, decisions: Sequence[CandidateDecision], values: Sequence[CheckedSimulationValue | SuspendedSimulationValue]) -> EvaluationSet` and `check_llm_selection(raw: Mapping, evaluations: EvaluationSet) -> SelectionDecision`. `EvaluationSet` holds one baseline and every eligible/rejected candidate with exact metric IDs and scenario-set hash.

- [ ] **Step 1: Write failing tests** for no-derivative/future/call on identical frozen price paths, premium and funding cost counted once, collateral separate from P&L, short-option margin if a future supported structure is added, adverse scenario widening and no-lookahead. Selection tests accept a reasoned non-lowest-tail choice, reject an excluded ID, stale hash, invented metrics, hidden tradeoff and empty eligible set.
- [ ] **Step 2: Run** `python -B -m unittest backend.tests.test_derivative_simulation_evaluation -v`; expect failures.
- [ ] **Step 3: Implement** signed cash-flow aggregation and hard constraints before LLM selection. Expose a compact calculation digest to the LLM; deterministic code checks returned IDs and cited metric values. Keep the existing production `select_checked_strategies` rule intact; this test-only selection is separate.
- [ ] **Step 4: Run** focused and backend regression commands; require zero failures.
- [ ] **Step 5: Commit** this task's named files only.

### Task 6: 测试用途输出与整条链路验收

**Files:** Create `backend/app/derivative/simulation_output.py`, `backend/app/derivative/simulation_runner.py`, `backend/tests/test_derivative_simulation_runner.py`, `仿真数据/run_llm_simulation.py`; update `仿真数据/README.md` with exact run and status meanings.

**Interfaces:** Produce `run_simulation(port: SimulationLlmPort, fixture: Mapping) -> SimulationRunRecord` with all stages, frozen hashes, accepted/rejected candidates, calculated metrics, LLM choice, independent checks, test contract and limitations. Produce `build_test_output(run: SimulationRunRecord) -> Mapping` with `SYNTHETIC_TEST_ONLY`; any attached v2 `DerivativesBundle` remains suspended until production route evidence exists.

- [ ] **Step 1: Write failing end-to-end tests** using a scripted LLM that proposes two economically different candidates, including a verified option, then selects one; assert an actual pricing call, independently checked amount, same-generation references, per-leg test draft and reproducible code numbers. Add failures for invalid option, no eligible candidate, stale selection and LLM result-number injection.
- [ ] **Step 2: Run** `python -B -m unittest backend.tests.test_derivative_simulation_runner -v`; expect failures.
- [ ] **Step 3: Implement** orchestration, output and explicit live command. CLI reads model/provider credentials from environment, writes only an explicitly named workspace output path, and refuses to overwrite an existing result without a new generation ID. In an unconfigured environment it reports `LIVE_LLM_NOT_RUN`; scripted tests still run.
- [ ] **Step 4: Run** the focused test, both simulation test suites, and backend regression. Then perform one live LLM run with configured credentials and inspect its full output: real model response IDs, at least one actually priced option, checked metrics, valid LLM choice and test-only marking. If credentials/provider access are unavailable, report the live stage as unverified, not complete.
- [ ] **Step 5: Commit** only this task's named files after `git diff --check`, and record exact test counts, live-run status and remaining gates in `仿真数据/README.md`.

## Self-review of coverage

Tasks 1–2 freeze test assumptions and connect a real LLM; Task 3 accepts autonomous terms without accepting fabricated quote or result numbers; Task 4 validates a nontrivial option; Task 5 compares enterprise outcomes and checks the LLM's final discretion; Task 6 produces the test-only output and proves positive/negative flow. The five Review Focus risks each have an owning task test. No task claims 57 structures, real company economics, a production-enabled route or actual contract execution.
