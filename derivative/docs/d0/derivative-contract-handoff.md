# Derivative 合约草案完整性与 DerivReport 交接（静态草案）

> 2026-11-07。本文只定义字段、状态和核验边界。当前没有 RiskCase 企业数据、已启用定价路线或可交接的真实合约。机器规则见 [合约完整性规则](derivative-contract-completeness.json)，字段结构见 [v2 Schema](agent-bundles.v2.schema.json)。

## 一条敞口的交付单位

这里的 `exposure_id` 由 Derivative 根据 RiskCase `exposure_inputs[]` 核定后产生；RiskCase 只给原始业务资料和风险路径。`DerivativesBundle.exposure_assessments[]` 对每个上游资料组保留核定、缺口或方向冲突状态，核定的 `exposures[]` 保留原始组引用。未核定时可以只有评估与补数请求，不生成虚构合约或推荐。

Derivative 对每条 `exposure_id` 生成独立候选、计算及推荐。被选方案对应一个 `DerivativeContractDraft`；多腿策略在 `legs` 中逐腿列明 `term_id`、`term_version`、方向和完整经济条款。若各腿须分开签署，输出各自的合约草案并保留同一 `proposal_id` 的组合关联，不把不同法律文件伪装成一份已签合同。

草案同时绑定 `proposal_id`、`generation_id`、`input_hash`、`contract_draft_version`、`terms_hash` 和 `contract_hash`。当前代码对 JSON 对象按键排序，以 UTF-8、紧凑分隔符且不转义非 ASCII 字符序列化，再计算 SHA-256：单腿草案的 `terms_hash` 覆盖合约腿引用顺序中的完整条款记录；组合草案先纳入 `strategy_term_id` 对应的整体条款，再按腿顺序纳入各腿条款（均含版本和事件）。`contract_hash` 覆盖草案正文及逐腿条款，但排除 `contract_hash` 本身和独立审批状态 `review_status`。草案 ID 必须指向确定版本；条款或正文变更须生成新版本及新哈希，不得覆盖旧版。DerivReport 按收到的哈希重新核对，并拒绝旧代次或正文被改动的草案。

## 两个独立门槛

| 门槛 | 通过条件 | 未通过时 |
| --- | --- | --- |
| 条款完整性 | 全局、场内/场外及产品特有字段有 RiskCase 来源；不适用项有明确规则；收益、观察、行权、结算、费用、担保及异常事件能按原条款表达；跨包主体、代次和版本一致 | `CONTRACT_INCOMPLETE`，逐字段向 RiskCase 补数；不能交付为完整草案 |
| 量化推荐交接 | 选中草案已达 `COMPLETE_FOR_REVIEW`；该候选的模型路线已启用，所有相关 `ModelRun` 与企业净损益、极端压力结果均为 `CHECKED`；排序追踪与当前输入一致 | 不给出 `QUANTIFIED` 首选，不把未核验数值交 DerivReport |

`COMPLETE_FOR_REVIEW` 只说明条款足以提交业务、交易对手与法务审核，不说明报价可成交、授信已批、交易已签署或法律可执行。`review_status` 是该版本的审批快照；审批状态变化需另记版本化事件，不得修改已锁定的合约正文。

## 条款与数字的来源

企业敞口所依据的原始资料、市场、历史行情、合同环境、权限和源文件引用都来自同一代 RiskCase 输入；净敞口由 Derivative 核定。LLM 只提议产品、条款映射、定价模型及方法，并说明理由；代码核对适用性、计算价格与现金流、企业商品净损益、极端行情结果和排序。合同法律与操作条款不得由 LLM 用通用模板补全。字段值为 `UNKNOWN`，或缺允许使用该来源的权限时，保持缺口并要求 RiskCase 补充。

`AnalysisResult` 以 `input_hash`、`proposal_id`、`scenario_set_id`、`model_run_ids` 和 `validation_record_ids` 追踪企业净损益、历史回放、压力测试及成本流动性结果。`Recommendation` 的 `selected_contract_draft_ids` 引用选中方案对应的全部合约草案，以及模型运行和分析结果 ID。Schema 负责结构检查；引用真实存在、是否同一敞口/代次、哈希正确、指标确由代码生成、核验记录是否通过，须由确定性代码检查。

## DerivReport 接收规则

DerivReport 只接收当前代次的 `DerivativesBundle`，按 `selected_contract_draft_ids` 找到全部不可变草案，并逐份核对其版本、哈希、来源权限及 `COMPLETE_FOR_REVIEW` 状态；按结果 ID 读取经检查的模型、企业损益和压力指标。它可整理叙述、版式和引用，并单独检查报告展示及导出权限。

DerivReport 不选择产品或模型，不填合约条款，不修改合约正文、价格、现金流或损益，不把研究草案写成已签约交易。合约缺项、结果无核验、哈希变化、代次过期或展示权限不足时，报告交接拒绝并保留具体失败记录。

## 当前代码边界

`backend/app/derivative/gates.py` 提供 `validate_model_proposal`、`validate_contract_draft`、`validate_report_handoff`。它读取本仓库静态目录，不访问网络、不生成企业或行情数据。合约法律字段与 RiskCase 的签约环境字段逐值比对；`term_checks.py` 按 `field_bindings` 对照每个逐腿经济字段与 RiskCase 条款字段。`NOT_APPLICABLE` 只在静态产品规则允许、原字段有来源且 `verification_method` 指向规则 ID 时可用。模型路线全部未启用；`route_conditions.py` 中 39 个条件有显式状态，其中 5 个结构条件有代码判定，其余涉及行情、校准或产品专属检查，均明确拒绝。代码还没有收益表达式精确性、组合经济关系、场所法律语义、数值和排序的独立核验器，因此当前不会放行量化方案。传入的核验回调将来必须由确定性代码提供，不能由 LLM 的自述或布尔标记代替。此模块尚未接入运行中的 Derivative/DerivReport 管线；真实 RiskCase 输入交付后需要做 Schema、跨包引用和业务字段验收，并补齐计算器及核验器。
