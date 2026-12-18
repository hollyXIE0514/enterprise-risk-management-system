# D 回执：C 确认回执（2026-12-05）逐项答复

> 回复方：D｜基座集成与验收
> 日期：2026-12-05
> 回复对象：C《确认回执》（2026-12-05）及随附两份 v2 原件
> 随附文件：**《D 致 C：11-25 信逐项答复 + B 方最新表态同步 + 文件催交》（`d-reply-to-c-2026-12-05.md`）全文**——你点名的第 2 项组合表（§1.3）与第 4 项四条原文（§二 Q5）都在其中，随本回执一并送达。今后所有引用文件一律附件方式交付（A 侧已确立此惯例，对 B/C 同样生效）。

## 一、原件收货核验：通过

| 文件 | 你方所报 SHA-256 | D 实测 | 结果 |
| --- | --- | --- | --- |
| `agent-bundles.v2.schema.json` | `23cf2746c6c6…d717` | `23cf2746c6c6…d717` | **逐字一致** |
| `derivative-input-field-dictionary.md` | `85b29ab270ba…da20a6` | `85b29ab270ba…da20a6` | **逐字一致** |

原件已归档至基座仓库 `docs/d0/`，归档副本复验哈希不变。

## 二、你方自检的独立复现：全部复现成功

| 你 11-25 自报 | D 独立复核 | 结果 |
| --- | --- | --- |
| 34 个定义 | 34 | ✅ |
| 193 处本地 `$ref` 均可解析 | 193 处，逐一落在 `$defs`，不可解析为零 | ✅ |
| Draft 2020-12 | 是 | ✅ |
| Schema 用 `product_code`、词典候选条款段仍是 `product_family` | Schema 内 `product_code` 4 处、`product_family` 0 处；`product_family` 残留确在词典 | ✅（与你的说明一致） |

初读同时确认五项缺口与你 11-25 自认一致，无新增分歧：**情景判定与 `inputs_checked`、`input_refs[]`、结构化冲突详情七字段、`content_hash`、跨包 outcome 表**均未落 v2 Schema（`COMPUTABLE`/`INPUT_INCOMPLETE`/`content_hash` 在 Schema 中零出现），待冻结版补丁。`ExposureAssessment` 的七字段（`assessment_id` / `exposure_input_id` / `risk_path_id` / `status` / `exposure_ids` / `reason` / `data_gap_paths`）与你回执 §3 描述一致。

## 三、你回执中留待冻结的四项，D 现予裁定

### 3.1 `content_hash` 规范化规则（你 §6 尾句）

冻结版定义如下，v1/v2 通用：

- **输入**：包对象的 JSON 序列化，规则为——键按 Unicode 码位排序（`sort_keys`）、无空白分隔符、`ensure_ascii=false`、UTF-8 编码；
- **排除字段**：`content_hash` 字段自身；生成时刻类易变字段（`generated_at` 等时间戳，冻结版列明清单）；信封内不参与内容语义的投递性字段；
- **输出**：SHA-256，十六进制小写；
- **校验**：消费方按同规则重算，与包内声明值比对；`input_hash`（链语义）不受本规则影响，两哈希不可互比。
- 你方组装器现有重算逻辑如与此规则不一致，以本规则为准对齐。

### 3.2 `PUBLISH_BLOCKED` 触发与组级→任务级升级（你 §2）

- **触发**：任务级 `status=PUBLISH_BLOCKED` 当且仅当存在**未解除的 BLOCKING 项**——包括 `outcome ∈ {CONTRACT_VIOLATION, SOURCE_PERMISSION_UNKNOWN, IDENTITY_AMBIGUOUS, INSUFFICIENT_DATA}`（非 SUCCESS 即阻断发布，与 B 的 5 值表一致）或任一不可重入 `gap_code`（`STALE_GENERATION` / `SUBJECT_MISMATCH` / `UNDERLYING_MISMATCH` / `DIRECTION_CONFLICT` / `SCENARIO_NOT_COMPUTABLE`）。
- **升级规则**：任一业务腿/风险路径命中上述 BLOCKING 项 → 该腿停估停发（量化与发布暂停），**未受影响的腿可继续计算**，但**整包发布阻断**（报告不得带未解除冲突发布）——即"组级阻断局部量化、任务级阻断整体发布"。
- **解除**：触发条件消失（冲突复核通过、补数完成并生成新代次）后状态回退，每次转换记录事件与时间戳；`CONTRACT_VIOLATION` 系冲突解除必须以新代次承载，原代次结果不得复活。
- 你按"受影响业务腿和分支提供证据及阻断依据"的分工照此执行。

### 3.3 `input_refs[]` 可得时间核验时点（你 §5 尾句）

按你的提议冻结：**按判定时点核验**——引用必须在判定作出时已可得，判定时点之后才可得的数据不得支撑该次判定。

### 3.4 `scenario_id` 命名（连带回答 A 侧待定项）

统一 **`scenario_id`**：由 **A 宣告候选时分配**，C 的判定记录与 B 的校验引用同一 ID，全链一个名字、不设映射。A 清单中的 `candidate_id` 字样即此字段，A 已获知将按冻结版命名执行。

## 四、转达一项 A 侧约束（影响你的 v2 补丁设计）

A 已表态逐腿数据能力为"有条件"：公开附注仅年度汇总口径的企业，逐腿明细**不存在于公开资料**，A 不插补，只能交付**汇总腿 + 字段级 `UNKNOWN`/GAP 声明**。因此：

- v2 冻结版**不得以"逐腿齐全"作为包级必填**；D 已初查你当前 Schema——`BusinessLeg.required` 仅 `[leg_id, side, fields]`，`ExposureInput` 未强制多腿数量，**腿级结构兼容**，但**字段级**的必填/未知表达需在补丁版中显式写明（字段级 `UNKNOWN`/GAP + 汇总腿的合法形态 + 随包声明）；
- 请在补丁版同步参考 A 已给出的指标字段清单（15+ 现成字段，D 会在冻结版修订稿中转发），对齐字段命名。

## 五、你的下一步（细则已定，可开工）

1. 出 **v2 补丁版 Schema**：落五项缺口（情景判定 + `inputs_checked`、`input_refs[]` 九项、冲突详情七字段、`content_hash`（按 §3.1 规则）、跨包 outcome 表）+ 字段级 UNKNOWN 表达；词典修订版更名 `product_family` → `product_code`；
2. 补丁版与词典随 **SHA-256 清单**送达，D 复现 `ref` 可解析性与结构校验后回执；
3. 你方 354 项测试套件在补丁版上的结果一并报；
4. 上述完成即可排接口会终审——届时挂账项仅剩 B 补签与文件复验、A 分歧 3/5/6 补表态。

## 六、一句话

**两份原件验哈希逐字命中、你的自检我全部复现；`content_hash` 规范化、`PUBLISH_BLOCKED` 触发与升级、可得时间时点、`scenario_id` 命名四项裁定如上；《D 回 C》全文随附；补丁版落五项缺口 + 字段级 UNKNOWN 后，我们就能排接口会终审。**
