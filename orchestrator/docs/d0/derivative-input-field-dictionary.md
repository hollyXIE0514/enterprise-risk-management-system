# RiskCase → Derivative 字段契约草案

> 2026-11-07。内部契约说明，不包含合成输入、模拟行情或企业数值。给 RiskCase 负责同学的材料仅需[数据清单](../team/2026-11-07-RiskCase交付Derivative输入清单.md)和[字段与口径要求](../team/2026-11-07-RiskCase交付Derivative字段与口径.md)两份；机器契约见 [v2 Schema 草案](agent-bundles.v2.schema.json)，仍待 RiskCase 对字段可交付性确认。

2026-11-17 补充：第二份文件的第 7 节列出高风险 `OBJECT`/`ARRAY` 字段的内部组成项。`value_shapes.py` 只检查其中部分通用结构；v2 Schema 的 `Field.value` 仍是开放值，完整产品语义与条款来源须在首包评审后继续约束。

## 共通信封

| 字段 | 类型与约束 | 含义 |
| --- | --- | --- |
| `schema_version` | 非空字符串 | 输入契约版本；不兼容变更升主版本 |
| `bundle_id`、`case_bundle_id` | 各为稳定非空 ID | 本输入包及所依赖的 RiskCase 风险分析包 |
| `task_id`、`company_id` | 稳定非空 ID | 同一任务和已确认法律主体 |
| `as_of` | 带时区的估值观察时刻 | 全包当前状态的截止点；行情可有各自早于该点的观察时间 |
| `generation_id`、`input_version`、`input_hash` | 新代次 ID、递增版本、规范化内容哈希 | 补交或输入变化后的冻结边界；禁止混合代次 |
| `reference_ids` | 唯一 ID 列表 | 本包使用的来源、证据、条款及市场快照引用 |

## 字段值与来源的共同结构

任何企业、条款或行情字段均须提供 `value`（可为 `null`）、`value_type`、`unit`、`currency`、`observed_at`、`valid_from`/`valid_to`、`source_ref`、`verification_method`、`verification_status`、`field_status` 和 `permission_ref`。`field_status=UNKNOWN` 或 `NOT_APPLICABLE` 时 `value=null`；`USER_PROVIDED_UNCORROBORATED` 与 `PUBLIC_CORROBORATED` 不可互换。已知值须有来源和权限引用。时间戳须带时区；价格另外区分实际成交、可执行买/卖报价、指示报价和模型标记。

`source_ref` 指向唯一 `source_record_id`，其中记录来源 ID、版本、原文位置、发布日期、取得时间和允许的引用片段。`permission_ref` 分别记录自动获取、留存、内部计算、模型传输及报告展示/导出；未知权限不得推定为允许。单位和币种换算还须引用具体换算规则、汇率定盘源及版本。

## 企业原始资料与 Derivative 敞口核定

| 对象 | 必需字段组 | 条件字段组 |
| --- | --- | --- |
| RiskCase `exposure_inputs[]` | `exposure_input_id`、`risk_path_id`、`commodity_id`、原始 `business_legs[]`、`existing_protections[]`、商品规格/地区和评估期间；未知项明确标记 | 库存记录、自然对冲、价格转嫁条件、数量不确定性、企业运营限制；这些是原始资料，不是净敞口结论 |
| `business_legs[]` | 业务腿 ID、采购/销售、数量与单位、价格指数及公式、定盘/交收/付款日程、币种、字段来源 | 可变数量边界、阶梯价、均价权重、质量/运费/税费调整、小时/日/峰谷交付形状、未履约量 |
| `existing_protections[]` | `term_id`、方向、剩余数量、`covered_leg_ids[]` 与 `coverage_rule`；整组覆盖时腿 ID 可为空，但规则须注明，未知则阻断净额抵扣 | 已付权利金、保证金/担保、部分行权、触障、累计状态、库存抵销 |
| `enterprise_constraints` | 商品损益目标口径、管理期限、允许/禁止的工具、权利金与保证金/流动性限额的值或 `UNKNOWN` | 交易对手/授信、再平衡频率、实物交割和仓储能力、内部审批限制 |

业务腿保留原始组成项，不只给净数量。RiskCase 如果没有企业过去各期敞口、合同及已执行对冲记录，应标记 `HISTORICAL_COMPANY_PNL_UNAVAILABLE`；此时不得把当前敞口套历史行情的结果称为企业实际历史业绩。

Derivative 输出 `exposure_assessments[]`，每个 `exposure_input_id` 一条，说明 `DETERMINED`、`INPUT_GAP` 或 `DIRECTION_CONFLICT` 及所关联的核定敞口 ID。核定的 `exposures[]` 逐条保留 `exposure_input_ids[]`、风险路径、商品、方向、数量与期限口径及字段来源；拆分和合并都要留下映射。无法核定时可没有 `exposure_id`，`data_gaps[]`/`DataSupplementRequest` 用 `exposure_input_id` 和 `risk_path_id` 指回上游资料。

## 候选产品与存续状态

`terms_catalog[]` 中每个 `term_id` 对应一个明确版本的场内合约或场外确认书，包含 `product_family`、`feature_ids[]`、`underlying_refs[]`、名义量日程、收益和结算条款、观察与行权规则、权利金/费用、异常价格与中断处理、当前有效期、来源及许可。多腿组合逐腿列出 `term_id`，另记录腿间依赖和能否同时成交。

点名结构的条件字段：未来启动型须有 `start_date`、`strike_fixing_rule`、参考定盘源与中断替代；阶梯式须有逐级阈值、升降/锁定规则、已达级别和支付顺序；商品鲨鱼鳍须有完整分段收益、参与率、上/下限、障碍/终止及触发后支付。跨式、宽跨式、条式、带式、蝶式价差、牛市/熊市价差须逐腿给出类型、买卖、比例、执行价、到期与结算，不能仅传一个组合名称。具体逐产品门槛见[产品准备矩阵](commodity-product-readiness-matrix.md)。

`contracting_contexts[]` 按交易场所和候选交易对手分别给出 `context_id`；每条 `terms_catalog[]` 以 `contracting_context_ref` 指向适用记录。记录企业签约实体、候选交易对手及其状态、场内规则/场外主协议与确认书模板及版本、适用法律与争议条款、合同语言、生效/终止与通知规则、结算账户及付款/实物交割安排、税费、担保和提前终止、授权签署与内部审批。每项均保留来源、适用范围和缺口；没有必要条款时 Derivative 返回 `CONTRACT_INCOMPLETE`，不以默认条款补齐。

适用时附 `seasoned_state`：已定盘值、已行权/部分行权、障碍触发时间、已累计数量或目标值、剩余权利、已结算/待结算现金流，以及摆动/储运结构的库存和已使用权利。场内产品还需行权截止时刻、自动行权门槛、行权后生成的头寸、保证金与交割规则；场外产品需担保和净额结算条款。具体条件字段按[产品准备矩阵](commodity-product-readiness-matrix.md)逐项提供。

## 当前市场与历史数据

| 对象 | 必需字段组 | 条件字段组 |
| --- | --- | --- |
| `market_snapshots[]` | 快照 ID、时点、数据提供者、每个报价的商品/指数/合约月份、交割期、买卖方向和数量、价格/单位/币种、报价口径、来源/许可 | 期权执行价与到期维度、隐含波动率口径、贴现/融资/汇率曲线、跨标的相关性、场外信用和担保输入 |
| `history_sets[]` | 数据集 ID、逐条观察与当时可得时间、商品/合约 ID、数值/单位、缺失与修订标记、来源/许可 | 当时期权报价/波动率、基差、资金成本、流动性、历史合约规则、换月/退市、企业过去的真实业务与对冲记录 |
| `stress_boundaries[]` | `risk_factor`、`scenario_kind`、`boundary_or_event`、`applicable_period`、`joint_move_rule`，各字段附来源；区分真实历史窗口与企业指定压力边界 | 价格与波动率/基差/流动性/保证金的联动条件 |

v2 Schema 要求每条 `history_sets[].observations[]` 区分 `observed_at` 与 `available_at`，并记录 `ORIGINAL`、`REVISED` 或 `MISSING`，供回测阻断未来信息。每条市场报价须给出价格/波动率值、单位、币种、交割期、买卖方向、数量、报价口径、交易场所和市场状态，缺项显式标为 `UNKNOWN` 或 `NOT_APPLICABLE`。

期货连续合成序列不得代替逐合约可交易历史。没有可执行权利金或场外报价时，市场标记与可成交价格必须区分；Derivative 可判断研究估值可否进行，但不得由研究估值推出可执行交易成本。

## 缺口与补交

`data_gaps[]` 对每项缺口提供 `field_path`、已核定时的 `exposure_id`，或核定前的 `exposure_input_id`/`risk_path_id`，以及受影响的 `term_id`/`feature_id`、缺失原因、阻断的计算和已查询来源。Derivative 的 `DataSupplementRequest` 回传相同定位，并追加期望单位/期限、用途许可要求和旧包版本/hash；RiskCase 的新包保留变更清单及引用，集成层生成新代次并使旧计算失效。

每个产品分支的输入判定使用 `AVAILABLE`、`UNKNOWN`、`NOT_APPLICABLE`。`AVAILABLE` 只说明数据存在且引用可解析，不代表条款适用、模型通过或企业结论可发布。
