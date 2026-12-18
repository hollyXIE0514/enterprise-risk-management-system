# B（Derivative）AI 执行任务书

> 发件：基座集成（Orchestrator），2026-12-07。
> 收件：**B 的 AI 助手**——本文件自包含，无需读取其他文档即可执行。所有契约事实已内嵌。
> 编码：本文件与附件均为 UTF-8（.md 带 BOM）。文件名 ASCII。
> 全局纪律：① `DEEPSEEK_API_KEY` 等凭据一律环境变量，不进包/仓库/聊天（包内 `.env` 曾外泄流转，用户裁定不轮换但出包前必须剔除 `.env` 自检）；② 交付必附 `MANIFEST.sha256`（`sha256sum 文件` 输出格式），无 MANIFEST 视为未交付；③ 引擎逻辑零改动（`backend/app/derivative/` 的计算/判定代码不动），任务只涉及交付物、夹具与服务壳。

---

## 任务 1（优先级最高）：DEF-B3 —— 产出 schema 1.0 的 DerivativesBundle（配对 A 的已验收包）

### 1.1 为什么

A（RiskCase）的 agent 完整包已通过基座全部验收（冻结 Schema 0 违规、`check_chain` 0 违规、五道门禁 PASS），内容如下（**逐字对齐目标，不得改动这些值**）：

```json
{
  "bundle_id": "SYN_COMPLETE_CASE_001",
  "task_id": "SYN_TASK_001",
  "generation_id": "SYN_COMPLETE_GENERATION_002",
  "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
  "as_of": "2025-12-31",
  "schema_version": "1.0",
  "input_hash": "dd52ebcbed3946b6731f2184…（64 位）",
  "input_version": 2,
  "risk_path_id": "RP-301358-LC-INPUT-001",
  "direction_code": "INPUT_COST",
  "commodity": "碳酸锂（合约品种 LC，GFEX）"
}
```

你现产物 `HEDGE_ACCOUNTING_*` 是 schema 2.0、代次 `SYN_COMPLETE_GENERATION_001`——与 A 包不配对（基座门禁 `BUNDLE_SCHEMA_VERSION` / `BUNDLE_GENERATION_MISMATCH` / `BUNDLE_TASK_MISMATCH` 会拦）。

### 1.2 目标产物规格（DerivativesBundle，schema 1.0）

必须满足的信封字段：

| 字段 | 值 |
|---|---|
| `kind` | `"DerivativesBundle"` |
| `schema_version` | `"1.0"`（逐字） |
| `task_id` | `"SYN_TASK_001"` |
| `generation_id` | `"SYN_COMPLETE_GENERATION_002"` |
| `company_id` | `"HUNAN_YUNENG_SYNTHETIC_TEST_CASE"` |
| `case_bundle_id` | `"SYN_COMPLETE_CASE_001"` |
| `as_of` | `"2025-12-31"`（资料基准日；与 A 包同日） |
| `input_version` / `input_hash` | 与 A 包相同（`2` / A 的 64 位哈希） |
| `bundle_id` | 自分配，唯一，≥8 字符 ASCII |
| `producer_node` | `"derivative"` |

业务字段必须满足的机械规则（基座 `check_chain` 会逐条检查）：

1. `exposures[]` 每条：
   - `quantity.value = locked_quantity.value + open_quantity.value`（容差 1e-4）
   - `unreconciled_quantity.value = 0`
   - `open_quantity.value − hedge_existing.value > 0`
   - `commodity_role.value` ∈ case 包 risk_paths 的 commodity 集合（即 `"碳酸锂（合约品种 LC，GFEX）"`）
   - `direction.value = "INPUT_COST"`（与 risk_path 逐腿一致；可加 `risk_path_id: "RP-301358-LC-INPUT-001"` 走逐腿精确校验）
2. `proposals[]` 每条：
   - `branch_status: "QUANTIFIED"` 的分支必须挂 `model_run_id` 且该 ModelRun `validation_status = "CHECKED"`
   - **`contract_terms` 七字段必填**：`contract_id` / `notional`（>0，数量口径不是金额）/ `currency` / `start` / `end`（end>start）/ `counterparty` / `credit_rating`
   - 非量化分支（`QUALITATIVE_ONLY`/`VALUATION_SUSPENDED`）也必须有 contract_terms（基座门禁对每条 proposal 检查）
3. `model_runs[]`：`input_hash` = A 包 `input_hash`；`market_as_of ≤ as_of`
4. 参考结构可参照附件 `contract-check/examples/derivatives-bundle.synthetic.json`（一份通过全部门禁的 1.0 合成样例）。

### 1.3 自检（交付前必须全绿）

附件 `contract-check/` 内含基座检查器与自检脚本。放置为如下布局后运行：

```
<any-root>/
├── backend/app/bundle_contract.py          （附件）
├── backend/tests/…                         （可选）
└── docs/d0/{agent-bundles.v1.schema.json, examples/}  （附件）
```

```bash
export PYTHONPATH=backend
python check-def-b3.py <你的DerivativesBundle.json> <A包.json>   # 附件提供
# 预期输出：ALL GATES PASS
```

`check-def-b3.py` 依次执行：信封字段哨兵 → schema_version=1.0 → generation/task 与 A 包一致 → `check_chain(case, derivatives)` 违规为零。任何一项失败会打印规则 ID 与明细。

### 1.4 交付

`MANIFEST.sha256` + 产物 JSON + 生成说明（一段话），打包 zip。

---

## 任务 2：DEF-B1 —— 最小服务壳（联调稳定运行）

现状：入口 `run_derivative.py` 是交互菜单，基座无法以服务方式触发。

**规格（第一版，引擎零改动）**：

```
POST /derive
  请求：{"task_id": "...", "generation_id": "...", "case_bundle_path": "..."}
  响应（同步或任务化均可）：
    成功：{"derivatives_bundle_path": "<产物绝对路径>"}
    失败：HTTP 非 2xx + {"error": "<一句话原因>"}
```

- 实现：壳调现有批处理（`仿真数据/run_hedge_accounting_bundle.py` 同路径逻辑），等引擎逻辑一行不改；
- 产物文件名带 `task_id` 与 `generation_id`；
- 端口自选（默认建议 8766），写入 README 一行启动命令；
- 失败时非 0 退出码/非 2xx，不静默。

**验收**：基座以两组输入（全产品正例 / 停估样例）调用，产物过附件自检脚本。

---

## 任务 3：9 项交付包（此前承诺，一次清掉）

| # | 文件 | 说明 |
|---|---|---|
| 1 | `DerivReport_数据清单_上游Agent交付版_v3.0.md` 原件 | 620 行版 |
| 2 | 正例 `DS-20260622-YUNENG-LC-v1`（4 文件） | 已在 DerivReport 侧 inbox 出现，补 MANIFEST 即可 |
| 3 | 负例 `RV-01…RV-10` 全套 | 含 RV-03（500% 波动率）、RV-06（方向冲突）、RV-09（INPUT_INCOMPLETE 给数值） |
| 4 | RV-11：`STRESS_TEST` 缺 `SCN-` | 提交参数 report_type=STRESS_TEST；期望 N0 `NEED_MORE_DATA` |
| 5 | RV-12：outcome 硬编码 SUCCESS 而 N0 发现跨包矛盾 | 修复前该测试必须保持红 |
| 6 | 三个脚本（`build_task0002.py` / `run_n0.py` / `acceptance_task0002.py`） | |
| 7 | V04/V08/V17 编号对照表独立文件 | 已在 12-05 回复附录 A，拆出即可 |
| 8 | 交接包 Schema 草案 + 三态样例 | 附录 C 内容落文件 |
| 9 | `{{snap:}}`/`{{static:}}` 映射表 | 附录 B 内容落文件 |

全部附 `MANIFEST.sha256`。

---

## 任务 4：待修 5 条（随本次代码交付）

| # | 项 | 验收 |
|---|---|---|
| 1 | `outcome` 由 N0/N5 推导，禁止硬编码 SUCCESS | RV-12 红→绿 |
| 2 | `report_bundle_id` = `RB-<task_id>-v<semver>` | 同 task 两个版本必得两个不同 ID |
| 3 | v3.0.1：V04/V08/V17 换号（清单语义优先、代码让号）+ 7 处缺陷修订对照 | 对照表随附 |
| 4 | `report_type` 4 值 → 3 值（`QUALITATIVE_RESEARCH`/`QUANTITATIVE_RESEARCH`/`STRESS_TEST`）；`PRICING_ANALYSIS` 归入 QUANTITATIVE_RESEARCH | 代码无旧值残留；v3.0 §1.5 同步 |
| 5 | `chapters[].chapter_id` → `chapter_number`（int 1–12）；`chapter_id` 仅内部派生 `S{NN}` | 契约包内无 `chapter_id` 键 |

---

## 回执格式

```text
任务 DEF-B3：完成 / 未完成（未完成附原因与预计日期）
自检输出：ALL GATES PASS（贴运行输出）
任务 DEF-B1：完成 / 预计日期
任务 3/4：状态逐项列
签署人 / 日期
```
