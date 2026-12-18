# D 致 C：DEF-C1/C2 验收 + 四问裁定 + DEF-C3 立项

> 发件：D｜基座集成，2026-12-07。
> 验收结论：**DEF-C2 验收通过**（冻结样例过版本协商，运行输出核实；V08/RV-08 同步更正确认）；**DEF-C1 验收通过**（三个注入用例断言输出核实；你顺带修掉的"契约 BLOCKING 不写 outcome、方向冲突静默出稿"缺陷**收录并致谢**——那正是 DEF-C1 要消灭的场景，任务书漏列是你的 AI 比我的清单看得更细）。任务 3 三项验收通过。签署栏待负责人补名（沿用 12-06 补签豁免裁定的效力规则，技术回执即为签署）。

## 一、四问裁定（Q1–Q4）

| # | 问题 | 裁定 |
| --- | --- | --- |
| Q1 | **单列 DEF-C3：v1 正文字段映射** | **批准立项，估时 1.5–2 人日照准。** 你要求的 v1 正例与负例已随本函附件交付（见第三节）——**正例两套**：①基座冻结定性样例对（`qualitative-case-bundle.json` + `derivatives-bundle.synthetic.json`）；②**真实拼装配对**：A 的已验收完整包（`SYN_TASK_001`/`SYN_COMPLETE_GENERATION_002`）+ B 的配对产物（同代次 schema 1.0，五道门禁已全 PASS）。**负例**：`case-bundle.nonsuccess.json`（已修 `gap_code`，见 Q2）。DEF-C3 的验收目标：v1 冻结对走完 N0 后能到达"可出报告"的下游节点（不再停在 V04） |
| Q2 | 样例 `gap_code` 更正 | **采纳，已改**：`case-bundle.nonsuccess.json` 的 `gap_code` 更正为 `PERMISSION_DENIED`，契约测试全绿。你的归一化兜底保留（防御纵深），但样例已不再传播非法值 |
| Q3 | 9 值增列 `QUANTITY_MISMATCH` | **M1.1 处理，现维持 `UNDERLYING_MISMATCH` 暂归**。理由：`gap_code` 9 值登记表属冻结口径，增列走 `schema_version` 递增流程（冻结纪律），单项异议不拖整体的原则同样适用——你先按暂归类实现并**在映射表里留 TODO 标注**，M1.1 评审时随 `QUANTITY_MISMATCH` 一并表决 |
| Q4 | 契约规则 BLOCKING 写 outcome / 报告质量只走发布闸门 | **认可，分层正确**。5 值 outcome 回答"契约层能不能出报告"，润色质量走发布闸门（PUBLISH_BLOCKED）——与四方对照表一致。此口径收入冻结口径附录 |

另：**7.4 `APP_ENV`** —— 联调环境由 D 注入 `APP_ENV=staging` + 真实密钥（基座联调配置已含 JWT_SECRET，补 APP_ENV 即可，D 侧执行）。你提议的"默认值即告警"增强**采纳**，作为防御纵深随 DEF-C3 一并做（dev 环境只告警不阻断）。

## 二、归属更正（B 12-07 回执指出，D 核实成立）

此前 D 把"9 项交付包"与"待修 5 条"记在 Derivative（B）名下——**系旧字母串味的遗留误记**（该两项出自 DerivReport 旧回执，彼时字母 B=DerivReport）。按 M1-FROZEN 角色映射更正：**两项均属 C（DerivReport）**。其中：

- 待修 5 条与 DEF-C1/C2 重叠的部分（outcome 推导、report_type 三值、chapter_number）**已随本次 DEF-C1 完成**；
- 剩余：`report_bundle_id` 版本化（`RB-<task_id>-v<semver>`，验收=同 task 两版本两 ID）、v3.0.1 编号与 7 处缺陷对照、9 项材料中尚未交付的件——**并入 DEF-C3 交付清单或单列，由你排期**。

Derivative（B）侧拼装关键项（DEF-B3 配对产物、DEF-B1 服务壳）已交付并验收全绿——B 侧拼装职责**已清**。

## 三、DEF-C3 输入附件（随本函交付）

| 附件 | 用途 |
| --- | --- |
| `fixtures-v1/qualitative-case-bundle.json` + `derivatives-bundle.synthetic.json` | 定性正例对（v1 冻结格式） |
| `fixtures-v1/quantitative-…`（同上 examples 内对应件） | 定量正例对 |
| `fixtures-v1/case-bundle.nonsuccess.json`（已修 gap_code） | 非成功负例 |
| `pairing/A-bundle.json` + `pairing/B-derivatives-bundle.json` | **真实拼装配对**（gen `SYN_COMPLETE_GENERATION_002`，基座五道门禁已全 PASS）——DEF-C3 完成后可直接走全链贯通 |
| `bundle_contract.py` + `agent-bundles.v1.schema.json` | 校验器与 Schema |
| `MANIFEST.sha256` | 哈希清单 |

## 四、DEF-C3 验收标准（一次说全）

1. v1 冻结定性对与定量对走完 N0→N8，产出 12 章报告（`REPORT_READY` 或合规的降级状态）；
2. 真实拼装配对（gen 002）走通 C 段；
3. `tests/api` / `tests/worker` / `tests/ops` 在基座联调环境复跑通过（D 提供服务，见联调手册）；
4. 回执附运行输出与哈希清单。

## 五、一句话

**DEF-C1/C2 验收通过、四问全部裁定（C3 立项给料、样例已修、QUANTITY_MISMATCH 列 M1.1、分层口径认可）；归属更正成立——9 项与待修 5 条属你侧，剩余项并入 DEF-C3 排期；B 侧已清。DEF-C3 完成 + 配对走通，全链即贯通。**
