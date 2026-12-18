# 契约与 Schema 修订清单：三层资料、敞口拆分与情景候选

日期：2026-11-08。依据《风险诊断到敞口分析：职责与任务调整》。本清单是 D（基座集成）按该文件第 5 节提出的**修订提案**：未直接修改 [Schema](agent-bundles.v1.schema.json) 与 [契约](contracts.md) 的任何字段——按文件要求，新增字段先列清单、修订总体方案与契约、经 A/B/C 逐项确认后合入。现有 M1 修订稿（2026-11-07）中与本文不冲突的部分维持"待确认"状态。

## 一、与现有 M1 修订稿的关系（无需新字段，已实现）

| 新文件要求 | 现有机制 | 状态 |
| --- | --- | --- |
| RiskCase 与 Derivative 风险方向冲突时阻断退回 | `check_chain` 的 `direction:mismatch` 规则：敞口方向必须匹配同商品风险路径的 `direction_code`，冲突即 `CONTRACT_MISMATCH / VALIDATION_FAILED` | 已实现并有测试 |
| 输入更正后旧情景和旧报告不可发布 | 代次保护：更正产生新代次，`/report` 立即 409，旧包保留不发布（G1 矩阵） | 已实现并有测试 |
| 非成功结果（缺数/权限未知/主体歧义） | `CaseAnalysisBundle.outcome` 契约 | M1 修订稿，待确认 |
| `RiskPath` 与 `Exposure` 交接 | 稳定 `bundle_id` 链接 + 商品/方向/行情时点交叉检查 | M1 修订稿，待确认 |
| 敞口数量未知不得量化 | `ExposureField.UNKNOWN` → 值必须为 null；缺关键字段分支停估（P1 矩阵中期权分支示范） | 已实现并有测试 |

## 二、需新增字段的修订提案（待四方确认，未合入 Schema）

### 提案 A：敞口锁价拆分（对应"敞口已部分锁价不得按总量套保"）

在 `Exposure` 增加可选拆分组（与现有 `quantity` 并列，逐字段带来源状态）：

```
locked_quantity   {value, unit, provenance, field_status}   已固定价格的部分
open_quantity     {value, unit, provenance, field_status}   未定价、随市价变动的部分
hedge_existing    {value, unit, provenance, field_status}   既有对冲覆盖
inventory_quantity{value, unit, provenance, field_status}   库存（口径说明必填）
```

约束：`open_quantity.value + locked_quantity.value ≤ quantity.value` 由确定性代码核对；只用 `open_quantity` 做量化分支输入。锁价样例（电缆厂 100 吨中 60 吨已锁价）在确认后加入反例矩阵。

### 提案 B：情景候选（对应"情景不是价格预测、不生成敞口"）

`CaseAnalysisBundle` 增加可选 `scenario_candidates` 数组，每项：

```
scenario_id        稳定 ID
description        条件性情景（"若需求走弱、商品价格下跌"），禁止写成预测
source_ref_ids     提出该情景所依据的宏观/产业引用
status             PROPOSED（仅候选）/ INPUTS_INCOMPLETE（输入不全，只作有界定性讨论）/ COMPUTABLE（输入冻结，可交 Derivative 复算）
missing_inputs     INPUTS_INCOMPLETE 时必填
```

约束：Derivative 只对 `COMPUTABLE` 情景做压力复算，且价格幅度、订单变化、资金需求逐输入有来源或明确标为测试假设；结果在报告中一致标注"条件性情景"。

### 提案 C：宏观/产业上下文引用（对应"可独立追溯、不误读为企业敞口事实"）

`RiskPathStep` 增加可选 `context_ref_ids`（与现有 `reference_ids` 分列）：企业证据引用保持 `reference_ids` 语义不变；宏观因素、产业传导的引用（含来源、观察日期、适用商品/地区/期间、相反证据）进入 `context_ref_ids`。页面与审计按两组分别展示，宏观/产业内容一律不渲染为数量或金额。RuleCase 内部的宏观筛选、产业传导子步骤仍由 RiskCase 负责人交付，基座只负责引用可追溯。

### 提案 D：方向冲突退回（衔接 Derivative 冲突退回规则）

现有 `direction:mismatch` 是"拒绝"语义。按新文件，Derivative 收到与合同证据冲突的初步方向时应**退回并说明差异与所需补证**，而不是自行改写。提案：`DerivativesBundle` 增加可选 `returned_conflicts` 数组（conflict_id、方向差异说明、所需补证、退回的 risk_path_id）；worker 见到该字段时任务转 `NEED_MORE_DATA / RISK_DIRECTION_CONFLICT`，事件写明退回对象。

## 三、确认流程

1. 本清单先交 A/B/C 逐项书面确认（每项提案：同意/修改/拒绝 + 理由）。
2. 确认后 D 按总体方案 → 契约 → Schema 顺序修订，正反样例与契约测试同步更新，破坏性检查跑全量。
3. 未确认前，二节各提案不进入任何实现；一节现有机制继续按 M1 修订稿执行。
