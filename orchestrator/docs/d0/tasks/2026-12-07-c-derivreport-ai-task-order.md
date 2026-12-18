# C（DerivReport）AI 执行任务书

> 发件：基座集成（Orchestrator），2026-12-07。
> 收件：**C 的 AI 助手**——本文件自包含，无需读取其他文档即可执行。所有契约事实已内嵌。
> 编码：本文件与附件均为 UTF-8（.md 带 BOM）。文件名 ASCII。
> 背景：M1 契约已冻结（`M1-FROZEN.md`）。你在 `upstream_v3.py` 里自注"D 正式契约到位后只改本文件"——**契约已到位，本任务书就是那份契约的执行规格**。

---

## 冻结契约事实（内嵌，以下为准，不接受历史文件反诉）

1. 包内信封 `schema_version` = Bundle Schema 版本，**M1 冻结值 `"1.0"`**（基座 v1 Schema 为 `const: "1.0"`，三方样例一致）。"3.0" 是 DerivReport《上游数据清单》的**文档版本号**，不是包内字段取值；"2.0"/"2.0.1" 属 Derivative v2 链预留。终局裁定编号 B-2（M1-FROZEN 补遗）。
2. `outcome` 冻结为 **5 值**：`SUCCESS` / `INSUFFICIENT_DATA` / `SOURCE_PERMISSION_UNKNOWN` / `IDENTITY_AMBIGUOUS` / `CONTRACT_VIOLATION`；由 `gap_codes[]` 聚合（优先级 `CONTRACT_VIOLATION > SOURCE_PERMISSION_UNKNOWN > IDENTITY_AMBIGUOUS > INSUFFICIENT_DATA > SUCCESS`）。
3. `gap_code` 冻结为 **9 值**：`DATA_GAP` / `PERMISSION_DENIED` / `IDENTITY_AMBIGUOUS` / `STALE_GENERATION` / `SUBJECT_MISMATCH` / `UNDERLYING_MISMATCH` / `DIRECTION_CONFLICT` / `SCENARIO_NOT_COMPUTABLE` / `DISCLOSURE_MISSING`。
4. 章节为 **12 章**（`chapter_number` 整数 1–12；`chapter_id`/"S01" 仅内部派生表示，不进契约包）。
5. 硬约束：上游 `NEED_MORE_DATA` 不得被映射为 `outcome=SUCCESS`。

---

## 任务 1（DEF-C2，最高优先级）：版本协商接受 `"1.0"`

### 现状

`deriv_report/adapters/upstream_v3.py` 约 L392：`schema_version != "3.0"` 即抛 `ContractViolationError`；`n0_rules.py::V08_schema_version` 判据同源；负例 `data/reverse/RV-08_schema_version.json` 注入 `2.0`。

**后果**：基座冻结链的标准包（`schema_version: "1.0"`）在 N0 入口即被拒——全链贯通被此一处阻塞。

### 修改规格

1. `upstream_v3.py` 版本协商改为白名单：

   ```python
   ACCEPTED_SCHEMA_VERSIONS = {"1.0"}          # M1 冻结链（基座三包）
   # "2.0" / "2.0.1" 为 Derivative v2 链预留；"3.0" 是本文档体系的历史文档版本号，
   # 不是包内信封字段取值——不得作为接受依据。
   ```

   非 `"1.0"`（且非白名单）才抛 `ContractViolationError`。
2. `V08_schema_version` 判据文案与实现同步：`schema_version 不在允许集合`。
3. 负例 `RV-08_schema_version.json` 的注入值从 `"2.0"` 改为一个**不存在的版本号**（如 `"9.9"`），断言仍被拦。
4. 映射核对：按冻结修订核对 `upstream_v3` 的物理字段名——`chapters[].chapter_number`（整数，非 `chapter_id`/`section_id`）、5 值 outcome、可选新增 `demo_markers`（数组）/`content_hash`（64 位 hex，可空）。

### 自检

附件 `contract-check/examples/` 内含基座冻结样例（`qualitative-case-bundle.json` 等，schema 1.0）。修复后：以该样例对走 N0，应**通过版本协商进入后续规则**（其余规则按样例内容正常判）。

---

## 任务 2（DEF-C1）：`outcome` 写值收敛到 5 值枚举

### 现状

- `graph/nodes/n0_receive_validate.py`（L46/52/57/65/89）写入 `SUCCESS / VALIDATION_FAILED / CONTRACT_VIOLATION / SYSTEM_ERROR`；
- `graph/nodes/n5_verify.py` L144 写入 `VALIDATION_FAILED`；
- `contracts/logical.py::Outcome` 枚举 5 值已定义（自注 PROVISIONAL）但三个值无节点写入——**枚举形同虚设**。

### 修改规格（映射表，逐个写值点替换）

| 现写入值 | 应改为 | 说明 |
|---|---|---|
| `SUCCESS` | `SUCCESS` | 不变 |
| `VALIDATION_FAILED`（跨包矛盾类：标的/主体/方向/代次/哈希不一致） | `CONTRACT_VIOLATION` + `gap_code ∈ {STALE_GENERATION, SUBJECT_MISMATCH, UNDERLYING_MISMATCH, DIRECTION_CONFLICT}` | 不得调和，附差异明细 |
| `VALIDATION_FAILED`（缺数可补类） | `INSUFFICIENT_DATA` + `gap_code: DATA_GAP` | |
| `SYSTEM_ERROR` | **不得写入 `outcome`**——它是运行态不是结果态；结果包置空或按 N0 实际校验结论取值 | |
| （新）权限未知来源 | `SOURCE_PERMISSION_UNKNOWN` + `gap_code: PERMISSION_DENIED` | |
| （新）主体歧义 | `IDENTITY_AMBIGUOUS` + `gap_code: IDENTITY_AMBIGUOUS` | |
| `EXPERT_REVIEW` 阶段 | 结果层可为 `SUCCESS`，但包状态只能 `PARTIAL`，出 `READY` 须流程 `FINAL` | 四方对照表定稿行 |

约束：`outcome=SUCCESS` 时 `gap_codes` 必为空；两处（`n0`/`n5`）写值点全改；`routing.py` 的 `outcome != "SUCCESS"` 判断保持。

### 自检

补映射测试：构造"两包皆成但方向冲突"注入 → 断言 `outcome == CONTRACT_VIOLATION` + `gap_codes == ["DIRECTION_CONFLICT"]`；构造"缺关键字段"注入 → `INSUFFICIENT_DATA + DATA_GAP`；构造合法链 → `SUCCESS` 且 `gap_codes == []`。

---

## 任务 3（联动小项）

1. `JWT_SECRET`：生产/联调部署必须环境变量注入，禁用默认 `dev-secret-change-me`（基座联调环境已注入）；
2. 工作流文档 v2.0.1 三处修订照做（§2.1 NLI 声明 / §4.3 第四道改"人工复核队列" / §7.1 注"仅作提示"）；
3. `PASS` 一词废弃，统一 `FINAL`。

---

## 回执格式

```text
DEF-C2：完成 / 预计日期（附：冻结样例过 N0 的运行输出）
DEF-C1：完成 / 预计日期（附：三个注入用例的断言输出）
任务 3：状态
签署人 / 日期
```

## 附件清单

| 文件 | 用途 |
|---|---|
| `contract-check/agent-bundles.v1.schema.json` | 冻结 v1 Schema |
| `contract-check/examples/`（7 件） | 冻结样例（schema 1.0，N0 修复后应过版本协商） |
| `contract-check/bundle_contract.py` | 基座跨包检查器（`check_chain`，供对照实现） |
| `README-FIRST.txt` | 编码说明（全部 UTF-8，.md 带 BOM） |
