# Derivative 模型选择、计算与合约检查协议（静态草案）

> 2026-11-07。本文定义判定顺序和失败结果，不含企业数值、模拟行情或测试样例。相关结构见 [v2 Schema](agent-bundles.v2.schema.json)、[产品矩阵](commodity-product-matrix.json)、[模型目录](commodity-pricing-model-catalog.json)、[产品—模型—方法适用规则](commodity-model-applicability.json)及[合约交接规则](derivative-contract-handoff.md)。当前目录及适用路线全部为 `PLANNED`，不能据此宣称任何产品已可定价。

## 1. 输入冻结与权限

每次计算绑定同一 `task_id`、`company_id`、`generation_id`、`input_version`、`input_hash`、`case_bundle_id` 和 `market_snapshot_id`。所有企业敞口、条款、行情、历史及签约资料均经 RiskCase 输入；Derivative 不另取外部事实。代码核对引用可解析、字段来源、用途许可、时点、主体、商品、单位、币种和交易日历。任一关键引用或权限未知时，只停止受影响分支并生成逐字段 `DataSupplementRequest`；不同代次不得拼接。

Schema 只做结构门槛。跨包 ID、来源许可、字段状态、行情发布时间是否早于 `as_of`、历史回放的当时可得性，以及市场报价是否可执行，必须由确定性代码检查。

## 2. 产品与模型选择

1. LLM 在允许传输的 RiskCase 信息和版本化产品目录内，为每条敞口提出候选合约或逐腿组合，并说明该商品风险方向、期限及企业约束为什么适用。
2. LLM 对每组待定价条款提交 `ModelProposal`：所覆盖的 `term_ids`、`pricing_model_id`、`numerical_method_id`、`applicability_rule_id`、模型和规则版本、适用假设及选择理由。它不得提交价格、希腊值、现金流或损益作为计算结果。
3. 代码先检查产品特征在矩阵中、收益事件可类型化、条款及存续状态齐备；再检查模型与方法及适用路线均已启用、该路线覆盖产品/收益/行权方式、风险因子和校准数据齐备。选择了目录中存在但仍为 `PLANNED` 的路线，返回 `ROUTE_NOT_ENABLED`，不进入估值。
4. 检查失败返回 `MODEL_CHOICE_REJECTED`，附失败规则和可补字段。LLM 可依据这些原因重新选择一次已验证模型；仍不能通过则该分支 `VALUATION_SUSPENDED`。代码不得静默换模型，LLM 不得用文字绕过失败。

解析式 Black-76、Bachelier 仅用于条款完全匹配的欧式普通期权或其逐腿组合；美式/百慕大式需经验证的提前行权方法，路径结构需完整观察与存续状态。对可能为负的商品期货价格，不把对数正价格模型强行套用；须检查市场提供的是正态还是对数正态波动率口径。CME 曾因相关能源期货可能出现负价格而将指定期权的结算/保证金估值改用 Bachelier 模型，[官方清算通知](https://www.cmegroup.com/notices/clearing/2020/04/Chadv20-171.html)提供了具体例证。商品期权条款可分别包含均价、障碍和行权特征，须以完整特征组合检查，见 [FpML 商品期权结构](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/confirmation/schemaDocumentation/schemas/fpml-com-5-13_xsd/elements/commodityOption.html)。

## 3. 纯代码计算

通过门槛后，代码按冻结的条款事件顺序构建曲线、校准参数、执行解析/树/PDE/积分/路径或动态规划方法，生成逐腿价值、日期化现金流、敏感性、误差和限制。组合价值、权利金、费用、保证金或担保需求由各腿和合约规则汇总，不将多腿产品当作一个未展开的名称。

每条敞口在同一情景下计算：`企业商品净损益 = 业务现金流 + 已有保护现金流 + 新策略现金流 - 新策略权利金 - 手续费 - 资金及担保成本`。每项均按真实付款日、方向、数量、单位与币种记账，避免已有保护或权利金重复计入。DerivReport 只读取经检查的数值及来源，不重新计算。

## 4. 数值与结构检查

| 检查 ID | 必须检查的内容 | 未通过时 |
| --- | --- | --- |
| `TERMS_COMPLETE` | 标的、逐腿方向与比例、收益及触发、观察/行权/结算、费用、中断和存续状态都能逐事件表达 | `INPUT_GAP` 或 `UNSUPPORTED_FEATURE_COMBINATION` |
| `MODEL_APPLICABLE` | 模型假设、价格符号、波动率口径、提前行权、路径状态、相关性与所需市场数据一致 | `MODEL_CHOICE_REJECTED` |
| `CASHFLOW_RECONCILED` | 每腿事件现金流、组合净现金流与企业损益账本逐项相等；方向、单位、币种和日期一致 | `VALIDATION_FAILED` |
| `BOUNDARY_AND_INVARIANTS` | 零剩余期限、执行价/障碍等号、触发前后、期权非负与适用的平价/单调性、已有定盘和已行权状态 | `VALIDATION_FAILED` |
| `NUMERICAL_STABILITY` | 树/PDE 网格、积分误差、路径模拟种子/置信区间/收敛、相关矩阵正半定及校准残差 | `VALIDATION_FAILED` |
| `INDEPENDENT_CHECK` | 与另一种实现、独立方法或可证明的边界/退化情形复算；记录依据、容差和结果 | 不标为 `CHECKED` |
| `CONTRACT_COMPLETE` | 合约草案的签约主体、逐腿经济条款、主协议/确认书关系、费用担保、异常与操作条款均有来源且非未知 | `CONTRACT_INCOMPLETE` |

具体产品还须执行[产品矩阵](commodity-product-matrix.json)的 `checks`；矩阵中的 `PLANNED` 不得在输出中改写成 `SUPPORTED`。每次 `ModelRun` 留下模型提案、代码适用性结果、实际模型/方法/代码版本、输入哈希、校准与数值诊断、独立检查记录。

## 5. 极端行情与排序

真实 RiskCase 数据到达后，先冻结同一敞口的历史极端窗口、压力边界、再平衡规则、费用口径、最差场景组和“效果相当”容差，然后计算各候选策略；不得看完结果再挑窗口。区分企业实际历史损益、用当前敞口回放历史行情以及假设压力情景。

代码先排除违反企业限制、缺市场输入、模型或数值检查失败的分支；对剩余分支按企业采用策略后的最大净亏损、最差场景组平均净亏损依次比较；风控效果相当才按腿数、路径依赖、监控与运营负担选择简单方案。LLM 只依据已核验排名提出首选并解释，不得修改计算结果或把停估方案称为数值最优。

## 6. 最终交接

Derivative 对每条已选敞口形成一份或多份 `DerivativeContractDraft`：逐腿条款、组合关联、来源和版本齐全时为 `COMPLETE_FOR_REVIEW`；缺必填条款时为 `CONTRACT_INCOMPLETE` 并提出 RiskCase 补数请求。该状态只表示条款完整；量化推荐还须有经检查的定价、企业损益及压力结果。`DerivativesBundle` 同时保留候选与淘汰理由，交 DerivReport 整理研究报告。`COMPLETE_FOR_REVIEW` 表示可供业务、交易对手和法务审核，不代表已签署或可执行。

## 7. 当前可执行范围

`backend/app/derivative/gates.py` 已把静态目录核对、合约必填与来源核对、报告交接引用核对写成可调用的拒绝式门槛。`schema_validation.py` 对当前 v2 Schema 的关键词进行拒绝式运行时结构验证；`input_acceptance.py` 核对输入身份、来源/权限索引、字段状态与观测/发布时间；`data_requirements.py` 生成绑定旧代次的逐字段补数请求；`proposals.py` 只解析有目录 ID 的 LLM 候选并拒绝数值结果；`selection.py` 只比较同一冻结情景和有核验标识的候选；`contract_preparation.py` 只从有版本的 RiskCase 条款复制草案字段，缺项停在 `CONTRACT_INCOMPLETE`。这些工具尚未组成完整执行链；Schema 验证器不是通用 JSON Schema 库，尚未经过真实完整输入验收；核验标识仍须由集成层查证实体和检查记录。

敏感度、现金流、企业损益、单时点情景、多日递推、套保效果、资金占用和局部数值检查已有明确输入下的独立计算入口；详见[工具范围](commodity-pricing-tools.md)。它们尚未连接 RiskCase、完整产品条款、`ModelRun` 或此处的运行时门槛。收益事件精确性、完整真实合同现金流、模型参数校准、独立复算来源、全链路排序与报告交接仍未完成。所有产品/模型/路线仍未启用；目前不进行企业估值、情景生成或真实回测。RiskCase 真实且用途获准的数据交付后，再检查分支是否满足定价和合约完整性门槛。
