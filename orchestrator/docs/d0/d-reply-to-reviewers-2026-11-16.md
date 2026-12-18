# D 对三方回复的书面答复（2026-11-16 修订版附函）

依据《三方意见对照与接口会决议底稿》（interface-meeting-prep-2026-11-16.md）。本文回答三方提问中属于 D 职责的问题；分歧裁决仍留接口会。P0 四处已修复（提交 `cb617e9`，全量 182 项测试通过），修复清单见底稿第四节。

## 一、回复 B 的三个问题

**Q1｜`INVENTORY_DOWN` 归类**：采纳你的默认——归 `OUTPUT_REVENUE`，暂不单列 `INVENTORY`。理由：现有试点（湖南裕能）风险路径以采购端为主，库存场景未出现；M2 期间若 A 的风险路径出现库存跌价场景，再按"枚举随 schema_version 递增评审"的流程加值，避免现在过度设计。

**Q2｜前端 12 章硬编码**：确认存在，位置两处——`frontend/tests/run-flow.test.ts` 对演示预览断言 12 章（`toHaveLength(12)`）；`frontend/src/App.vue` 的正式报告区按 `chapters` 数组渲染（无下标硬编码，改动面小）。若采纳 13 章：正式报告渲染无需改（数组驱动），测试断言按数组长度改写，预计半天内完成。D 认领，随 13 章裁决一并执行。

**Q3｜`gap_code` 枚举治理**：采纳你的建议——D 维护枚举、A/C/B 只读、变更随 `schema_version` 递增评审、禁止单侧临时扩展。补充一条：枚举值的新增申请走"书面提案 → 三方确认 → D 发布"三步，与提案清单流程一致。

## 二、回答 A 的两个口径问题

**`as_of` 是否允许链上不同**：允许，但限定如下——`CaseAnalysisBundle.as_of` 与 `DerivativesBundle.as_of` 必须**相同**（同一次核定的基准日）；`DerivReportResult.as_of` 允许**晚于**两包（报告撰写日），差值不得影响引用的数据版本：报告引用的所有 `market_as_of` ≤ 报告 `as_of`，且报告不得引用晚于两包 `as_of` 取得的证据（此点由 `model:market_as_of` 与未来新增的 `report:reference-window` 规则机械校验，后者在 P1 批次实现）。反向差异（报告早于数据包）非法。

**交易所合约"适用版本"以哪个日期为准**：建议采用"**估值基准日的现行有效版本**"——即以任务 `as_of` 当日有效的合约条款与行权方式为准，`terms_version` 记录版本号与生效区间；`as_of` 之后修订的规则不追溯适用。你 11-24 交付时请按"每个合约给出版本号 + 生效起止日期"整理，检查器可机械校验 `terms_version 生效区间 ∩ as_of` 非空。

## 三、金标准核对模板（A 待办"金标准样例预期输出"的前置）

模板按五段冻结，逐样例填写：

| 段 | 填写内容 | 机械校验锚点 |
| --- | --- | --- |
| 1. 主体与期间 | 法律主体、`as_of`、适用期间 | `company_id`、`as_of` |
| 2. 风险路径 | 四环节逐项：`support_type`、证据/上下文引用位置、允许措辞 | `reference_ids`、`context_ref_ids`、`allowed_wording` |
| 3. 敞口字段 | 逐字段：值、单位、`field_status`、来源类型、核验方法 | `ExposureField` 五元组 |
| 4. 分支与报告 | 每 proposal：`branch_status` + 原因；报告 `report_type`、各章 CONTENT/GAP | `branch_statuses`、`chapters[].status` |
| 5. 禁止出现的表述 | 该样例不得出现的措辞清单（如"已发生净损失""全量套保"） | 契约测试的反向断言 |

每格须有：预期值 + 依据（来源/模型引用）+ 复核人。A 11-20/11-24 交付后，D 先出一份**已填样例**（用湖南裕能 R2 情境）作为填写范例，再交业务复核人裁定。

## 四、材料补发清单

| 材料 | 状态 |
| --- | --- |
| `mongo-collections-draft.md` | 已在仓库 `docs/d0/`（此前打包遗漏，非缺失）；A 收到本附函即视为补发，请按承诺 2 个工作日内回复 4 项问题 |
| 定性衍生品/定性报告样例 | 已在仓库 `docs/d0/examples/`，契约正文第 5 行已补引用（本次提交） |
| 电缆厂锁价样例 | `docs/d0/examples/proposal-a-locked-quantity-sample.json`（本次提交，含你要求的 `unreconciled_quantity`/`hedge_coverage_basis` 与 B 的单位分离规则） |
| `examples.zip` 的 `__MACOSX` 条目 | 根因是 macOS 打包工具；今后材料一律从 Git 仓库导出（`git archive`），不再手工压 zip |
| B 的《上游数据清单 v3.0》 | **仍缺**，请 B 补交——13 章与 V01–V27 的冻结前置 |

## 五、待接口会裁决（本文不做主）

分歧 1–7 见底稿第三节。其中 P0 相关的三条规则（`report:claim-anchor`、`report:claim-field-path`、`report:branch-coverage`、`envelope:bundle_id-unique`）已按 A 的建议编号实现并测试，接口会只需过目确认；B 的 5 值 outcome、C 的 v2 结构等仍待三方表态。
