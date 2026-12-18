# C（DerivReport）交付总单 —— 一次性列清全部待交付项

> 发件：D｜基座集成，2026-12-14。**本单合并并取代此前所有分散的 defect 单与任务往来**（DEF-C1/C2 任务书、12-07 立项函、12-06 defect 单中归属 C 的全部条目）。以本单为唯一交付依据，交付完成即 C 侧清零。
> 状态基线：M1 契约已冻结（`M1-FROZEN.md`）；你侧 DEF-C1/C2 已验收（回执 + 哈希）；A/B 两侧交付已全部验收（B 的 gen-002 配对产物五道门禁全 PASS）。
> 编码纪律：交付包内文件名**全 ASCII**、禁 `__MACOSX` 资源叉；必附 `MANIFEST.sha256`（`sha256sum` 输出格式）；**排除 `.env` 与一切凭据**；无 MANIFEST 视为未交付。

---

## 交付项 1：DEF-C3 —— v1 正文字段映射（最高优先级，2 人日）

**为什么**：v1 冻结包（A/B 已验收的 gen-002 真实配对）目前只能过你侧版本协商，到 `V04` 即停——**v1 正文与 v3.0 物理包字段完全不同**，不做映射，全链永远出不了报告。三项前置口径 D 已裁定（内嵌如下，不再开放讨论）：

| 裁定 | 内容 |
|---|---|
| 行情快照 | v1 信封只有 `market_snapshot_id` 引用。快照对象由 **B 侧交付独立文件**（DEF-B4，按 ID 索引，含 spot/期货价/IV/价格序列≥21 点，`SYNTHETIC_TEST_ONLY`）。你侧按 ID 读取（0.2 人日已计入）。**S10 Greeks 若 B 未补 ModelRun，允许 GAP**（`gap_code=DATA_GAP`，owner=Derivative，附缺口三要素）——验收接受 |
| 单位口径 | **契约口径 = 清单 v3.0 中文枚举**（吨/吨月/元/吨/ratio…）。你侧实现归一化表（`tonne→吨`、`tonne/month→吨/月`、`CNY→元`…），原值保留进 `assumption_note`。**该表是终局兼容层，保留不退役**（基座样例下轮统一中文单位，由 D 承担） |
| V04 取数 | **`external_purchase_quantity` ≡ v1 的 `exposures[].quantity`**（数量基线由 B 侧承载）。`unreconciled_quantity` 是 A 恒等式 `locked + open + unreconciled = quantity` 的差额位，冻结验收 `= 0`，与 external_purchase_quantity **无对应关系**。`V04/V21/V31/V32/V41` 取数全部改 `exposures[]` |
| 定性/定量对 | **共用同一个 case 包是设计意图**（v1 case 侧定性，数值全在 B 的 `exposures[]`），不需要补件 |

### 三步实施（你 12-07 回执第五节的方案，已确认）

| 步 | 内容 | 里程碑 |
|---|---|---|
| 1 | `adapters/upstream_v1.py`：`exposures/proposals/contract_terms/model_runs` → 逻辑视图；单位归一化表；`provenance/field_status` → `ValueWithMeta`；`synthetic` 优先读 `classification`/`demo_markers`（配对包两件已含这两键） | 定性对 + 定量对构建出**非空** LogicalView |
| 2 | `V04/V21/V31/V32/V41` 改 `exposures[]` 取数；`V18` 单位白名单接归一化表 | 定量对 N0 全绿灯 |
| 3 | 定性对/定量对走 N0→N8 出 12 章；真实配对走通；`tests/api|worker|ops` 由 D 代跑 | 12 章 + `REPORT_READY`（或合规降级） |

### 输入（D 已全部交付，见 12-07 立项包 `for-C-def-c3-package-2026-12-07.zip`）

- `fixtures-v1/`：定性对、定量对（共用 case 包，设计意图）、非成功负例（`gap_code` 已修 `PERMISSION_DENIED`）
- `pairing/`：**真实配对** `A-bundle.json`（`SYN_TASK_001` / `SYN_COMPLETE_GENERATION_002` / `SYN_COMPLETE_CASE_001`）+ `B-derivatives-bundle.json`（`DEF-B3-…`，五道门禁已 PASS）
- `bundle_contract.py` + `agent-bundles.v1.schema.json`

---

## 交付项 2：DEF-C1/C2 修复代码的**文件本体**（部署前置）

回执已验收（哈希清单 16 件），但**文件未随附**——基座运行实例（:8001）仍是修复前代码，`SYN_TASK_001` 在 C 停于版本闸门（`CONTRACT_VIOLATION`，预期行为）。请交付：

- **完整可运行源码包**（含全部 16 件改动：`envelope.py`、`outcome_map.py`、`upstream_v3.py`、`n0_rules.py`、`n0_receive_validate.py`、`n5_verify.py`、`n6_finalize.py`、`routing.py`、`config.py`、`RV-08`、工作流 v2.0.1、3 个新测试、`def_c_selfcheck.py`、`fixtures/v1_frozen/`，以及 `requirements*.txt`）
- 排除：`.env`、`node_modules`、`runtime/`、`__pycache__`、数据大文件
- 基座负责部署与重派发（`SYN_TASK_001` 会在部署后重走 N0——版本闸门放行是已验证行为）

---

## 交付项 3：并入 DEF-C3 的三项（你已认领）

| # | 项 | 验收 |
|---|---|---|
| 3.1 | `report_bundle_id` 版本化：`RB-<task_id>-v<semver>` | 同 task 两个 report_version 必得两个不同 ID（附用例） |
| 3.2 | v3.0.1 编号对照：V04/V08/V17 换号（清单语义优先、代码让号）+ 7 处缺陷"缺陷→修订"对照 | 独立对照表文件 |
| 3.3 | `APP_ENV` 告警增强：dev 下 `JWT_SECRET` 为默认值打 WARNING 不阻断；staging/prod fail-closed | 测试用例 |

---

## 交付项 4：9 项材料的未交付件（归属更正后归你，一次清掉）

| # | 件 | 说明 |
|---|---|---|
| 4.1 | 《DerivReport 数据清单 v3.0》原件（620 行） | 重点 §1.5 / §5.1 / §6.2 |
| 4.2 | `RV-01…RV-10` 原件 + 逐条断言说明 | 基座冻结七样例不替代 |
| 4.3 | 三脚本：`build_task0002.py` / `run_n0.py` / `acceptance_task0002.py` | |
| 4.4 | 附录 A/B/C 落独立文件 | V 编号对照、命名空间投影+机械校验、交接包 Schema+三态样例 |
| 4.5 | `RV-11`（STRESS_TEST 缺 SCN-，期望 NEED_MORE_DATA）/ `RV-12`（outcome 硬编码注入，修复前红） | 修复部署后由 D 复跑验收 |

---

## 交付项 5：`{{static:}}` 常量名册初稿

`deriv_report/constants.json`：登记既有两名 `REPORT_DATE` / `COMPANY`（值/来源/生效版本）；硬约束写入文件头注释——**只允许数学/日历/元信息常量，禁企业特定数值**。随 DEF-C3 包交付，D 登记版本。

---

## 交付形式（全部交付统一）

1. 单一 zip：全 ASCII 文件名、无 `__MACOSX`、含 `MANIFEST.sha256` 与 `00_交付清单.md`（逐项：已就位/本次新增/待补）
2. 附 `def_c_selfcheck.py` 运行输出 + 三注入用例断言输出（文本贴入回执或文件）
3. 测试：你侧可跑的部分贴输出；`tests/api|worker|ops` 由 **D 代跑**（联调环境 Redis :6390 / Mongo :27018 已就绪，输出全文回执给你）

## 回执格式

```text
DEF-C3：完成 / 预计日期
  自检输出：…（贴）
  12 章产出：定性对 [状态] / 定量对 [状态] / 真实配对 [状态]
交付项 2：源码包 MANIFEST 已附
交付项 3：3.1 / 3.2 / 3.3 逐项状态
交付项 4：逐件状态
交付项 5：名册文件名
签署人 / 日期
```

## 一句话

**DEF-C3（三项口径已定死：快照 B 交付你按 ID 读、单位中文为准+归一化表、V04 取 exposures）+ 修复源码包 + 三项并入项 + 9 项欠件 + 名册初稿——本单交付完成，C 侧清零，全链贯通。**
