# MongoDB 集合接口约定（M1 修订稿，待 RiskCase 负责人确认）

日期：2026-11-07。本文是 D（基座集成）按任务书第二步提出的资料库接口约定底稿；RiskCase（A）负责实现资料库，实现前须与 D 逐项确认。原则：**MongoDB 是持久真相，Redis 只负责投递**；第二家企业接入不得改变任务结构。

## 现有集合（已在 `mongo_repository.py` 中使用，不再改名）

| 集合 | 唯一索引 / 关键索引 | 说明 |
| --- | --- | --- |
| `runs` | `task_id` 唯一；`idempotency_key` 唯一 | 任务当前状态、当前代次、输入版本与哈希、租约与租约令牌 |
| `events` | `(task_id, generation_id)` 查询 | 状态与审计事件流，只追加 |
| `outbox` | `(delivered, task_id)` | 投递意图；投递成功后标记，崩溃由 relay 补投 |
| `source_checkpoints` | `(task_id, generation_id)` 查询 | 来源阶段检查点（含演示快照文件引用与哈希） |
| `riskcase_gates` | `(task_id, generation_id)` 查询 | 结构门槛结果 |
| `riskcase_local_reviews` | `(task_id, generation_id, input_version)` | 本机复核意见 |
| `user_risk_evidence` | `(task_id, generation_id)` 查询 | 用户四环节资料（`USER_PROVIDED`，未独立核实） |

## 新增集合（三包接入后使用；字段以冻结 Schema 为准）

| 集合 | 唯一索引 | 查询入口 | 说明 |
| --- | --- | --- | --- |
| `case_analysis_bundles` | `(task_id, generation_id)` 唯一；`bundle_id` 唯一 | `(task_id, generation_id)` 只读当前代次 | RiskCase 输出（SUCCESS 或非 SUCCESS），一代次一份，写入后不可变 |
| `derivatives_bundles` | 同上；另存 `case_bundle_id` 索引 | 同上 | Derivative 输出；`case_bundle_id` 必须指向同代次 SUCCESS 包 |
| `deriv_report_results` | `(task_id, generation_id)` 唯一 | 同上；另存 `report_status` | 报告版本；对外 `/report` 只发布当前代次 `REPORT_READY` |
| `sources` | `(source_id, version)` 唯一 | `company_id`、`source_id` | A 的来源台账；新版本插入新文档，不覆盖旧版 |
| `evidence` | `(evidence_id)` 唯一；`source_id` 索引 | `(company_id)`、`(source_id)` | 证据记录；引用片段仅限许可允许的用途 |
| `model_runs` | `(model_run_id)` 唯一 | `(task_id, generation_id)` | ModelRun 单独存放以便审计回查；包内只存引用 ID |

## 跨集合写入规则（与现有 D1 机制一致）

1. 阶段提交（包或缺口 → 任务状态 → 审计事件 → 投递意图）在同一 MongoDB 事务内完成；提交前检查当前代次、输入哈希与租约令牌，沿用 `mongo_repository.py` 现有条件更新模式。
2. 同一代次的包写入是**一次性的**：唯一索引保证重复消息、重复投递不会产生第二份结果；重试只能针对新代次。
3. 旧 worker 回写：条件更新匹配 `generation_id + input_hash + lease_token`，不匹配即失败并只记过期审计事件。
4. 审计事件不保存用户陈述原文、异常原文或未获准的公告正文。

## 对 A（RiskCase 资料库）的接入要求

- **可重建**：按 A 提供的导入说明，从空数据库重建至少一家试点企业的 `sources`/`evidence`，不需要改动任务结构或本约定之外的字段。
- **可重复导入**：同一来源同一版本重复导入是幂等的（唯一索引兜底），不得产生第二份来源或证据。
- **主体隔离**：所有查询入口带 `company_id`；错主体资料在查询层就不可达，而不是靠 worker 事后过滤。
- **来源版本化**：来源更新产生新 `version`；worker 只读取与当前代次 `as_of` 兼容的版本，读取时记录所用版本进检查点。
- **权限字段**：四项用途权限（自动获取、留存、模型传输、报告导出）逐项落库；`UNKNOWN` 不推断为允许，接口返回时原样保留，不默认放行。

## 待确认项（须 A 明确答复后关闭）

1. `sources.source_id` 的命名规则（A 提议，D 确认唯一性校验）。
2. 试点企业资料导入脚本的位置与幂等键。
3. Evidence 引用片段的截取与留存边界（哪些用途获准后才能入库）。
4. `as_of` 与来源版本兼容性的判定函数由 A 提供，D 复核后接入 worker。
