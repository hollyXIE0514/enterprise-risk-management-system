# 基座集成交接进展快照

快照日期：2026-11-05。完整历史以 [项目进度](../../../d0/progress.md) 和 [总体方案](../../../superpowers/specs/2026-10-29-enterprise-risk-management-system-design.md) 为准。基线提交以交接包 MANIFEST.json 为准。

## 已有能力

- D1 本机工程验收范围覆盖 Vue、FastAPI、MongoDB 事务、Redis Streams、relay、独立 worker、租约、重领、输入代次和错误/缺数路径；当前没有正式报告发布链路。来源：[D1 工程验收收口](../../../d0/progress.md#2026-10-31-d1-工程验收收口)、[本机依赖说明](../../../../infra/README.md)。
- 用户可以创建/恢复任务、修正主体、输入四环节资料、查看 RiskCase 候选、本机复核、来源线索和当前代次审计。来源：[D2 用户资料入口](../../../d0/progress.md#2026-10-31-d2-用户资料入口)、[D2 来源线索与当前代次审计](../../../d0/progress.md#2026-11-02-d2-来源线索与当前代次审计)。
- 演示任务可以读取隔离的 12 章模拟预览，正式报告仍为 409；演示检查点有文件哈希与数据库引用检查。来源：[模拟定性报告预览](../../../d0/progress.md#2026-11-02-模拟定性报告预览)。

## 尚未完成

- 三个正式 Agent 包的持久化、调度和跨包一致性核验；正式报告版本、发布与旧版失效；模型运行 API；真实纵向端到端样例。
- 当前 Schema 尚缺稳定上游包 ID、章节和主张映射细节，以及非成功结果契约；这些须在并行开发前由四方确认。来源：[四人分工与交接清单](../../2026-11-05-四人分工与交接清单.md)、[Schema](../../../d0/agent-bundles.v1.schema.json)。
- 当前仓库在交接前有大量未跟踪项目文件且没有远程仓库；只分享旧 Git 提交会漏代码。来源：交接时的 Git 状态审计，以包内 MANIFEST.json 和基线提交为准。

## 接手入口

先看 [基座集成任务书](README.md)、[契约](../../../d0/contracts.md)、[验收对照](../../../d0/acceptance-traceability.md)；代码从 backend/app/worker.py、mongo_repository.py、main.py、frontend/src/App.vue 和 frontend/src/api/runs.ts 阅读。
