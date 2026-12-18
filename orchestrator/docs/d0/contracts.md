# D0：版本化数据与状态契约草案

> 状态：**M1 修订稿，待 A/B/C 逐项确认后冻结**；依据《总体建设方案》v1.3。本文固定 D1–D3 的字段和判定边界，不代表接口已实现。

配套的 [JSON Schema v1（M1 修订）](agent-bundles.v1.schema.json)定义三个 Agent 包的结构；正例样例为[合成定性包](examples/qualitative-case-bundle.json)、[合成衍生品包·定量](examples/derivatives-bundle.synthetic.json)、[合成报告结果·定量](examples/report-result.synthetic.json)、[合成衍生品包·定性](examples/derivatives-bundle.qualitative.synthetic.json)、[合成报告结果·定性](examples/report-result.qualitative.synthetic.json)，非成功样例为[缺数/权限未知包](examples/case-bundle.nonsuccess.json)。资料库集合约定见[MongoDB 接口约定](mongo-collections-draft.md)。Schema 与跨包检查只能约束结构和机械可查的语义，不能替代来源许可、数值复算及报告语义核验。

## 2026-11-07 M1 修订记录（D 提出，待四方确认）

针对交接清单点名的三个缺口，本轮修订：

1. **上游包稳定 ID**：信封增加必填 `bundle_id`（生产方分配、内容不变则复用）；`DerivativesBundle.case_bundle_id`、`DerivReportResult.case_bundle_id/derivatives_bundle_id` 必须指向同链上游包的实际 `bundle_id`。
2. **结构化薄弱对象**：`case_records` 增加必填 `case_record_id`、主体、商品、发生期间、引用（≥1）、摘要、可迁移边界；`chapters` 每章必填编号（1–12 各一次）、标题、状态（`CONTENT`/`GAP`），GAP 章禁带正文并必填缺口三要素（描述、所需输入、下一步）；`claim_mappings` 必填主张 ID、章节、锚类型与锚 ID，`MODEL_RUN` 锚必带 `model_run_id` + `field_path`，其余锚禁带模型字段；`branch_statuses` 必填并复制敞口归属。
3. **非成功结果契约**：`CaseAnalysisBundle` 增加 `outcome`（`SUCCESS` / `INSUFFICIENT_DATA` / `SOURCE_PERMISSION_UNKNOWN` / `IDENTITY_AMBIGUOUS`）；非 SUCCESS 必填 `gap_code`、`gap_detail`，`data_gaps` 非空，不得被 Derivative 消费。SUCCESS 包 `data_gaps` 也不允许为空——已量化不等于没有剩余缺口。
4. **机械可查的语义字段**：`RiskPath` 增加必填 `direction_code`（`INPUT_COST`/`OUTPUT_REVENUE`）；`ModelRun` 增加必填 `market_as_of`；`ExposureField.unit` 允许 null（UNKNOWN 字段单位为空）。
5. **跨包语义检查**：新增 `backend/app/bundle_contract.py`（`check_chain`），契约测试 **39 项**（`backend/tests/test_bundle_contract.py`，含 A 端 2026-11-16 复验指出的 P0 缺陷反例与 P1-4 查重）。规则 ID 清单：
   `envelope:{schema_version|task_id|company_id|generation_id|input_version|input_hash}`、`envelope:bundle_id-unique`、`company:step`、`company:fact_card`、`company:case_record`、`link:case_bundle_id`、`link:case_outcome`、`link:report_case_bundle_id`、`link:derivatives_bundle_id`、`ref:exposure`、`ref:model_run`、`ref:branch_proposal`、`ref:branch_exposure`、`commodity:unknown`、`direction:mismatch`、`model:input_hash`、`model:market_as_of`、`branch:quantified-validation`、`report:chapters`、`report:quantitative-no-quantified`、`report:blocked-ready`、`report:claim-chapter`、`report:claim-model-run`、`report:claim-anchor`、`report:claim-field-path`、`report:branch-coverage`、`report:claim-id-unique`。
   覆盖：信封六字段一致、包 ID 链接与互异、主体逐层一致、商品覆盖、方向匹配、行情时点不晚于基准日、QUANTIFIED 必挂 `CHECKED` 模型运行、章节完整、主张锚点全类型存在性、field_path 可解析、分支状态全覆盖、`REPORT_READY` 不得共存 `BLOCKING`、非成功包不得进入下游。

以上修订在 A/B/C 用正反样例逐项确认前，状态为"修订稿"；确认后本节并入正式契约并视为 v1 冻结基线，其后变更走破坏性变更流程（先更新 Schema、样例与契约测试，再通知全部消费者）。

## 2026-12-06 冻结版修订记录（R-A/R-B/R-C 裁定落地）

依据《M1 契约冻结终裁书》（`m1-freeze-final-ruling-2026-12-05.md`）、DerivReport v1.2 与 12-05 回执、Derivative 11-25/12-05 确认、RiskCase 12-05/12-06 异议裁定。修订均为**增量**（新增可选结构，不改变既有必填），既有样例保持有效；变更走"更新 Schema → 样例 → 契约测试 → 通知消费方"流程已执行。

1. **信封 `as_of` 口径（R-A2）**：包级 `as_of` = 企业**资料基准日**（YYYY-MM-DD）；年精度来源填当年 `YYYY-12-31` 并在 provenance 注明年精度；**情景/决策时点不得写入 `as_of`**，由 `risk_paths` 各步 `period` 承载。跨包校验为语义校验（双方均为资料基准日口径），非逐字同日。
2. **`data_gaps` 口径申明**：M1 修订第 3 条为准——`SUCCESS` 包 `data_gaps` 亦不得为空，无实质缺口写说明性条目。
3. **哈希双轨**：信封新增可选 `content_hash`（包规范化 JSON 哈希：键排序、无空白、`ensure_ascii=false`、UTF-8，排除 `content_hash` 自身与 `generated_at` 类传输性字段；SHA-256 十六进制小写）。与 `input_hash`（链输入哈希）语义不同，**两哈希不可互比**。
4. **`outcome` 第 5 值**：`CONTRACT_VIOLATION`（分歧 3 冻结）——跨包/跨字段矛盾不可调和，按 9 值 `gap_code` 登记表合法组合携带，非 SUCCESS 不得进下游（既有 `link:case_outcome` 覆盖）。
5. **`report_type` 三值**：新增 `STRESS_TEST`（2026-12-05 终局）；`report:quantitative-no-quantified` 对 `STRESS_TEST` 施加等价约束（至少一个 QUANTIFIED 分支）；压力报告的 `SCN-` 情景记录要求由报告侧 N0 承载（负例 RV-11）。
6. **R-A1 结构落点（全部可选新增）**：`CaseAnalysisBundle.profile`（企业画像，字段名品种中立，值按 ExposureField）；`case_records[].adoption_class`（REFERENCEABLE/NOT_REFERENCEABLE/BACKGROUND）；`case_records[].indicators`（结构化指标块）；`case_records[].transferability`（相似点/差异点/不可迁移项三栏）；`CaseAnalysisBundle.scenario_candidates[]`（分歧 1 第①棒，`scenario_id` 全链唯一、RiskCase 分配）；`RiskPathStep.context_refs[]`（宏观/产业引用，`layer` 必填；宏观筛选与产业传导结论**不在 M1 范围**，派活条款已删除）；`Exposure.risk_path_id`（逐腿校验依据）；`DerivReportResult.demo_markers`（演示标注透传登记）。
7. **新增两条机械规则**（R-A3 底线，契约测试 **41 项**）：
   - `deterministic_fields`：判定类字段（`score`/`band`/`red_line_status`/`adoption_class`）的 `provenance.verification_method` 必须声明确定性产出（含 `deterministic`/`确定性`），LLM/模型生成判定即拒收；
   - `demo_label_propagation`：上游对象 `provenance.source_type=DEMO_ASSUMPTION` 时，报告主张锚定该对象（CASE_RECORD/EVIDENCE）必须在 `demo_markers` 登记同一 ID，缺失即拒收。
8. **`direction:mismatch` 逐腿化**（采纳 Derivative 2026-11-25 对按商品粒度掩盖冲突的批评）：敞口声明 `risk_path_id` 时按该腿风险路径精确比对方向；未声明时退化为按商品维度（向后兼容）。

规则 ID 清单（全量 29 个）：`envelope:{schema_version|task_id|company_id|generation_id|input_version|input_hash}`、`envelope:bundle_id-unique`、`company:step`、`company:fact_card`、`company:case_record`、`deterministic_fields`、`demo_label_propagation`、`link:case_bundle_id`、`link:case_outcome`、`link:report_case_bundle_id`、`link:derivatives_bundle_id`、`ref:exposure`、`ref:model_run`、`ref:branch_proposal`、`ref:branch_exposure`、`commodity:unknown`、`direction:mismatch`（逐腿）、`model:input_hash`、`model:market_as_of`、`branch:quantified-validation`、`report:chapters`、`report:quantitative-no-quantified`（含 STRESS_TEST 等价）、`report:blocked-ready`、`report:claim-chapter`、`report:claim-model-run`、`report:claim-anchor`、`report:claim-field-path`、`report:branch-coverage`、`report:claim-id-unique`。

2026-11-02 增加可执行的结构校验：`DIRECT_SOURCE` 与 `USER_PROVIDED` 风险路径环节必须有至少一个引用；`CONDITIONAL_INFERENCE` 必须同时有非空推断前提和未知条件。四个环节均按此规则检查。引用是否真实、是否指向正确主体及期间、是否获准用于模型或报告，仍须另行核验；通过 Schema 不代表 RiskCase 已获业务复核或可发布。

## 共同信封

每个 Agent 输入、输出和持久化阶段结果均带：`schema_version`、`task_id`、`company_id`、`as_of`（北京时间日期）、`generation_id`、`input_version`、`input_hash`、`producer_node`、`reference_ids`。`schema_version` 从 `1.0` 起；不兼容字段变化升级主版本。`generation_id` 不可复用，任何输入、来源、合约规则或核验规则变化均生成新代次。阶段提交事务必须同时检查当前代次、输入哈希和 worker 租约；不匹配的结果只记为过期审计事件，不能改变当前报告。

## D1 持久任务与投递边界

MongoDB 是任务、投递意图、检查点、来源/证据、模型运行、报告版本及审计事件的持久来源；涉及多集合一致写入时使用事务，开发环境也须使用支持事务的副本集。Redis Stream 的消息仅携带任务和代次标识，负责唤醒与消费组分发，不能充当唯一业务记录。任务创建和投递意图在 MongoDB 同一事务提交；投递器扫描未投递意图并写入 Stream，投递成功后记录结果。投递后、标记前崩溃允许重发，由唯一约束、条件更新和节点幂等保证不重复发布。

worker 领取任务时取得带期限的租约并持续心跳；阶段提交比较任务当前代次、输入哈希及租约，成功提交 MongoDB 状态后才确认 Redis 消息。Redis 不可用时保留 MongoDB 中的任务和待投递意图；MongoDB 不可用时不得确认尚未持久提交的消息。租约到期后可重领，但已提交检查点不得重复产生报告版本。来源快照采用文件哈希与 MongoDB 引用，缺失或无引用文件进入恢复检查，处理时遵守逐文件删除规则。

D1 验证至少覆盖：重复消息；写入 Stream 后、标记投递前崩溃；MongoDB 提交后、Redis 确认前崩溃；Redis 与 MongoDB 分别短时中断及重启；租约到期重领；输入变更后旧代次提交；API 与 worker 并发写入。上述结果应能从任务、审计事件和报告版本核对，不以 Redis 缓存中的状态作为成功证据。

## 来源与证据

- `Source`：`source_id`、来源类别、URL 或上传标识、标题、所属法律主体、发布和抓取时间、内容哈希、访问/留存/模型传输/展示/导出权限、解析器版本、获准留存时的快照引用。权限逐项记录，未知不得默认为允许。
- `Evidence`：`evidence_id`、`source_id`、来源版本、页码/位置、许可允许的引用片段、支持的字段或主张、提取方法、核验方法、状态。新版本不能覆盖旧版。
- 候选值分开记录 `source_type`（`PUBLIC_SOURCE`、`USER_PROVIDED`、`DEMO_ASSUMPTION`、`AI_DRAFT`）、`verification_method` 和 `verification_status`（`PENDING`、`CHECKED`、`FAILED`）。`CHECKED` 表示按所记方法通过检查；用户确认不等于独立公开证实。

## RiskCase 输出：`CaseAnalysisBundle`

主体须有法定名称、登记或证券标识、集团关系、身份确认状态和 `as_of`。`RiskPath` 固定四环节：①该主体与具体商品的采购/使用/生产/销售关联，②敞口方向，③价格传导机制，④经营或现金流影响。每环节记录 `support_type`（`DIRECT_SOURCE`、`USER_PROVIDED`、`CONDITIONAL_INFERENCE`、`UNKNOWN`）、主体与期间、证据或用户输入引用、推断前提、未知条件及允许的报告措辞。`VerifiedFactCard` 只收已核实的定性事实，保存主体、范围、期间、风险方向、证据 ID、许可、版本和带类型占位符；条件性推断留在 `RiskPath` 中。

发布定性报告的最低门槛：法律主体已确认；有该主体具体商品业务关联的直接证据或明确标为未独立核实的用户记录；四环节能逐项说明事实锚点与条件性推断。只知道行业归属时为 `NEED_MORE_DATA`；没有企业合同或财务证据时，第四环节只能表述“若……则可能……”，不得断言实际损益。

## Derivative 输出：`DerivativesBundle`

`Exposure` 的商品角色、方向、数量、期限、价格/结算口径分别保存来源类型、方法、状态及证据/输入版本。每个必需字段的公开证实状态为 `PUBLIC_CORROBORATED`，经检查但未独立核实的用户数据为 `USER_PROVIDED_UNCORROBORATED`，缺失为 `UNKNOWN`。汇总 `exposure_source_status` 仅可为 `PUBLIC_CORROBORATED`、`USER_PROVIDED_UNCORROBORATED`、`MIXED` 或 `INCOMPLETE`；`MIXED` 要逐字段点明用户来源。

每个 `InstrumentProposal` 记录敞口映射、产品/合约、条款版本、适用条件、不利情景、缺口、量化状态及原因。`branch_status` 为 `QUANTIFIED`、`QUALITATIVE_ONLY` 或 `VALUATION_SUSPENDED`。只有条款、行情、敞口和适用模型逐项通过时才能 `QUANTIFIED`。`ModelRun` 冻结每个实际使用的字段版本、市场快照、模型/代码/依赖版本、参数、单位、随机种子（适用时）、结果、验证状态与限制；研究估值不得命名为市场报价。

## DerivReport 输出：`DerivReportResult`

包含 `report_type`（`QUALITATIVE_RESEARCH` 或 `QUANTITATIVE_RESEARCH`）、12 章 HTML、审计附录、分支及敞口状态、主张到证据/案例/风险路径/模型字段的映射、核验结果、报告状态和当前代次。只要至少一个分支通过验证且有企业适用量化结果，才可标 `QUANTITATIVE_RESEARCH`；这不意味着其他分支已量化。含用户未独立核实的关键敞口字段时，结果统一标为“基于所提供敞口的条件性研究结果”。

写作模型只接收当前代次、许可允许传输、去除原始数值和未清洗原文的事实卡与标记后的条件性风险路径；数值由确定性渲染器按类型回填。发布前双向核验正文主张与证据/模型锚点，并检查摘要、章节、来源状态、单位、期间和局限一致。

## 三层状态与 API 边界

`node_validation_result`：`PASS`、`BLOCKING`、`BRANCH_INVALID`、`REMOVABLE`、`GAP`。`run_status`：`CREATED`、`RESEARCHING`、`ANALYZING`、`COMPUTING`、`REPORT_VERIFYING`、`REPORT_READY`、`IDENTITY_AMBIGUOUS`、`NEED_MORE_DATA`、`OUT_OF_SCOPE`、`VALIDATION_FAILED`、`SYSTEM_ERROR`、`REJECTED`。`report_status`：`NOT_GENERATED`、`DRAFT`、`VERIFYING`、`REPORT_BLOCKED`、`REPORT_READY`、`SUPERSEDED`。节点判定不能直接当作任务或报告状态。

| 情况 | 任务与报告处理 |
| --- | --- |
| 主体歧义 | `IDENTITY_AMBIGUOUS` / `NOT_GENERATED`，停止企业专属结论 |
| 定性最低证据不足 | `NEED_MORE_DATA` / `NOT_GENERATED`，说明缺口 |
| 核心事实错误或主要结论无锚 | `VALIDATION_FAILED` / `REPORT_BLOCKED`，纠正后以新代次重跑 |
| 单分支失效，核心路径仍成立 | 阻断现有草稿，移除该分支及派生主张，重建并全量核验；其余有效分支可保留 |
| 次要主张失证 | 删除主张和依赖文字，记录删除清单并全量重核 |
| 真实数据缺口 | 披露缺口；满足最低门槛时可出定性报告 |
| 输入或规则改变 | 新 `generation_id`；旧报告 `SUPERSEDED`，旧 worker 不可发布 |

`/api/v1` 包含创建/查询任务与事件、主体确认、来源查询、补充输入、模型运行、报告及审计查询。创建请求用幂等键；写入检查对象版本。报告接口只在**当前代次** `REPORT_READY` 返回正文，否则返回 `409 REPORT_NOT_READY`、当前状态与下一步，不返回旧报告正文。所有状态转换留审计事件。

## 待 D0 关闭

来源矩阵须逐项核实取得、刷新、留存、送入模型及导出权限；交易所当前合约版本与行权方式须复核；金标准样例的预期输出与人工复核口径须冻结。未关闭项不能被测试替身或演示参数暗中替代。
