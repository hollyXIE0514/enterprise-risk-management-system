# Derivative 交接进展快照

快照日期：2026-11-05。完整历史以 [项目进度](../../../d0/progress.md) 和 [总体方案](../../../superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md) 为准。基线提交以交接包 MANIFEST.json 为准。

## 已有能力

- 已有风险路径门槛、用户资料入口和 RiskCase 候选，但真实商品风险结论仍未形成。来源：[RiskCase 前置门槛](../../../d0/progress.md#riskcase-前置门槛衍生品工作之前)、[D2 候选](../../../d0/progress.md#2026-11-02-d2-riskcase-候选与本机复核)。
- D0 契约草案规定敞口逐字段来源、产品分支状态和 ModelRun 冻结信息；这些目前是设计与 Schema，不是已运行的衍生品模块。来源：[契约草案](../../../d0/contracts.md)、[Schema](../../../d0/agent-bundles.v1.schema.json)。
- 已有公开数据、Tushare 120 积分、牧原试点和湖南裕能公告的可行性评估。评估不是行情授权，也不是可计算的企业净敞口。来源：[公开数据评估](../../../d0/public-data-feasibility.md)、[Tushare 核查](../../../d0/tushare-feasibility.md)、[牧原评估](../../../d0/muyuan-derivatives-feasibility.md)。

## 尚未完成

- 产品专属敞口、当前有效交易所条款、获准且匹配时点的行情与波动率、独立模型基准、期货现金流、期权估值和回测均未实现或未关闭。
- 模拟 2000 吨/月属于 DEMO_ASSUMPTION / UNKNOWN，不可当成真实企业头寸。来源：[模拟路径组件拆分](../../../d0/progress.md#2026-11-02-模拟路径组件拆分)。
- 衍生品设计和计算由项目负责人高度参与确定；数据缺失时交付停估原因与缺口，而不是企业适用估值。来源：[总体方案第 6 节](../../../superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md#6-计算与产品扩展)。

## 接手入口

先看 [Derivative 任务书](README.md)、[金标准样例](../../../d0/gold-standard-cases.md)、[来源矩阵](../../../d0/source-matrix.md)。与 RiskCase 和 DerivReport 共同冻结商品、方向、单位、期间、包 ID 及引用规则。
