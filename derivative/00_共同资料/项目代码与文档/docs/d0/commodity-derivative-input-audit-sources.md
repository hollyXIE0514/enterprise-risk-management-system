# RiskCase → Derivative 商品衍生品输入审计（一手资料）

> 2026-11-07。对照已批准的[设计](../superpowers/specs/2026-11-06-commodity-derivative-agent-design.md)与当日初版[交接清单](../team/2026-11-07-RiskCase交付Derivative输入清单.md)。本审计只判断**要求是否写到可实施的字段粒度**，不表示 RiskCase 已交付真实数据，也不要求所有商品使用同一字段。以下均按适用产品或条款触发；不适用须显式标记。表中发现的缺口已在同日交接清单修订中补入；保留此表作为一手来源和差异记录。

## 结论

交接清单已覆盖敞口、产品条款、市场曲线、历史数据、许可与版本等主干，足以作为首包框架；尚不足以仅据此验收设计中全部场内及场外结构。若只填表中概括性字段，以下信息仍可能缺失，进而无法确定现金流、持仓状态、资金峰值或路径收益。应把它们加入版本化产品特征矩阵的条件字段与正反样例，而非要求 RiskCase 为无关产品采集全部数据。

| 条件输入类别 | 清单当前覆盖与需补的明确字段 | 一手依据 |
| --- | --- | --- |
| 定盘、换算与异常处理 | 清单已有“价格公式、定盘指数、观察日、日历、中断处理”，但未逐项规定**价格发布源及具体代码/版本、每个计算期的定盘日生成规则、加权或等权算法、多个指数的共同定盘日规则、缺失或迟发价格的替代顺序、金额舍入、量纲换算系数、跨币种定盘汇率的来源/时间/算法**。这些字段决定互换、均价期权、篮子与基差结构的实际现金流。 | [FpML 商品期权结构](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/confirmation/schemaDocumentation/schemas/fpml-com-5-13_xsd/elements/commodityOption.html)、[浮动腿计算](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/recordkeeping/schemaDocumentation/schemas/fpml-com-5-13_xsd/complexTypes/FloatingLegCalculation.html)、[共同定盘及中断/舍入](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/recordkeeping/schemaDocumentation/schemas/fpml-com-5-13_xsd/groups/CommodityContent.model.html)、[ISDA 商品定义范围](https://www.isda.org/book/2005-isda-commodity-definitions-users-guide/) |
| 存续交易的路径状态 | 清单要求已有保护的“持仓、剩余期限、已付权利金”，但未明确**截至 `as_of` 的历史已定盘价、已行权/部分行权量、障碍是否已触及及触及时点、逐期已累购/累沽数量、目标赎回累计额、已结算与未结算现金流、剩余可行权权利及名义量**。若结构已开始运行，仅剩余期限不足以复算现值与极端义务。 | [FpML 商品期权的数量日程、均价及障碍字段](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/confirmation/schemaDocumentation/schemas/fpml-com-5-13_xsd/elements/commodityOption.html)、[美式期权多次/部分行权](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/recordkeeping/schemaDocumentation/schemas/fpml-com-5-13_xsd/complexTypes/CommodityAmericanExercise.html) |
| 行权及实物交割操作 | 场内栏已有“行权方式、最后交易日、交割或现金结算”，但还需按合约明确**行权截止时刻及时区、自动行权门槛、行权生成的期货/现货头寸、通知日、交割地点与可交品级、企业是否具备收付货/仓储/运输能力及对应费用**。否则场内期权与实物期货的退出/交割风险会被低估。 | [ICE Brent 美式期权合约说明](https://www.ice.com/api/productguide/spec/218/pdf)、[ICE Brent 欧式现金结算期权说明](https://www.ice.com/api/productguide/spec/11524787/pdf)、[NYMEX WTI 实物交割规则第 200 章](https://www.cmegroup.com/rulebook/NYMEX/2/200.pdf) |
| 数量弹性与储运约束 | 场外栏已列“累计量/倍数义务、目标赎回、数量弹性”，但摆动量/储运可选权还需**逐日及全期最小/最大提取量、提名与修改截止时点、未提/超提罚则、可行权次数、期初库存、库存上下限、注入/提取速率及效率损耗、转换/储存/运输成本、期末库存或交付义务**。每类结构只取其实际适用项。 | [Jaillet、Ronn、Tompaidis 原论文：摆动权的日度及周期数量限制](https://pubsonline.informs.org/doi/pdf/10.1287/mnsc.1040.0240)、[Carmona、Ludkovski 原论文：储存容量、库存、注入/提取及成本](https://carmona.princeton.edu/sites/g/files/toruqf5466/files/documents/storageQF.pdf) |
| 保证金、担保和资金路径 | 清单已有保证金、担保、融资成本与资金占用能力，但需区分**期货/期权权利金支付方式、初始与维持保证金规则、逐日/日内变动保证金及追加时点、可用抵押品与折扣、账户层净额/抵销、场外担保阈值/最低转让额/独立金额、资金费率和币种**。研究估值与企业流动性压力必须分别计算。 | [ICE Brent 欧式期权权利金与逐日盯市条款](https://www.ice.com/api/productguide/spec/11524787/pdf)、[ICE Clear Europe 风险与日内追缴说明](https://www.ice.com/clear-europe/risk-management)、[ISDA 担保术语](https://www.isda.org/?p=6823) |
| 市场校准与历史回放口径 | 清单已要求曲线、期权报价/波动率、相关性与时间对齐历史；还需对每个报价明确**所对应的期货月份/远期交收期、期权标的及溢价/期货式结算惯例、波动率报价口径和价格单位、报价可得时间、历史定盘及修订的当时版本、历史合约与规则版本**。多标的结构须有共同观察时点与各腿缺值处理。此处是对已有要求的细化，而非新增独立数据组。 | [ICE Brent 期货合约与交收规则](https://www.ice.com/products/219)、[ICE Brent 美式与欧式期权差异](https://www.ice.com/api/productguide/spec/218/pdf)、[FpML 共同定盘规则](https://www.fpml.org/spec/fpml-5-13-2-wd-2/html/confirmation/schemaDocumentation/schemas/fpml-com-5-13_xsd/groups/CommodityContent.model/commonPricing.html) |

**验收落点：**每个候选产品/腿应能以同一冻结版本的条款、历史状态、市场快照和企业运营约束逐期生成现金流与资金需求；任何关键条件字段为 `UNKNOWN` 时，标明受阻计算并发 `DataSupplementRequest`。对累计、障碍、摆动及储运结构，至少各有一份“条款完整但状态缺失/运营约束缺失”的停估反例。FpML 仅证明这些经济维度需要明确表示，不意味着 FpML 已为所有定制场外结构提供完整标准化编码；具体成交条款仍以该笔确认书为准。
