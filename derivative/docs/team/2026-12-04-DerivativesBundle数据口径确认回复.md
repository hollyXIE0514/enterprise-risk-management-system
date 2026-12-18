# DerivativesBundle 数据口径确认回复

致基座负责人及套期会计负责人  
回复方为 B（Derivative Agent）  
日期为 2026-12-04

**确认结果为确认。** 本次关系的指定数量是 **40 吨**，`notional` 是 **4,000,000 CNY 名义金额**，单份 `contract_terms` 位于包顶层。现有 `DerivativesBundle.json` 已覆盖这三项，基座可按下列口径开始适配。本回复沿用原评审包的数据和文件版本。

## 适用的交付包

| 项目 | 值 |
| --- | --- |
| `kind` / `schema_version` | `DerivativesBundle` / `2.0` |
| `hedge_accounting.contract_version` | `1.0` |
| `delivery_scope` / `classification` | `HEDGE_ACCOUNTING_INTEGRATION` / `SYNTHETIC_TEST_ONLY` |
| `status` | `SUCCESS` |
| `bundle_id` | `HEDGE_ACCOUNTING_dc9f3d85a2cb91f388a92d912430da4652b36a2ad9a26e88f480266cad88a698` |
| `task_id` / `generation_id` | `SYN_TASK_001` / `SYN_COMPLETE_GENERATION_001` |
| `case_bundle_id` / `company_id` | `SYN_COMPLETE_CASE_001` / `HUNAN_YUNENG_SYNTHETIC_TEST_CASE` |
| 文件 SHA-256 | `468ce60d0a51ebb33a6972a2cad4a1c6e792166cd0bf3f98e946d48e077cb3dd` |

本确认适用于一条采购敞口、一笔期货、一次计量的合成联调样例。`SUCCESS` 和 `CHECKED` 分别表示本包成功生成、合成估值已复算通过。基座可据此派发给 D 的联调流程。

## 三项口径确认

### 1. 套期关系指定量取 `designated_quantity`

| B 字段 | 本次值 | 适配含义 |
| --- | ---: | --- |
| `exposures[0].quantity` | 90 吨 | 采购业务总量 |
| `exposures[0].locked_quantity` | 20 吨 | 已锁价量 |
| `exposures[0].open_quantity` | 70 吨 | 未锁价量，`90 − 20` |
| `exposures[0].hedge_existing` | 10 吨 | 同一覆盖口径下的既有对冲量 |
| `exposures[0].available_for_designation` | 60 吨 | 本条敞口的可指定上限，`70 − 10` |
| `exposures[0].designated_quantity` | **40 吨** | 本次模拟指定量，D 建关系使用此值 |
| `exposures[0].unreconciled_quantity` | 0 吨 | 未核清差额 |

适配时校验总量等于锁价量与未锁价量之和，可指定上限等于未锁价量扣除既有对冲，且指定量大于零并处于上限以内。当前 `hedged_item.quantity` 同为 40 吨，可用于交叉校验。`hedge_coverage_basis` 提供业务腿、起止、价格基准和既有对冲条款编号。企业净价格敏感量在本样例里也正好为 40 吨，D 统一以显式的 `designated_quantity` 建关系。

### 2. 名义金额与期货手数分别映射

| B 字段 | 本次值 | 适配含义 |
| --- | ---: | --- |
| `contract_terms.lots` | 40 手 | 工具合约手数 |
| `contract_terms.multiplier` | 1 吨/手 | 单手对应的实物数量 |
| `contract_terms.price` | 100,000 CNY/吨 | 合成建仓价格 |
| `contract_terms.notional` | **4,000,000 CNY** | 名义金额 |

工具数量用 `lots × multiplier` 换算，本例为 `40 × 1 = 40` 吨，与 `designated_quantity` 核对。名义金额用 `40 × 1 × 100,000` 复核。此处 1 手对应 1 吨是该合约的乘数，适配器应读取每份合约的 `multiplier`。

### 3. 当前从顶层读取 `contract_terms`，通过编号关联

本版本的 `contract_terms` 是顶层单个对象。按 `proposals[*].contract_id == contract_terms.contract_id` 关联，本次合约编号为 `SYN_EXECUTED_FUTURE_001`。按 `proposals[*].exposure_id` 关联 `exposures[*].exposure_id`，按 `proposals[*].model_run_id` 关联 `model_runs[*].model_run_id`。同一敞口的被套期项目同时出现在顶层 `hedged_item` 和 `exposures[0].hedged_item`，首版可读取顶层并在两处均出现时校验一致性。

后续扩展多合约时，建议继续按 `contract_id` 显式关联合约记录，将多笔合约的结构和版本与基座、D 一起确认。本次按顶层单对象适配即可。

## 枚举、日期和估值映射

首版 B 保留当前原值。若 D 使用确认书建议的枚举，由适配器映射。

| B 字段 | B 原值 | D 建议映射 |
| --- | --- | --- |
| `contract_terms.instrument_kind` | `FUTURE` | `futures` |
| `hedged_item.hedge_type` | `CASH_FLOW_HEDGE` | `cash_flow` |
| `hedged_item.risk` | `COMMODITY` | `commodity` |
| `hedged_item.kind` | `FORECAST_TRANSACTION` | `forecast` |
| `exposures[0].quantity_unit` | `tonne` | 公吨，展示为「吨」。1 公吨等于 1,000 千克 |
| `status` | `SUCCESS` | B 侧生成成功 |

- B 顶层 `as_of` 为 `2030-01-01T09:00:00+08:00`，表示 A、B 共同的基准时点。需要纯日期时按原北京时间偏移取 `2030-01-01`。估值行情时点取 `model_runs[*].market_as_of`，本次为 `2030-06-30T16:00:00+08:00`。`hedged_item.maturity` 为 `2030-07-01`。
- 量化方案须满足 `proposals[*].branch_status = QUANTIFIED`，所关联模型运行须满足 `validation_status = CHECKED`。金额读取 `model_runs[*].results`，币种取同一对象的 `currency`。
- 本次 `results.instrument_fv = +400,000 CNY` 为工具自指定以来的价值变动，已含 `results.variation_settlement_cashflow = +400,000 CNY`。该结算额单列用于核对，汇总工具侧变动时只计一次。`results.post_settlement_tool_balance = 0` 是结算后余额，测试使用期间变动。
- 本次 `results.hedged_pv = −400,000 CNY` 为被套期项目指定部分因商品价格风险产生的现值变动。采购现金流出增加以负数表示。适配时保留两侧原始符号。

## 基座传递及验收

1. 基座拿到 B 的 `DELIVERED` 回执后，按 `path` 取得本轮文件，并用回执的 `sha256` 核对文件。包内的 `status` 为 `SUCCESS`。首版按 `schema_version = 2.0`、`hedge_accounting.contract_version = 1.0` 识别格式，并将合成联调包派发到 D 的联调入口。
2. 适配器可先单独验证 B 包的字段和数量。端到端建立关系时，同时传入同代次的 `CaseAnalysisBundle.json`。校验 `B.case_bundle_id == A.bundle_id`，并核对 `task_id`、`company_id`、`generation_id` 和 `as_of`。D 输出的 `case_bundle_id` 与 `derivatives_bundle_id` 分别保存 A 和 B 的 `bundle_id`。企业名称、身份状态、风险路径和 A 的结论由 A 提供。C 报告由 C 原通道交付，D 可引用其编号作为补充证据。
3. 正例应得到一条 **40 吨、40 手、名义金额 4,000,000 CNY** 的待复核关系，进入 D 后续测试。首版样例 `data_gaps = []`。缺失估值、引用断裂、数量无法勾稽、状态未通过或 A/B 代次不一致时，记录具体缺口或拒绝原因，停止该关系的量化处理。适配器保留 B 原始数值及引用，归一化字段在 D 侧另存。

本次请沿用已评审的 `DerivativesBundle.json` 和配套 `CaseAnalysisBundle.json`。本回复作为基座适配和 D 导入测试的口径说明。
