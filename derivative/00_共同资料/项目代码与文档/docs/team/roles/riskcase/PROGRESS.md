# RiskCase 交接进展快照

快照日期：2026-11-05。本文只提炼本角色的现状；完整历史以 [项目进度](../../../d0/progress.md) 和 [总体方案](../../../superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md) 为准。基线提交以交接包 MANIFEST.json 为准。

## 已有能力

- 已有企业名称创建任务、主体候选和确认机制。当前目录只覆盖湖南裕能的唯一候选；合成双候选可进入身份歧义状态。来源：[项目进度：D1 工程验收收口](../../../d0/progress.md#2026-10-31-d1-工程验收收口)。
- 已有用户商品风险路径输入、四环节结构检查、待核 RiskCase 候选和本机复核意见。用户记录仍是未独立核实；本机复核身份没有认证。来源：[D2 用户资料入口](../../../d0/progress.md#2026-10-31-d2-用户资料入口)、[D2 RiskCase 候选与本机复核](../../../d0/progress.md#2026-11-02-d2-riskcase-候选与本机复核)。
- 已有官方公告的人工定位线索和当前代次审计摘要。线索没有被自动抓取或保存为已核实证据，四项用途权限仍为未知。来源：[D2 来源线索与当前代次审计](../../../d0/progress.md#2026-11-02-d2-来源线索与当前代次审计)、[来源矩阵](../../../d0/source-matrix.md)。
- 已有风险路径结构门槛和 JSON Schema 局部约束测试；合成样例不能证明真实企业资料可用。来源：[RiskCase 前置门槛](../../../d0/progress.md#riskcase-前置门槛衍生品工作之前)、[D0 风险路径契约结构校验](../../../d0/progress.md#2026-11-02-d0-风险路径契约结构校验)。

## 尚未完成

- 正式来源适配器、来源与证据对象、真实资料的用途许可闭环、可信业务复核、正式 CaseAnalysisBundle 均未形成。
- 旧 MVP 的演示字段存在来源混杂，不能直接转成公开事实或企业敞口。来源：[正式来源与旧种子核查](../../../d0/progress.md#2026-10-31-正式来源与旧种子核查)、[旧 MVP 核查](../../../d0/legacy-mvp-fixture-audit.md)。
- 湖南裕能公告可人工定位具体碳酸锂采购关联，但不能从公开材料推出未来净采购量、合同定价或已发生净损失。来源：[公告来源核对](../../../d0/hunan-yuneng-official-source-review.md)。

## 接手入口

先看 [RiskCase 任务书](README.md)、[契约](../../../d0/contracts.md)、[金标准样例](../../../d0/gold-standard-cases.md)；代码从 backend/app/source_leads.py、source_rights.py、riskcase_gate.py、riskcase_candidate.py、user_risk_evidence.py 阅读。不要把演示路径组件当正式企业证据。
