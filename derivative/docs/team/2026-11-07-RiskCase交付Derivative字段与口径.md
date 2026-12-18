# RiskCase 交付 Derivative：字段与口径要求

> 2026-11-08 职责修订草案，待 RiskCase 与基座负责人评审。与[数据清单](2026-11-07-RiskCase交付Derivative输入清单.md)配套。按企业、风险路径下的原始资料组、产品、行情分别填报；Derivative 自行核定净敞口。下面是交付字段名与取值口径；机器结构见开发用的 [v2 Schema 草案](../d0/agent-bundles.v2.schema.json)。尚无真实数据时不填模拟值。

## 1. 全包标识

| 字段 | 口径 |
| --- | --- |
| `kind` | 固定为 `DerivativeInputBundle`。 |
| `schema_version` | 当前草案为 `2.0`。 |
| `bundle_id`、`case_bundle_id` | 本包稳定 ID；所关联 RiskCase 风险分析包的稳定 ID。 |
| `task_id`、`company_id` | 与 RiskCase 风险分析包一致，指向同一任务和法律主体。 |
| `as_of` | 本包状态截止时刻；带时区，例如北京时间偏移 `+08:00`。 |
| `generation_id`、`input_version`、`input_hash` | 冻结代次、递增版本、内容哈希；任何补交都产生新代次与新哈希。 |
| `producer_node`、`reference_ids[]` | 固定 `RISKCASE`；本包用到的来源、证据、条款和行情引用 ID。 |

## 2. 每个数据字段的共同格式

企业、合约、报价和历史数值都按下表保留原始值及来源。未知项保留字段名，`value=null`。

| 字段 | 口径 |
| --- | --- |
| `value`、`value_type` | 原始值及类型：`NUMBER`、`STRING`、`BOOLEAN`、`DATE`、`DATETIME`、`OBJECT` 或 `ARRAY`。数量、价格、日期、公式变量不得只写在说明段落。 |
| `unit`、`currency` | 原始计量单位和币种；不适用填 `null`。价格需同时说明分子/分母单位，如 `CNY/tonne`。保留原始负价格。 |
| `observed_at`、`valid_from`、`valid_to` | 观察、适用起止时刻；时间戳带时区。未知时明确 `null`。 |
| `source_ref`、`permission_ref` | 指向本包内的来源记录 ID 和权限记录 ID；已知值不可缺。 |
| `verification_method`、`verification_status` | 核验方式；状态为 `PENDING`、`CHECKED`、`FAILED` 或 `NOT_APPLICABLE`。 |
| `field_status` | `PUBLIC_CORROBORATED`、`USER_PROVIDED_UNCORROBORATED`、`UNKNOWN`、`NOT_APPLICABLE`。后两者的 `value` 必须为 `null`。 |

不要把模型估值、指示报价写成可成交报价；不要以行业平均数填补企业数值。

## 3. 企业与原始敞口资料

| 对象 | 字段及口径 |
| --- | --- |
| RiskCase 风险分析包 | `company_id`、法律名称、身份核验状态、`risk_paths[]`；每条风险路径有 `risk_path_id`、商品、业务关联、风险方向、传导和影响及证据。 |
| `exposure_inputs[]` | 每组给稳定 `exposure_input_id`、`risk_path_id`、`commodity_id`、原始 `business_legs[]`、`existing_protections[]`；`fields` 含 `commodity_specification`、`region`、`evaluation_period`、`quantity_uncertainty`、`natural_hedge`、`risk_transmission`、`inventory_records`、`price_pass_through_rule`。没有业务腿时数组留空并列缺口，不填造 `exposure_id` 或净数量。 |
| `business_legs[]` | `leg_id`、`side`（`PURCHASE`/`SALE`）；`fields` 含 `quantity_schedule`、`price_formula`、`fixing_schedule`、`delivery_schedule`、`payment_schedule`、`commodity_specification`、`currency`、`fixed_price_portion`、`price_pass_through_rule`、`execution_status`、`basis_adjustment`。未知项填 `UNKNOWN`；数量单位由字段 `unit` 给出；品质、运费、税费、小时或峰谷交付另列字段。 |
| `existing_protections[]` | 每项合同或衍生品保护给 `term_id`、`position_side`（`LONG`/`SHORT`）、`remaining_quantity`、`covered_leg_ids[]` 和 `coverage_rule`；覆盖整个资料组时腿 ID 可为空，但覆盖规则必须明确或标未知。完整条款放入 `terms_catalog[]`。库存与自然对冲另记在 `exposure_inputs[].fields`，不能重复计入。 |
| `enterprise_constraints` | `risk_objective`、`management_horizon`、`allowed_and_prohibited_products`、`premium_budget`、`margin_and_liquidity_limit`、`counterparty_limit`、`operational_limit`、`approval_rule`；每项给值或 `UNKNOWN`。 |

**损益口径**须明确采购成本、销售收入、毛利或现金流；记录库存、税费、价格转嫁、汇率定盘及单位换算方法。企业过去实际损益需要过去各期真实敞口和已执行对冲；缺少则标记未取得。

## 4. 产品条款与合约资料

| 对象 | 字段及口径 |
| --- | --- |
| `terms_catalog[]` | 每个候选产品或产品腿单独给 `term_id`、`term_version`、`product_code`、`venue_type`（`EXCHANGE`/`OTC`）、`contracting_context_ref`、`underlying_refs[]`、`feature_ids[]`、`source_ref`、`permission_ref`。多腿组合另给一条组合整体 `Term`，其 `product_code` 为 `STRADDLE` 等组合代码，记录比例与整体收益；每个待定价的普通期权腿另给 `VANILLA_OPTION` 条款，不能只交组合名称。 |
| `terms_catalog[].fields` | 含 `notional_schedule`、`underlying_index`、`fixing_rule`、`observation_schedule`、`payoff_definition`、`exercise_rule`、`settlement_rule`、`payment_schedule`、`delivery_rule`、`premium_and_fees`、`margin_or_collateral_rule`、`disruption_rule`。标的指数另写发布机构和代码；不适用的字段用 `NOT_APPLICABLE`。 |
| `terms_catalog[].events[]` | 逐事件 `event_id`、`event_type`、`sequence`（从 1 开始、同一条款内唯一的合同执行顺序）、`depends_on_event_ids[]`、`schedule_ref`、`rule_ref`。两个 `*_ref` 必须指向本条款 `fields` 中有来源的字段；同日先后、障碍与数量变更的优先级要按合同给出，不能由 Derivative 猜测。定盘、障碍检查、未来执行价确定、阶梯触发、行权、支付、交割和终止分别列明。 |
| `terms_catalog[].seasoned_state` | 已生效时的已定盘、已触障/触障时点、已行权、已累计量或目标、已锁定收益、已结算与剩余权利；新合约可不填。 |
| `contracting_contexts[]` | 按交易场所和候选交易对手分别给 `context_id`、`venue_type`、`counterparty_id`；`fields` 含 `signing_entity`、`counterparty`、`venue_or_master_agreement`、`confirmation_template`、`governing_law`、`dispute_resolution`、`contract_language`、`effective_and_termination`、`notice_rule`、`settlement_account`、`delivery_arrangement`、`tax_and_fees`、`collateral_rule`、`early_termination`、`signing_authority`、`internal_approval`。 |

`product_code` 使用下列代码；同一合约叠加多种结构时，追加字段取并集。

为使模型适用性检查可执行，`exercise_rule.value` 须用结构化对象明确 `style`（`EUROPEAN`、`AMERICAN`、`BERMUDAN`；无行权的线性工具用有来源的 `NOT_APPLICABLE`），`underlying_index.value` 须用结构化对象明确 `underlying_kind`（`SPOT`、`FUTURE`、`FORWARD`、`INDEX` 等实际类别）。`events[].schedule_ref` 与 `rule_ref` 指向的字段须保留可解析的日程及规则结构、来源和核验状态；只有自然语言描述时要标明缺口，不能由 Derivative 猜测执行顺序或收益公式。

| 产品及 `product_code` | 须补充的条款/状态字段 |
| --- | --- |
| 期货/远期/商品互换/基差互换 `COMMODITY_LINEAR` | `price_index`、`fixing_schedule`、`delivery_schedule`、`payment_schedule`、`margin_or_collateral_rule`：逐期价格、数量、结算/交割及担保。 |
| 欧式/美式/百慕大式及互换期权 `VANILLA_OPTION` | `option_type`、`strike`、`expiry`、`exercise_schedule`、`underlying_on_exercise`：看涨/看跌、可行权窗口及行权后头寸。 |
| 障碍期权 `BARRIER_OPTION` | `barrier_levels`、`monitoring_schedule`、`monitoring_price_source`、`boundary_equality_rule`、`rebate_and_payment_rule`：敲入/敲出、单/双障碍、监测方式、返利；另给既往触障状态。 |
| 亚式期权 `ASIAN_OPTION` | `averaging_schedule`、`fixing_weights`、`averaging_kind`、`missing_fixing_rule`：定盘日、权重、固定/浮动执行价；另给已发生定盘。 |
| 回望期权 `LOOKBACK_OPTION` | `extremum_type`、`observation_schedule`、`observation_price_source`、`payoff_extremum_rule`：最高/最低价定义；另给已观察极值。 |
| 未来启动型期权 `FORWARD_START_OPTION` | `start_date`、`strike_fixing_rule`、`strike_reference_source`、`post_start_exercise_rule`：启动与未来执行价确定；启动后另给已定执行价。 |
| 阶梯式期权 `LADDER_OPTION` | `ladder_levels`、`ladder_transition_rule`、`locked_payoff_rule`、`observation_schedule`、`termination_rule`：级别变化、锁定收益及支付顺序；另给已达级别。把每个状态的收益曲线、状态转移的事件顺序/观察点/比较符/阈值/前后状态、曲线两端的外推规则逐项列出；触发即付另给支付时点。 |
| 鲨鱼鳍期权 `SHARK_FIN_OPTION` | `participation_rate`、`payoff_segments`、`payoff_floor_and_cap`、`barrier_or_termination_rule`、`triggered_payment_rule`、`monitoring_schedule`：完整分段收益；另给已触发状态。每段收益给价格节点与收益值、左右外推规则；逐事件给阈值触发和状态转移，触发后若提前支付，须给支付时点与金额规则。 |
| 跨式 `STRADDLE` | `leg_terms`、`leg_sides`、`leg_ratios`、`common_strike`、`common_expiry`：每腿看涨/看跌、买卖、数量比、结算及权利金。 |
| 宽跨式 `STRANGLE` | `leg_terms`、`leg_sides`、`leg_ratios`、`call_strike`、`put_strike`、`common_expiry`：每腿条款及不同执行价。 |
| 条式 `STRIP` | `leg_terms`、`leg_sides`、`leg_ratios`、`strikes`、`common_expiry`：逐腿看涨/看跌、实际数量比、结算及权利金。 |
| 带式 `STRAP` | `leg_terms`、`leg_sides`、`leg_ratios`、`strikes`、`common_expiry`：逐腿看涨/看跌、实际数量比、结算及权利金。 |
| 蝶式价差 `BUTTERFLY_SPREAD` | `leg_terms`、`leg_sides`、`leg_ratios`、`ordered_strikes`、`common_expiry`：每腿类型、比例、结算及权利金。 |
| 牛市价差 `BULL_SPREAD` | `leg_terms`、`leg_sides`、`leg_ratios`、`ordered_strikes`、`common_expiry`：每腿类型、比例、结算及权利金。 |
| 熊市价差 `BEAR_SPREAD` | `leg_terms`、`leg_sides`、`leg_ratios`、`ordered_strikes`、`common_expiry`：每腿类型、比例、结算及权利金。 |
| 其他单标的期权 `OTHER_SINGLE_UNDERLYING_OPTION` | `typed_payoff_events`、`observation_schedule`、`event_order`、`termination_rule`：数字、区间、重置、可选择、复合等的完整事件。 |
| 多标的/跨期期权 `MULTI_UNDERLYING_OPTION` | `all_underlying_refs`、`weights_or_spread_direction`、`synchronous_fixings`、`cross_currency_rule`：全部标的、权重和同步定盘。 |
| 累购/累沽、目标赎回 `QUANTITY_OR_TERMINATION_OPTION` | `periodic_quantity`、`quantity_multiplier`、`knockout_rule`、`target_rule`、`event_order`：逐期义务、终止及累计状态。 |
| 摆动/弹性交付/储运 `OPERATIONAL_OPTIONALITY` | `daily_and_total_volume_bounds`、`nomination_schedule`、`operational_constraints`、`terminal_obligation`、`penalty_rule`：库存、容量、速率、损耗、成本及期末义务。 |

## 5. 当前行情、历史和压力边界

| 对象 | 字段及口径 |
| --- | --- |
| `market_snapshots[]` | 每份 `market_snapshot_id`、`observed_at`、`quotes[]`；现货、指数、逐合约期货、远期、基差、期权、贴现、融资、汇率及可得的相关性资料按同一观察时点关联。 |
| `quotes[]` | `quote_id`、`commodity_id`、`quote_kind`（`OBSERVED_TRADE`、`EXECUTABLE_BID`、`EXECUTABLE_ASK`、`INDICATIVE`、`MODEL_MARK`）；`fields` 含 `price_or_volatility`、`quote_unit`、`quote_currency`、`delivery_period`、`bid_ask_side`、`quoted_quantity`、`quote_convention`、`trading_venue`、`market_state`。期权另列执行价、到期、标的合约月份和波动率口径。 |
| `history_sets[]` | 每份 `history_set_id`、`series_type`、来源与权限；逐合约而非仅连续合成价。所需序列包括价格、期权报价/波动率、基差、汇率、资金成本、流动性、保证金及可得的企业历史敞口。 |
| `history_sets[].observations[]` | `observation_id`、商品/合约引用、`observed_at`、`available_at`、`revision_status`（`ORIGINAL`/`REVISED`/`MISSING`）和值；保留当时可得时间和修订前版本。 |
| `stress_boundaries[]` | `risk_factor`、`scenario_kind`、`boundary_or_event`、`applicable_period`、`joint_move_rule`：风险因子、真实极端窗口或企业压力边界、上下界/事件、适用时段及联合变化；不适用的联动规则标 `NOT_APPLICABLE`。 |

场外信用或担保成本若要纳入报价，还需交易对手信用/授信、主协议与担保协议参数、担保币种、折扣和资金费率；无资料时明确缺口。

## 6. 来源、权限、缺口

| 对象 | 字段及口径 |
| --- | --- |
| `source_refs[]` | `source_record_id`、`source_id`、版本、原始链接/文件及页码或记录位置、发布时间、取得时间、许可引用；原文能否留存另按权限记录。 |
| `permission_records[]` | 每项给 `permission_id`；获取、留存、内部计算、模型传输、报告展示、导出分别记 `ALLOWED`、`DENIED`、`UNKNOWN` 或 `NOT_APPLICABLE`。 |
| `data_gaps[]` | 每个未取得项给 `field_path`、关联 `exposure_input_id`/`risk_path_id` 或 `term_id`、缺失原因、已查来源和后续可补渠道；核定前 `exposure_id=null`，未知值不填零。 |

先交一份完整版本；补交时更新 `generation_id`、`input_version`、`input_hash`，保留旧版与变更清单。网上没有公开的企业内部合同、敞口、预算和真实对冲记录，须标为未取得并说明需企业提供。

## 7. `OBJECT`、`ARRAY` 字段的内部格式补充（2026-11-17 草案）

上面列出的字段名仍然有效。为让 Derivative 按合同计算，以下字段的 `value` 不能只填一段文字；请按下表提供**源文件中能确定的组成项**。原文另放在来源记录中；不能确定的组成项标 `UNKNOWN` 并列入 `data_gaps[]`，不要猜测。每个组成项沿用外层字段的来源、权限和版本；若组成项来自另一来源，须给该组成项独立的 `source_ref`、`permission_ref` 和观察时点。

| 字段位置 | `value` 内部至少包含的键 | 口径 |
| --- | --- | --- |
| `business_legs[].fields.quantity_schedule`、`terms_catalog[].fields.notional_schedule` | `schedule_kind`、`rows[]`；每行 `period_start`、`period_end`、`quantity`、`unit`、`status` | 按实际合同期间列原始数量；可变数量另给 `minimum`、`maximum` 与决定规则。已执行和未执行分开，不直接填净敞口。 |
| `business_legs[].fields.price_formula`、`terms_catalog[].fields.payoff_definition` | `expression_kind`、`expression`、`result_unit`、`result_currency`、`rounding_rule` | `expression` 用下述受限运算节点表示价格或收益；每个指数/定盘/条款常量保留引用。无法逐项表达时标缺口。 |
| 所有 `*_schedule`、`*_rule` 条款字段 | `schedule_kind` 或 `rule_kind`；日期/时区、事件顺序或规则参数 | 给实际日期或合同规定的生成规则、节假日/缺价/中断处理。没有日期生成规则时不能只填“每月”等文字。 |
| `terms_catalog[].fields.underlying_index` | `underlying_kind`、`commodity_id`、`source_code`、`delivery_period`、`quote_unit`、`currency`、`timezone` | `underlying_kind` 至少区分 `SPOT`、`INDEX`、`FUTURE`、`FORWARD`；同名不同月份合约分别引用。 |
| `terms_catalog[].fields.exercise_rule` | `style`、`exercise_times[]` 或有来源的行权日生成规则、`deadline`、`exercise_quantity_rule`、`resulting_position_ref` | `style` 为 `EUROPEAN`、`AMERICAN`、`BERMUDAN`；未规定部分不得默认按欧式处理。无线性工具行权时用有来源的 `NOT_APPLICABLE`。 |
| `terms_catalog[].fields.observation_schedule`、`monitoring_schedule` | `monitoring_kind`、`times[]` 或有来源的时间生成规则、`price_source_ref`、`boundary_equality_rule` | `monitoring_kind` 区分 `DISCRETE`、`CONTINUOUS`；连续监测写明起止和停盘/中断规则。 |
| `barrier_levels`、`rebate_and_payment_rule`、`triggered_payment_rule` | 障碍方向/敲入敲出、各障碍水平及生效时间、返利金额规则、触发后付款时点 | 单/双障碍、固定/随时间变化及首次触发时支付/到期支付必须区分；不得只填“障碍期权”。 |
| `averaging_schedule`、`fixing_weights`、`missing_fixing_rule` | 每次定盘时点/权重、价格源、已发生定盘引用、缺价替代优先级 | 权重与定盘集合一一对应，明确算术/几何平均及固定/浮动执行价。 |
| `ladder_transition_rule`、`payoff_segments`、`barrier_or_termination_rule` | `states[]`、`transitions[]`、分段收益节点、比较符、同日事件优先级、付款时点 | 阶梯式和鲨鱼鳍按实际条款分别列状态、阈值、触发前后收益；不存在统一的产品名默认公式。 |
| 组合 `leg_terms`、`leg_sides`、`leg_ratios` | 每腿 `term_id`、`term_version`、`position_side`、有效数量比例、是否可同时成交 | 整体条款和每腿独立条款都提供；不得只给跨式/价差等名称。 |
| `market_snapshots[].quotes[].fields.quote_convention` | `instrument_ref`、`quote_basis`、`price_or_vol_kind`、`volatility_model`、`tenor_or_expiry`、`strike`（适用时）、`delivery_period`、`bid_ask_side` | 明确价格还是隐含波动率、正态还是对数正态波动率、买卖方向、合约月份和可执行/指示状态；负价格原样保留。 |
| `terms_catalog[].seasoned_state`、`exposure_inputs[].fields.inventory_records` | 每项状态的 `as_of`、已发生事件 ID、数量或定盘值、剩余权利义务、已付款/待付款引用 | 已定盘、触障、行权、累计、库存和结算状态分开；不把过去已付款再次计入未来损益。 |

`expression` 只允许明确的节点：`CONSTANT`（有单位的合同常量）、`FIELD_REF`、`FIXING_REF`、`MARKET_REF`、`ADD`、`SUBTRACT`、`MULTIPLY`、`DIVIDE`、`MIN`、`MAX`、`POSITIVE_PART`、`COMPARE`、`IF`、`WEIGHTED_AVERAGE`、`GEOMETRIC_AVERAGE`、`RUNNING_EXTREMUM`、`CUMULATIVE`。每个节点给 `op`、输入引用或子节点、输出单位和币种；比较节点给比较符与边界等号规则，任何除数为零的可能性须注明合同处理。事件引发的数量变化、提前终止和支付另列在 `events[]`，不要藏在一段公式文字或可执行代码中。未被这些节点准确覆盖的场外公式，连同原文列为待扩充规则和缺口，Derivative 停止该分支估值。

完整的机器可验收结构仍待首包和跨负责人评审后冻结。这个补充只说明交数据时应拆出哪些组成项，不要求 RiskCase 代替 Derivative 计算价格、Greeks、企业净敞口或选择方案。
