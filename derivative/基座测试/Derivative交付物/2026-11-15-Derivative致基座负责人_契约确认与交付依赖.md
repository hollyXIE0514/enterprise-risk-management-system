# Derivative 致基座负责人：契约确认、接口差异与交付依赖

> 2026-11-15。C（Derivative）交给 D（基座集成）汇总、供四方接口会核对的书面回复。依据 `基座测试/00_给三位负责人_确认与交付总说明.md`、同目录 M1 契约及增量提案，并对照本仓库 `docs/d0/agent-bundles.v2.schema.json`、`docs/d0/derivative-input-field-dictionary.md` 和 2026-11-08 职责补充。本文提出 C 的确认与修改意见；A/B 尚未确认，D 尚未冻结契约。基座目录的 v1 合成样例不自动升级为本项目 v2 输入或企业事实。

## 一、M1 修订稿逐项回复

【M1-① 稳定包 ID 与跨包链接】同意。Derivative 输入保留所依赖的 `case_bundle_id`，输出同时保留 `case_bundle_id` 与 `input_bundle_id`；三个 ID 各指实际的稳定包 ID。下游必须校验任务、法律主体、商品、期间、代次、输入哈希和引用链。请 D 明确 v1 `CaseAnalysisBundle` 与 v2 `DerivativeInputBundle` 的版本映射，不按相似字段名推定为同一包。

【M1-② 非成功结果】同意。`CaseAnalysisBundle.outcome != SUCCESS` 时，不进入 Derivative 的敞口与估值流程；保留结构化缺口供页面说明。成功的诊断包仍可能缺企业合同字段，Derivative 对相应资料组返回 `INPUT_GAP` 和补数请求，不把 RiskCase 的 `SUCCESS` 解释为可量化。

【M1-③ 结构化对象】同意。C 负责的分支状态必须指向已核定的 `exposure_id`；核定前的缺口和冲突以 `exposure_input_id`、`risk_path_id` 定位，不虚构敞口 ID。12 章与主张映射由 B 负责，C 向 B 交付可解析的模型、分析、合约和字段引用。

【M1-④ 风险方向码与行情时点】修改。保留 RiskCase 的初步 `direction_code`，但它不是 Derivative 已核定的敞口方向；若合同证据相反，应允许输出 `DIRECTION_CONFLICT` 及补证，而非要求改写上游方向后才能成包。`ModelRun` 必须指向同代市场快照，并能取得实际使用输入的观察时点；v2 已有 `market_snapshot_id` 和快照 `observed_at`，请在 v1 `market_as_of` 与 v2 时点之间明确映射和粒度，禁止晚于估值时点或混用不同时点数据。

【M1-⑤ 跨包机械检查】修改。赞同错主体、旧代次、错哈希、错商品、错行情时点和无 `CHECKED` 模型的 `QUANTIFIED` 分支被拒；方向检查需区分“可退回的诊断与合同证据冲突”和“已标为量化却与核定敞口不一致”。前者必须允许结构化冲突结果通过包校验并阻断后续量化，后者拒绝。`CHECKED` 应对应独立验证记录和冻结的输入、模型、代码版本，不能只凭单一状态字符串放行。

## 二、2026-11-08 增量提案逐项回复

【提案 A 敞口锁价拆分】修改。同意逐项保留原始量、已锁价、未定价、库存及已有保护，但不要把四个汇总数量直接作为 RiskCase 提供的净敞口。v2 已在 `business_legs[].fields.fixed_price_portion`、原始数量与定盘日程、`existing_protections[]`、`inventory_records` 记录来源；Derivative 逐期形成 `exposure_assessments[]` 和 `exposures[].fields.net_price_sensitive_quantity`。请冻结逐腿数量守恒、单位与期限对齐、覆盖腿归属、重复抵扣阻断及未知值停估规则。100 吨中 60 吨锁价只说明最多 40 吨待进一步核定，不自动得到 40 吨净敞口或套保量。

【提案 B 情景候选】修改。同意 RiskCase 提条件性情景、Derivative 对冻结输入作确定性压力复算。建议 RiskCase 状态只表示“候选”和“缺哪些输入”；`COMPUTABLE` 由 Derivative 在逐项核对价格幅度、订单变化、基差、资金及适用期间、来源或测试假设后判定，不能由上游单独宣告。场景数值与企业敞口数量分离，缺联合输入时仅作有界定性说明。

【提案 C 宏观／产业上下文引用】同意。`context_ref_ids` 与企业事实的 `reference_ids` 分列，保留观察时间、适用范围和权限。上下文可供 RiskCase 与 DerivReport 解释条件性风险，不进入 Derivative 的企业敞口数量计算。

【提案 D 方向冲突退回】修改。同意退回及 `NEED_MORE_DATA / RISK_DIRECTION_CONFLICT` 的流程语义。v2 已有 `exposure_assessments[].status=DIRECTION_CONFLICT`、`reason`、`data_gap_paths` 及 `supplement_requests[]`；建议在这些对象中增加或明确冲突证据引用、上游 `risk_path_id`、合同方向、诊断方向与具体补证项，由 D 映射任务状态。是否再设 `returned_conflicts[]` 应以避免重复和歧义为准，不在两处维护不同的冲突结论。

## 三、补充确认与交付顺序

【演示任务消息路由】同意规定 worker 只领取与自身模式匹配的任务，并由 D 做领取处过滤及正反测试；演示标记须贯穿包、API 与页面。此项不改变 C 的业务计算口径。

【阻断项认领与大致时间】C 先参加 M1/v2 字段映射与状态评审；契约冻结且 A 确认可交付字段后，先交输入校验、敞口核定和冲突／缺数分支，再交产品准备、经验证的计算分支和 `DerivativesBundle` 正反样例，最后配合 D 的 M3 接线。供排期的暂估：冻结后约 1 周交输入与敞口的可测版本，随后约 2–4 周交逐产品可验证的合成链路；具体量化分支的交付时间以 A 的获准输入、产品条款与独立数值基准到位为前提，逐产品报告，不把 `PLANNED` 路线计入已交付。请 D 在四方对齐后将双方确认的里程碑写入 `DELIVERY.md`。

## 四、C 的验收与交付边界

- 交付产品决策记录、`DerivativesBundle` 合成正反样例、期货现金流独立基准与回测输入、停估样例、已知局限及交付说明。合成样例全程标为演示；正式企业输入由项目负责人在获准后提供。
- 部分锁价不得按总采购量自动套保；缺企业数量、期限或定价口径的分支停估或保持定性；每个量化结果回指冻结企业输入、行情、模型／代码版本及独立核验记录。
- 当前根目录的纯数学工具及静态规则不能替代正式 RiskCase 输入、运行时敞口核定和企业适用量化链路。未通过的产品／模型路线继续为 `PLANNED`。

## 五、接口会须关闭的事项

1. v1 `CaseAnalysisBundle`、v2 `DerivativeInputBundle` 与 v2 `DerivativesBundle` 的版本关系及包 ID／哈希映射。
2. 风险诊断方向码与核定敞口方向码的映射、冲突包可接受的结构和任务状态。
3. 逐业务腿锁价、库存、可转嫁、自然对冲和既有保护的去重与期限口径。
4. 情景 `COMPUTABLE` 的判定方、冻结字段和测试假设标识。
5. v1 `market_as_of` 与 v2 市场快照／逐字段观察时点的映射及跨包校验规则。

## 六、供 D 核对的 v1／v2 差异

| 基座 v1 对象 | Derivative v2 草案 | 需要共同决定的转换 |
| --- | --- | --- |
| `CaseAnalysisBundle` → `DerivativesBundle` | `CaseAnalysisBundle` → `DerivativeInputBundle` → `DerivativesBundle` | 增加原始输入包这一环；D 校验两个上游包 ID、各自版本和哈希，不将输入包视为已核定敞口。 |
| `Exposure.quantity`、`direction`、`tenor` | `exposure_inputs[].business_legs[]`；输出 `exposure_assessments[]`、`exposures[].fields.net_price_sensitive_quantity` 和 `adverse_price_direction` | v1 汇总字段不能原样复制为 v2 核定结果；须由 C 按腿、定盘、期限、库存及保护重建。 |
| `InstrumentProposal.model_run_id` | 候选的 `model_proposals[]` 与输出的 `recommendations[].model_run_ids[]` | 候选和通过检查的实际运行分开；不能因提案存在就认为有可用 `ModelRun`。 |
| `ModelRun.market_as_of` | `ModelRun.market_snapshot_id` → `market_snapshots[].observed_at`，各报价另有来源时点 | D 决定快照级和报价级时点的校验规则；禁止用未来或混合时点行情。 |
| `direction:mismatch` 直接拒包 | `ExposureAssessment.status=DIRECTION_CONFLICT`，辅以补数请求 | 冲突结果须可持久化和传给 A，同时阻断量化及报告发布；成功量化包仍须核对方向。 |

以上是字段和语义对照，不是自动转换器。v2 当前仍为草案；D 的 v1 契约检查代码不能直接验证 v2 包。

## 七、请 D 转 A 确认的输入及权限依赖

当前项目存在 `RiskCase_data/` 原始资料目录，但 C 尚未收到“这些资料获准用于 Derivative 独立链路测试”的确认，也未收到可直接消费的正式 `CaseAnalysisBundle`、`DerivativeInputBundle` 及逐来源用途许可记录。因此 C 不从文件名推定主体、来源权利、版本或可计算性，不把该目录直接转换成企业敞口或行情输入。

请 D 向 A 确认并将下列交接结果回传 C；每项均可回答“尚无”，但须明确缺口及补交责任：

1. **正式包及路径**：同一任务、法律主体、商品、期间和代次的 `CaseAnalysisBundle` 与 v2 `DerivativeInputBundle`，各自稳定 `bundle_id`、`case_bundle_id`、`generation_id`、`input_version`、`input_hash`；若 Case 包为非 `SUCCESS`，只交缺口和状态，不进入 C 的敞口计算。
2. **原始敞口资料**：按 `exposure_input_id`、`risk_path_id` 交业务腿、采购／销售数量及日程、价格公式、已定盘和未定盘部分、库存、可转嫁规则、现有保护及企业约束；未知值按 `UNKNOWN` 和 `null` 交，不预先给“净敞口”。
3. **产品、行情及历史资料**：逐版本 `terms_catalog[]`、`market_snapshots[]`、`history_sets[]`、压力边界和签约环境；缺少的产品或时点明确记 `data_gaps[]`。没有条款、行情或独立验证记录的分支由 C 停估。
4. **来源与用途许可**：逐字段可解析的 `source_refs[]`、`permission_records[]`、证据位置、观察／发布时间、核验方式和状态。请特别明确 `RiskCase_data/` 每类文件是否获准被 C 读取、留存、用于内部计算、送入模型、在报告中展示和导出；权限未知即不使用该用途。
5. **合成联调样例**：若 D 的 M3 仍要求合成正反样例，请 A/D 提供或批准一组与冻结 v2 契约匹配、全程标注 `SYNTHETIC` 的输入及预期断言。C 可以基于该获准输入生成 Derivative 的输出和反例，不自行编造企业、行情、模拟 RiskCase 包或压力结果；基座已有 v1 样例仅用于理解旧契约。

请 D 负责裁决并发布第六节的 v1／v2 映射、冲突状态及契约测试版本，再通知 C 冻结版本号。上述 A/D 交接未完成前，C 可继续维护纯数学工具、静态门槛与接口设计；涉及企业敞口、`ModelRun`、量化 `DerivativesBundle` 的链路按缺口停在非成功或定性状态。C 不代替 A 核验原始资料，也不代替 D 宣告跨包契约冻结。

## 八、C 本次交付状态

请同时查看本交付目录的 `DELIVERY.md`。C 已提供产品状态决定、无量纲期货现金流手算基准、逐笔锁价数量门槛和停估字段状态卡；正式输入消费者、企业净敞口、v2 `DerivativesBundle` 正反 JSON、真实历史回测输入及量化联调尚未完成。`DELIVERY.md` 逐项说明了不能交付的原因、所需 A/D/B 确认与下一关口。D 不应将这份 M1 回复登记为 M2 模块验收通过。
