# D4 端到端集成验收矩阵

日期：2026-11-08。对照[金标准样例](gold-standard-cases.md)逐例记录输入、预期、实际与差异归属。执行方式分两层：

- **矩阵测试**：`backend/tests/test_e2e_matrix.py`（7 例，真实 MongoDB 副本集 + Redis，精确单消息归因）
- **真实跨进程演练**：独立进程 relay/worker（`app.cli --once`）+ HTTP API，独立 stream 隔离

本轮测试计数：全量后端 174 项通过（167 + 新增 7 项矩阵测试）。

## 矩阵

| 样例 | 输入 | 金标准预期 | 实际结果 | 证据 | 差异/归属 |
| --- | --- | --- | --- | --- | --- |
| R1 仅行业关联 | 湖南裕能 live 任务，无来源、无用户资料 | `NEED_MORE_DATA / NOT_GENERATED`，不出企业路径 | 一致；缺口 `LIVE_SOURCE_UNAVAILABLE`；门槛 `eligible=false`；`/report` 409 `PROVIDE_AUTHORIZED_SOURCE` | `test_R1_*`；演练 1（真实 HTTP 跨进程） | 无 |
| R2 定性路径达标 | 合成定性链（风险路径四环节齐备，敞口数量 UNKNOWN） | 定性 `REPORT_READY`；传导/影响为带前提推断；无企业适用量化 | 一致；`QUALITATIVE_RESEARCH`；第 8 章 GAP 注明 UNKNOWN；主张映射无 MODEL_RUN 锚；`/model-runs` 409 | `test_R2_*` | 无 |
| Q1 停止补数后定性报告 | 同 R2 链路 | 定性报告 + 第 8—10 章逐项说明无法量化 | 链路行为一致（第 7—10 章为 GAP 或条件性说明）；**"结束补数"专用输入尚无入口** | `test_R2_*` | 输入入口待 D 随 D5 演示补充或由产品定义 |
| I1 身份歧义 | 合成双候选名称 | `IDENTITY_AMBIGUOUS / NOT_GENERATED`，只出候选 | 一致；**outbox 零投递意图**（研究不启动）；`/report` 409 `CONFIRM_LEGAL_ENTITY`；`/bundles` 409 | `test_I1_*` | 无 |
| S1 来源失败/许可未知 | stage 抛 `SourceUseDenied` | 可解释缺数，不假称已核验 | 一致；`NEED_MORE_DATA / SOURCE_USE_NOT_AUTHORIZED`；审计与报告接口同步 409 | `test_S1_*` | 真实来源适配器故障演练仍属后续（获准来源未关闭） |
| G1 代次竞争 | 报告就绪后更正输入 + 迟到旧代次消息 | 旧正文不可发布；旧提交被拒；审计只留当前代次 | 一致；`/report` 立即 409；旧代次 `submit_stage_bundle` 返回 False；旧包保留但不发布；迟到消息 `stale`；新代次事件齐全 | `test_G1_*`；演练 2（真实进程） | 无 |
| E1 用户敞口条件性 | 定量链中敞口字段 `USER_PROVIDED_UNCORROBORATED` | 逐字段注明用户来源；结论标"基于所提供敞口的条件性研究" | 一致；ModelRun limitations 含该标记；敞口字段状态逐字段可查 | `test_P1_*` | 无 |
| P1 期货量化、期权停估 | 定量链：期货 QUANTIFIED + 期权 VALUATION_SUSPENDED | 分支状态逐产品；停估给原因；报告定量级 | 一致；期权停估原因含"行权方式未核实/缺波动率"；期货 ModelRun `CHECKED` | `test_P1_*` | 无 |
| C2 核心主张无锚 | 契约失配（商品未被风险路径覆盖） | `VALIDATION_FAILED / REPORT_BLOCKED`，不可绕过 | 一致；`CONTRACT_MISMATCH`；违规规则落库；`/report` 409 `CORRECT_INPUT_AND_RETRY` | `test_C2_*`；D2 `test_contract_mismatch_*` | 无 |

## 真实跨进程演练记录（2026-11-08，risk_dev 库）

1. **演练 1（R1/S1）**：HTTP 创建 → 独立 relay 进程（投递 1）→ 独立 worker 进程（processed）→ API 查询 `NEED_MORE_DATA / LIVE_SOURCE_UNAVAILABLE / NOT_GENERATED`，`/report` 409。
2. **演练 2（G1）**：gen-1 到 NEED_MORE_DATA → HTTP 更正企业名产生 gen-2（input_version 2）→ 手工 XADD 迟到 gen-1 消息 → worker 拒绝 → relay 补投 gen-2 → worker 处理 → 事件 `[CREATED, RESEARCHING, NEED_MORE_DATA]` 全部属 gen-2，`/report` 409。
3. **演练 3（Redis 重启）**：任务投递后 `pkill redis-server`（连接拒绝）→ 重启无持久化实例（`XLEN=0`，消息确实丢失）→ 等待 31 秒越过防重复投递保护 → relay 从 MongoDB 补投 → worker 处理 → `NEED_MORE_DATA`，事件序列恰好一次。
   - **发现（非缺陷）**：relay 重投有"任务年龄 > 30 秒"保护，刚创建任务不重投；这是防双投的设计。演练初次执行因未等待而显示 CREATED，等待后通过。
   - **观察（如实记录）**：relay 会把所有待投递意图投进当前 stream，跨演练的历史任务消息会混入；单消息精确归因以矩阵测试为准，端态（状态/事件/409）以真实进程演练为准。

## 阻断项与归属（不能假装已验）

| 项 | 阻断原因 | 归属 | 下一步 |
| --- | --- | --- | --- |
| P2 期权模型失败重建、P3 全部量化分支失效重建 | 分支失效后的草稿阻断、派生主张废弃与全量重核属于报告生成逻辑，尚未实现 | B（DerivReport）+ D（状态转换已有：`BRANCH_INVALID/VALIDATION_FAILED` 枚举就绪） | B 交付报告重建后 D 增补矩阵测试 |
| 试点企业资料库重建 + Evidence 主体隔离查询 | RiskCase 资料库未交付；导入说明与幂等键未定 | A（RiskCase）；接口约定已在 [mongo-collections-draft](mongo-collections-draft.md) 待确认 | A 交付后 D 执行空库重建演练并补矩阵 |
| R3 直接证据全覆盖、O1 反证 | 需要真实获准来源与人工金标准标注 | A + 业务复核人 | 来源许可关闭后补 |
| A/B/C 对 M1 契约修订稿的逐项确认 | 三方未参与 | A/B/C | 确认会；修订稿见 contracts.md |

## 修复复测记录（本轮执行中）

| 发现 | 归属 | 修复 | 复测 |
| --- | --- | --- | --- |
| `/model-runs` 对"有衍生品包但无 ModelRun"返回 200，违反"无 ModelRun 不展示企业适用数值" | D（D3 实现） | 端点改为 409 `MODEL_RUNS_NOT_READY` 并附 data_gaps | `test_R2_*` 断言 409 通过 |
| G1 矩阵初版误假设旧代次消息仍在队列 | D（测试写法） | 改为手工重投旧代次消息验证 stale | `test_G1_*` 通过 |
| 演练初次未越过 relay 30 秒重投保护 | 演练脚本 | 等待 31 秒后补投成功 | 演练 3 通过 |

## 2026-11-08 职责调整的落实

依据《风险诊断到敞口分析：职责与任务调整》：

- **已实现并测**：RiskCase 与 Derivative 风险方向冲突在管道层被阻断（`test_direction_conflict_*`，`direction:mismatch` 规则落库可查）；输入更正后旧报告不可发布（G1）；敞口数量未知不得量化（R2/P1）。
- **修订提案（未合入 Schema，待四方确认）**：敞口锁价拆分、情景候选、宏观/产业上下文引用、方向冲突退回事件，见[契约修订清单](contract-amendment-proposal-2026-11-08.md)。锁价样例、宏观不相关反例、情景输入不完整反例待提案确认后补入矩阵。
- **任务书**：顶层 `00_先看我.md`（基座集成）已按该文件第 5 节修订第 2/3/5/6 步。



任务书 D4 通过标准"同一冻结输入可以从报告倒查到三个包及实际入库的来源/模型字段"：已在合成链路上达成（`test_R2_*`/`test_P1_*` 从 `/report` 正文 → `case_bundle_id/derivatives_bundle_id` → `/bundles` 三包 → ModelRun 字段逐级核对）。**真实企业资料入库与获准来源未关闭，合成链路不等于真实数据能力**——按 M3/M4 两层分别签收的原则，本矩阵只声明 M3（合成工程链路）层达成。
