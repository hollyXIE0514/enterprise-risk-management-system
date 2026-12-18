# M1-FROZEN：契约冻结声明（含冻结裁定补遗）

> 发布：D｜基座集成，2026-12-06。
> 效力：本文件宣告 **M1 口径冻结达成**，并将《M1 契约冻结终裁书》之后的一切裁定、更正、豁免、范围收口**一并收录为冻结裁定补遗**——补遗与本声明同效力。此后任何口径变更走 `schema_version` 递增 + 提前一个迭代周期通知，不再有口径级往返。

## 一、冻结达成记录

| 方 | 签署效力 | 依据 |
| --- | --- | --- |
| A｜RiskCase | **正式签署，异议项"无"** | 12-06《M1 冻结确认与范围收口》：冻结三要素齐（回执无异议 / 契约测试复跑 修复版 39 项 OK + 冻结版 41 项 OK / 首包重出并通过 `check_chain` 与冻结版 Schema 全部机械校验）；声明"确认无剩余异议，冻结可以生效" |
| B｜DerivReport | **视为签署（D 豁免裁定）** | 12-05 技术回执：R-B1–B4 与全部附录确认，异议 X1 已裁定接受；签署栏实名补签经 D 于 12-06 裁定豁免 |
| C｜Derivative | **视为签署（D 豁免裁定）** | 12-05 七项确认回执 + 12-06 补丁交付（Schema 2.0.1 全部复验通过）；其交付说明中"以负责人签署为准"条款一并豁免（D 12-06 裁定，用户确认） |

72 小时异议窗口：B 的唯一异议 X1 已裁定、A 的八条异议已逐条裁定（其中 #2/#3/#5 送达问题经补送与哈希对账收口）、C 交付腿先期达成——**窗口内无未决异议，口径冻结生效**。

## 二、唯一角色映射表（终局，取代一切历史字母）

| 角色全名 | 字母 | 职责 |
| --- | --- | --- |
| RiskCase | A | 风险诊断 / 敞口与案例 |
| Derivative | B | 产品与合约 / 衍生品计算 |
| DerivReport | C | 综合论证与报告 |
| HedgeAccounting | D | 套期会计（下游消费，经基座 import） |
| 基座（统一管理层 / Orchestrator） | — | 编排、契约校验、验收、投递 |

> 终裁书与部分历史文件抬头的"B｜DerivReport、C｜Derivative"系**历史串味**（D 12-06 已认账第三次），一律按本表角色全名阅读。历史文件不改写原文（保真），以本表解释。

## 三、冻结裁定补遗（终裁书之后的全部裁定，一次收齐）

| # | 裁定 | 出处 |
| --- | --- | --- |
| B-1 | 异议 X1 接受：交接包 `report_evidence.content_sha256` 更名 `report_content_sha256`；`hashes.content_sha256` 保留（会计适配器零改动），校验步骤不变 | B 12-05 回执 §三；D 已认账"只核算法未核字段名" |
| B-2 | **`schema_version` 终裁**：包内信封字段 = Bundle Schema 版本，**M1 冻结值 `"1.0"`**（v1 Schema const 已锁）。"3.0" 为 DerivReport 数据清单文档版本，"2.0" 为旧材料引用与 v2 预留，均非包内取值；B 的 `V08_schema_version` 判据相应修正 | B 12-05 回执保留意见；D 核实 v1 const |
| B-3 | M2-a 增补照准：交接包补 `generation_source`、`handoff_purpose`（PRODUCTION/ADAPTER_CONFORMANCE/STRUCTURE_FIXTURE）字段 | B 12-05 回执 §5.1 |
| B-4 | `REJECTED` 细则照准：`OUT_OF_SCOPE` 类**不置 VOID**（入口即拒、本就无包）；`AUDIT_VIOLATION` 类置 VOID | B 12-05 回执 §5.2 |
| A-1 | 派活条款删除：宏观筛选、产业传导**不在 M1 范围**，RiskCase 仅提供 `context_refs` 引用与对应证据；后续派活须被派方书面确认 | A 12-06 异议 #6 |
| A-2 | A 的 #1/#4/#7/#8 判归**会计说明书缺陷**（`schema_version` 2.0、`as_of` 同日、SYNTHETIC 主键、`data_gaps` 可空均属实），非 M1 裁定问题；会计说明书已修订 v1.1 并复验（287 项测试） | A 12-06 异议；D 12-06 修订 |
| A-3 | 送达争议收口：D 认账"已送达"表述错误，补送包 + 哈希对账；相关时钟自实际送达起算 | A 12-06 异议 #2/#3/#5 |
| A-4 | **字段归属规则（冻结）**：业务字段（profile 清单、指标块、`red_line_status`、`adoption_class`、transferability 三栏、`data_gaps` 语义、`scenario_candidates` 字段语义）定义权/命名权/变更权归 **RiskCase**；平台信封与状态（bundle_id/task_id/generation_id/producer_node/outcome/gap_code 枚举、投递与租约）归 **基座**。凡写入冻结文本的归属表述须经该方书面确认；业务字段增删改名须 A 确认，平台字段须基座确认。业务字段命名基准 = A5 十四字段清单（品种中立）+ A2 指标块——冻结版 Schema 已照此落地，A 已核对无异议；字段映射表由 A 维护（随归一包交付） | A《字段归属与命名权声明》 |
| A-5 | **归属错记的更正之更正**：A 12-06 声称 `unreconciled_quantity`/`hedge_coverage_basis` 非其提出。**经核对其 2026-11-16 回复原文（第 88、89、167 行），两字段系 A 书面提出**（"未知部分单列 unreconciled_quantity"、"建议加 hedge_coverage_basis（OPEN_ONLY/TOTAL）"、摘要"提案 A 修改后同意：补…"）。**归属维持原判：两字段为提案 A 修订、提出方 = RiskCase**。原文引文存档，如 A 复核后仍有异议，按其单点更正机制再议 | A《字段归属与命名权声明》§二；RiskCase 11-16 回复 |
| D-1 | 补签豁免：B/C 实名补签要求经 D（基座集成负责人）12-06 裁定豁免，技术回执/交付即为签署效力 | 用户（D）确认 |

## 四、口径冻结内容（引用链）

- **契约正文**：`contracts.md`（含 2026-11-07 M1 修订 5 条 + **2026-12-06 冻结版修订 8 条**与全量 29 个规则 ID 清单）—— SHA-256 `ab5e1a5fcfc379f2…`
- **v1 Schema**：`agent-bundles.v1.schema.json`（`schema_version` const `"1.0"`；`report_type` 三值；`outcome` 五值；R-A1 结构落点；`content_hash`；逐腿校验）—— SHA-256 `395f1794f2d3dd30…`
- **终裁书**：`m1-freeze-final-ruling-2026-12-05.md` —— SHA-256 `cf7868ded7617f8d…`
- **Derivative v2 补丁**：`patches/2026-12-06/agent-bundles.v2.schema.json`（2.0.1）—— SHA-256 `17764b3c070457b2…`；词典 —— SHA-256 `f8a7c13e455b1c60…`
- **契约测试**：`test_bundle_contract.py` **41 项**（规则清单见 contracts.md）；全量后端 226 项通过（2026-12-06）
- 分歧 1–7 状态：1/3/5/6/7 冻结（本声明与终裁书）；2 关闭；4 挂账（v2 链排期，不阻塞）

## 五、交付腿记录（口径冻结 ≠ 宣称全部交付）

| 方 | 交付腿 | 状态 |
| --- | --- | --- |
| A | 契约测试复跑回执（39+41 双 OK）；**agent 完整包**（冻结 Schema 下四组件齐备：profile / risk_paths / case_records 含 adoption_class / transferability 三栏 + 归一包数据对齐记录）——**交付中** | 范围收口：R-A7 文件类交付（来源矩阵、交易所合约说明、金标准样例、三情景模块、mongo 四问回复）经 A 12-06 收口撤销，**不再产出**；其中：金标准模板文本保留于 `d-reply-to-reviewers-2026-11-16.md` 第三节备查，如需随时启用；**三情景模块撤销 → `scenario_candidates` 冻结结构保留为可选，情景判定链暂空，待 M2 启用**（如实记录） |
| B | 9 项交付包（MANIFEST.sha256，环境恢复后 2 个工作日）+ 待修 5 条（RV-12 红→绿为验收）；V04/V08/V17 换号随 v3.0.1 | 进行中 |
| C | 补丁版 Schema 2.0.1 + 词典 + MANIFEST + 402 项回归 | **已交付，复验全绿** |
| 演示（12-08） | B/C 负责人决定 demo 沿用现有虚拟数据（SYNTHETIC_TEST_ONLY），不改 | A 知悉；**R-A3 底线（仿真标注透传、不与真实混流）对演示数据流首次实战适用**；A《数据归一包》保留有效，数值三方同源已验证，演示后接真实口径按归一包走 |

## 六、联调投递规则（D2 起）

- 投递一律按**角色全名**与第二节映射表，禁止按字母定位；
- 附件纪律固化：清单必附引用文件 + MANIFEST 哈希，违者视为未送达（A 12-06 提案，采纳）；
- 复跑环境注意：`python -m unittest discover` 需 `PYTHONPATH=backend`（或 `pip install -e "./backend[test]"`）——A 12-06 实测勘误，已修正统一包 README；
- 会计说明书 v1.1 为会计侧导入唯一口径，与 M1 冲突处以 M1 为准。

## 七、一句话

**M1 口径冻结达成：A 无异议收口、B/C 视为签署、八条异议全部裁定、补遗一次收齐；角色以全名为准，业务字段归生产方、平台字段归基座；A 欠一份 agent 完整包，基座欠一页映射表（本文件第二节即交付），其余一笔勾销——四 agent 拼装自此启动。**
