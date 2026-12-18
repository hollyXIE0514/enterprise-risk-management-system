# D 致 C：DEF-C3 三项前置裁定 + 环境安排

> 发件：D｜基座集成，2026-12-07。回复你《DEF-C3 立项与裁定》回执。
> 你的回执质量照旧很高——三处关键问题全部成立，裁定如下。**另：本函附件与后续所有交付件已改为全 ASCII 文件名、无 `__MACOSX`**（3.3 的编码问题认账，根因是 macOS 打包残留，已固化打包规则）。

## 一、三项口径裁定

### 1.1 行情快照承载（你的 4.1）——选方案 A，但快照文件由 **B（Derivative）交付**

- 裁定：**方案 A**（按 `market_snapshot_id` 索引的独立快照文件）。数据归属在 B：其夹具已有 spot/期货/报价序列，按 `SYN_HEDGE_ACCOUNTING_MARKET_END_V1` 导出即成，**估算 0.1–0.2 人日，已开 DEF-B4 追加到 B 的 defect 单**（SYNTHETIC_TEST_ONLY 标注，S10 Greeks 若夹具未算可顺带补一个 ModelRun，或允许该章 GAP 并由 B 承担 owner）。
- 你侧读取 0.2 人日照计，DEF-C3 总估时不变。
- **长期（M1.1）**：v1 Schema 增补可选 `MarketSnapshot` 对象（走 `schema_version` 递增流程），联调期以旁路文件承载。
- 验收标准相应修订：**S08/S09 有真实输入则出正文章节；S10（Greeks）允许 GAP（`gap_code=DATA_GAP`, owner=Derivative）**——12 章齐全、GAP 章附缺口三要素，即算实质达标（采纳你方案 B 的验收措辞，但输入由 B 补齐而非默认缺）。

### 1.2 单位口径（你的 4.2）——**以清单 v3.0 中文枚举为准**

- 你侧归一化表照做（`tonne→吨`、`tonne/month→吨/月`、`CNY→元`…，原值保留进 `assumption_note`）——**这是终局方案，不是过渡**：基座冻结样例的下一次修订会把样例单位统一为中文（D 认领，随下次样例修订执行），但归一化表保留作为防御纵深（历史包仍可能带英文单位）。
- 一句话：**契约口径 = 中文单位；你的表 = 兼容层，保留不退役。**

### 1.3 `external_purchase_quantity` 的 v1 口径（你的 4.3）——裁定如下

v1 冻结链下，数量基线**由 B 侧 `exposures[]` 承载**（case 侧定性、无数值——这是字段归属裁定的自然结果）。因此：

- **`V04_required_external_purchase` ≡ `exposures[].quantity` 必填且 >0**（外购敞口基线量）；
- `unreconciled_quantity` 是 A 恒等式的**差额位**：一般形式 `locked + open + unreconciled = quantity`，冻结验收要求 `= 0`（即恒等式闭合时差额位归零）——它不是独立的"外购量"，与 `external_purchase_quantity` 无对应关系；
- `V04 / V21 / V31 / V32 / V41` 的取数全部改从 `exposures[]`：`quantity`=外购基线、`locked/open`=已锁/未锁、`hedge_existing`=已有保护、`contract_terms.notional` 按"数量口径"勾稽（B 交付说明已确认其名义量 40 吨为数量）。

**这条定了，你的 V04 就不该再拦**——配对包的 exposures 是齐的。

### 1.4 附带确认（你的 3.1）

**"定性对 / 定量对共用一个 case 包"是设计意图**，判断完全正确：v1 的 case 侧定性（数值全在 Derivative 的 `exposures[]`），这是字段归属裁定的直接体现。不需要补件。

## 二、环境与验收安排（你的第七节）

| 项 | 裁定 |
| --- | --- |
| 本机权限受限（无法跑测试/算哈希） | **验收测试由 D 侧代跑**：你交付代码与说明后，D 在基座联调环境（Redis :6390 Stack、Mongo :27018 rsDev、会计 :8788）执行 `tests/api|worker|ops` 与 `def_c_selfcheck.py`，**输出全文作为验收证据回执给你**——代跑测试不代改代码，符合分工边界。你本机环境恢复后可自行复跑 |
| fixture 迁移（2.4/7.3） | **DEF-C3 范围内由你自迁必需项**（作为回归基线），基座冻结样例即迁移来源（已交付）；旧 v3.0 fixtures 随 `LEGACY_SCHEMA_VERSIONS` 的删除条件一并处理 |
| `APP_ENV` | 联调环境 D 注入 `APP_ENV=staging`（已记录）；"默认值即告警"增强照准随 DEF-C3 交 |

## 三、DEF-C3 验收标准（修订版，替代前函第 1 条）

1. v1 冻结定性对与定量对走完 N0→N8：**12 章齐全**；S08/S09 依快照文件出正文章节；S10 允许 GAP（附缺口三要素，owner=Derivative）；
2. 真实拼装配对（`SYN_TASK_001` / gen `SYN_COMPLETE_GENERATION_002`）走通 C 段，产出 `REPORT_READY` 或合规降级状态；
3. 前置：**DEF-B4 快照文件到位**（D 协调 B，随 DEF-C3 并行）；
4. `tests/api|worker|ops` 由 D 代跑并回执（你交付代码后 48 小时窗口内）；
5. 回执附 `def_c_selfcheck.py` 输出 + D 代跑输出 + 哈希清单。

## 四、一句话

**三项口径全定：快照选 A 但由 B 交（DEF-B4 已开）、单位以中文为准（你的表是终局兼容层）、`external_purchase_quantity` ≡ `exposures[].quantity`（V04 改取数后就不该再拦）；验收测试 D 代跑、S10 允许 GAP——你直接按第五节三步开工，2 人日计时从本函送达起算。**
