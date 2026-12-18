# Defect 单：DerivReport（C）——契约缝隙两处

> 提出方：D｜基座集成，2026-12-06（四 agent 拼装·收货核验/源码互审）。
> 收件方：C｜DerivReport 负责人。
> 依据：M1-FROZEN.md（含冻结裁定补遗，commit `87fe3ee`）；contracts.md 2026-12-06 冻结版修订；发行包 `dist/DerivReport_Agent_v1.0.0`（SHA256SUMS 吻合）。
> 性质：**不阻塞基座侧先行适配**；两处均为引擎侧修改，按分工由 C 自行修复，D 不代改（B 12-05 自注"upstream_v3 是唯一允许出现物理字段名的地方，D 正式契约到位后只改本文件"——契约现已到位，即 M1-FROZEN）。

## DEF-C1：N0 写入的 `outcome` 取值不在 5 值枚举内

**位置**：`deriv_report/graph/nodes/n0_receive_validate.py`（L46/52/57/65/89）、`n5_verify.py`（L144）。

**现象**：节点实际写入 `SUCCESS / VALIDATION_FAILED / CONTRACT_VIOLATION / SYSTEM_ERROR`；其中 **`VALIDATION_FAILED`、`SYSTEM_ERROR` 不在** `contracts/logical.py::Outcome` 5 值枚举（SUCCESS / INSUFFICIENT_DATA / SOURCE_PERMISSION_UNKNOWN / IDENTITY_AMBIGUOUS / CONTRACT_VIOLATION）内；同时枚举中的 `INSUFFICIENT_DATA` / `SOURCE_PERMISSION_UNKNOWN` / `IDENTITY_AMBIGUOUS` 三个值未见任何节点写入——枚举形同虚设，即 B 自己 v1.2 勘误 2 承认的问题的兄弟项。

**违反的冻结口径**：分歧 3 冻结的 5 值 `outcome` + 聚合规则（`CONTRACT_VIOLATION > SOURCE_PERMISSION_UNKNOWN > IDENTITY_AMBIGUOUS > INSUFFICIENT_DATA > SUCCESS`）；上游 `run_status=NEED_MORE_DATA` 不得映射 SUCCESS 的契约测试同族约束。

**修复要求**：
1. 节点写值全部收敛到 5 值枚举；`VALIDATION_FAILED` 语义按四方对照表映射为 `CONTRACT_VIOLATION`（跨包矛盾类）或 `INSUFFICIENT_DATA`（缺数可补类）+ 对应 `gap_code`；`SYSTEM_ERROR` 属运行态不是结果态，不得写入 `outcome`；
2. 补运行态 × outcome × gap_code 映射测试（四方对照表定稿版）；
3. `routing.py` 的 `outcome != "SUCCESS"` 判断保持，但补测试：`NEED_MORE_DATA` 类上游状态不得被映射为 `SUCCESS`。

**验收**：D 用注入样例（两包皆成但方向冲突 / 缺关键字段）复验，outcome 与 gap_code 落在 9 值登记表合法组合内。

## DEF-C2：`upstream_v3.py` 版本协商只认 "3.0"，与 M1-FROZEN（`"1.0"`）冲突

**位置**：`deriv_report/adapters/upstream_v3.py`（L392 附近，非 `"3.0"` 抛 `ContractViolationError`）；`n0_rules.py::V08_schema_version` 判据同源；负例 `data/reverse/RV-08_schema_version.json` 注入 `2.0`。

**现象**：M1 冻结基线的三包链信封 `schema_version` 终裁为 **`"1.0"`**（v1 Schema const 已锁，见 contracts.md 冻结版修订与 M1-FROZEN 补遗 B-2）。C 的 N0 现状收到 `1.0` 的合规包会在入口 BLOCKING——**按现行代码，冻结后的标准链无法进入 C**。"3.0" 是《上游数据清单》的文档版本号，不是包内信封字段的取值。

**修复要求**：
1. `upstream_v3.py` 版本协商改为：接受 `"1.0"`（M1 冻结链）；`"2.0"`/`"2.0.1"` 为 Derivative v2 链预留（分歧 4 排期后启用）；其余拒收；
2. `V08_schema_version` 判据文案与负例同步更正（RV-08 的注入值应改为不存在的版本号，而非 `2.0`）；
3. 按 contracts.md 冻结版修订 8 条核对 `upstream_v3` 的物理字段映射（`chapter_number`、5 值 outcome、`demo_markers`、`content_hash` 可选字段）。

**验收**：用基座冻结样例（`docs/d0/examples/` 六件）喂 N0，全链进入 N1；RV-08 修正负例仍被拦。

## 附：非缺陷备忘

- C 的占位符+确定性回填、免责模板化、交接包 `audit-package` 哈希签名——实现扎实，收货核验通过；
- `JWT_SECRET=dev-secret-change-me` 默认值：联调部署时由基座以环境变量注入替换（已记录，不属 defect）；
- 输入采用文件路径引用：基座侧适配（落盘后调 `POST /api/tasks`），不需要 C 改。
