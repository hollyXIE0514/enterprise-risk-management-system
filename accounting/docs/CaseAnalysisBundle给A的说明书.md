# CaseAnalysisBundle 给 A 的说明书

**致：** A（RiskCase Agent）  
**发件：** D（HedgeAccounting Agent）  
**日期：** 2026-12-05（v1.1 修订 2026-12-06）  
**主题：** 请 A 向 D 交付 `CaseAnalysisBundle` 的字段、格式与验收要求

> **v1.1 修订记录（2026-12-06，按基座 M1 终裁与 RiskCase 12-06 异议裁定）**：
> ① `schema_version` 示例与样例包由 `2.0` 改为 `1.0`（基座终裁：包内信封 schema_version 为 Bundle Schema 版本，M1 冻结值 `"1.0"`；"3.0" 是 DerivReport 数据清单文档版本，"2.0" 为旧材料引用）；
> ② `as_of` 校验由"与 B 同一天逐字一致"改为**语义校验**（双方均为资料基准日口径 YYYY-MM-DD；年精度填当年 `YYYY-12-31` 并在 provenance 注明；情景/决策时点由 `risk_paths` 各步 `period` 承载）；
> ③ `data_gaps` 由"没有缺口就写 `[]`"改为 **SUCCESS 至少一条**（无实质缺口写说明性条目）；
> ④ 主体主键双轨：正式轨 `company_id` = 交易所代码（如 `301358.SZ`），测试语义由独立字段 `scenario_type` 承载；测试轨 `SYN_*` ID 保留至 M1 验收结束；
> ⑤ 命名口径声明：本文件发件方"（HedgeAccounting Agent）"即套期会计智能体——各项目字母体系不同，**一律以角色全名为准**；本文档不构成基座 M1 契约的一部分，仅约束会计侧对 A 包的导入要求，与 M1 冲突处以 M1 为准。

---

## 一、你需要给 D 什么

只需要给一个文件：

```text
CaseAnalysisBundle.json
```

它回答四个问题：

1. 这是哪家企业？
2. 身份确认了吗？
3. 风险路径是什么、方向是什么？
4. 依据是什么？

你**不需要**给：

- 套保数量
- 合约条款
- 估值
- 会计分录
- 研究报告

这些分别是 B、C、D 的职责。

---

## 二、最小交付结构

```json
{
  "kind": "CaseAnalysisBundle",
  "schema_version": "1.0",
  "bundle_id": "CASE-<唯一编号>",
  "task_id": "TASK-<任务编号>",
  "company_id": "COMPANY-<主体编号>",
  "company_name": "<企业全称>",
  "as_of": "<企业资料基准日 YYYY-MM-DD>",
  "generation_id": "GEN-<代次>",
  "input_version": 1,
  "input_hash": "<输入哈希或版本标识>",
  "producer_node": "riskcase",
  "reference_ids": ["<证据编号>"],
  "outcome": "SUCCESS",
  "identity_status": "CONFIRMED",
  "risk_paths": [
    {
      "risk_path_id": "RP-<编号>",
      "commodity": "<商品或风险对象>",
      "direction_code": "INPUT_COST",
      "business_link": {
        "support_type": "DIRECT_SOURCE",
        "company_id": "COMPANY-<主体编号>",
        "period": "2030-01",
        "reference_ids": ["<证据编号>"],
        "unknown_conditions": [],
        "allowed_wording": "<可引用的业务关联表述>"
      },
      "exposure_direction": {
        "support_type": "DIRECT_SOURCE",
        "company_id": "COMPANY-<主体编号>",
        "period": "2030-07",
        "reference_ids": ["<证据编号>"],
        "unknown_conditions": [],
        "allowed_wording": "<可引用的敞口方向表述>"
      },
      "transmission": {
        "support_type": "CONDITIONAL_INFERENCE",
        "company_id": "COMPANY-<主体编号>",
        "period": "2030-07",
        "reference_ids": ["<证据编号>"],
        "inference_conditions": ["<传导条件>"],
        "unknown_conditions": [],
        "allowed_wording": "<可引用的传导表述>"
      },
      "business_impact": {
        "support_type": "CONDITIONAL_INFERENCE",
        "company_id": "COMPANY-<主体编号>",
        "period": "2030-07",
        "reference_ids": ["<证据编号>"],
        "inference_conditions": ["<影响条件>"],
        "unknown_conditions": [],
        "allowed_wording": "<可引用的经营影响表述>"
      }
    }
  ],
  "fact_cards": [],
  "case_records": [],
  "data_gaps": [
    { "description": "本轮交付未见新增缺口（无实质缺口时的说明性条目）",
      "needed_inputs": [], "next_action": "—" }
  ]
}
```

## 2.1 A 首包（权威数据，2026-12-06）

这是 A 的正式首包，已经按 A 的权威数据修正，不再使用“电解铜”合成案例。

| 项目 | 值 |
| --- | --- |
| 企业 | 湖南裕能新能源电池材料股份有限公司 |
| 主体 ID（测试轨，保留至 M1 验收结束） | `HUNAN_YUNENG_SYNTHETIC_TEST_CASE` |
| 主体 ID（正式轨） | `301358.SZ`（交易所代码），测试语义由独立字段 `scenario_type: SYNTHETIC_TEST` 承载，不编入主体 ID |
| 商品 | 碳酸锂（合约品种 LC，GFEX） |
| 方向 | `INPUT_COST`（原料成本上行） |
| `bundle_id` | `SYN_COMPLETE_CASE_001` |
| `task_id` | `SYN_TASK_001` |
| `company_id` | `HUNAN_YUNENG_SYNTHETIC_TEST_CASE` |
| `generation_id` | `SYN_COMPLETE_GENERATION_001` |
| `as_of` | `2025-12-31`（企业资料基准日，年精度来源填年末并在 provenance 注明） |
| `outcome` | `SUCCESS` |
| `identity_status` | `CONFIRMED` |
| `data_gaps` | 4 条真实缺口 |
| 文件 SHA-256 | `595b4c666363ff4a076aa6bffac02f3e0f39c916851165272051f1eacc92f164` |

### 与 B 当前文件的对齐情况

| 字段 | A 首包 | B 当前文件 | 状态 |
| --- | --- | --- | --- |
| `bundle_id` / `case_bundle_id` | `SYN_COMPLETE_CASE_001` | `SYN_COMPLETE_CASE_001` | 对上 |
| `task_id` | `SYN_TASK_001` | `SYN_TASK_001` | 对上 |
| `company_id` | `HUNAN_YUNENG_SYNTHETIC_TEST_CASE` | 同左 | 对上 |
| `generation_id` | `SYN_COMPLETE_GENERATION_001` | 同左 | 对上 |
| `as_of` | `2025-12-31`（资料基准日） | `2030-01-01`（合成时点） | **不一致，B 需更新**；校验口径见第四节（语义校验，非逐字同日） |
| `risk_path_id` | `RP-301358-LC-INPUT-001` | `SYN_RISK_PATH_001` | **不一致，B 需更新** |
| 商品 | 碳酸锂（LC，GFEX） | `SYNTHETIC_COMMODITY_001` | **不一致，B 需更新** |
| 企业名 | 湖南裕能新能源电池材料股份有限公司 | 只有合成 ID，无名称 | B 无需给名称，D 以 A 为准 |

> 结论：A 的包可以先收；但 B 的当前文件仍是 2030-01-01 的合成包，不能直接与 A 的首包导入。需要 B 把 `as_of`、`risk_path_id`、商品标识至少对齐到 A 的首包，或者明确这是一次“合成联调”，不要把两边混成真实业务。

### 完整 JSON

```json
{
  "kind": "CaseAnalysisBundle",
  "schema_version": "1.0",
  "bundle_id": "SYN_COMPLETE_CASE_001",
  "task_id": "SYN_TASK_001",
  "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
  "scenario_type": "SYNTHETIC_TEST",
  "company_name": "湖南裕能新能源电池材料股份有限公司",
  "as_of": "2025-12-31",
  "generation_id": "SYN_COMPLETE_GENERATION_001",
  "input_version": 1,
  "input_hash": "sha256:dd52ebcbed3946b6731f2184071643965db993f1a3286c5b43d6f83584a7ab88",
  "producer_node": "riskcase",
  "reference_ids": [
    "SRC-301358-AR2025",
    "SRC-301358-FIN-2021-2025",
    "SRC-301358-DERIV-2023-2025"
  ],
  "outcome": "SUCCESS",
  "identity_status": "CONFIRMED",
  "risk_paths": [
    {
      "risk_path_id": "RP-301358-LC-INPUT-001",
      "commodity": "碳酸锂（合约品种 LC，GFEX）",
      "direction_code": "INPUT_COST",
      "business_link": {
        "support_type": "DIRECT_SOURCE",
        "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
        "period": "2025",
        "reference_ids": [
          "SRC-301358-AR2025",
          "SRC-301358-FIN-2021-2025"
        ],
        "unknown_conditions": [],
        "allowed_wording": "公司主营业务为磷酸铁锂正极材料研发生产，碳酸锂为核心原材料（商品依赖等级：主原料）。"
      },
      "exposure_direction": {
        "support_type": "DIRECT_SOURCE",
        "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
        "period": "2026-06",
        "reference_ids": [
          "SRC-301358-AR2025"
        ],
        "unknown_conditions": [
          "长协/现货采购模式未在现有资料披露（B3_procurement_mode=null），敞口的形成节奏（分批定价时点）未知"
        ],
        "allowed_wording": "碳酸锂为公司主原料且以外购为主，敞口方向为原料成本上升风险（direction_code=INPUT_COST）。"
      },
      "transmission": {
        "support_type": "CONDITIONAL_INFERENCE",
        "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
        "period": "2026-06",
        "reference_ids": [
          "SRC-301358-FIN-2021-2025"
        ],
        "inference_conditions": [
          "碳酸锂为市场化定价品种，现货与期货价格波动传导至采购成本",
          "2025 年公司毛利率 9.15%，成本上升向毛利的传导敏感"
        ],
        "unknown_conditions": [],
        "allowed_wording": "若碳酸锂市场价格上行，公司原材料采购成本将随之上升；2025 年毛利率 9.15%，成本缓冲空间有限，价格波动对成本的传导较为直接。"
      },
      "business_impact": {
        "support_type": "CONDITIONAL_INFERENCE",
        "company_id": "HUNAN_YUNENG_SYNTHETIC_TEST_CASE",
        "period": "2026-06",
        "reference_ids": [
          "SRC-301358-FIN-2021-2025"
        ],
        "inference_conditions": [
          "若产品售价调整滞后于原料成本上行，毛利率进一步承压",
          "2025 年经营现金流/营收为 -4.47%，利润与现金流对成本冲击的缓冲有限"
        ],
        "unknown_conditions": [],
        "allowed_wording": "若碳酸锂价格大幅上行且售价传导滞后，公司盈利空间可能收窄（2025 年毛利率 9.15%、经营现金流/营收 -4.47%）；上述为条件性影响表述，不构成对实际损益的断言。"
      }
    }
  ],
  "fact_cards": [],
  "case_records": [],
  "data_gaps": [
    {
      "description": "B1_lithium_cost_ratio：年报成本构成（直接材料占比）资料未入库，待年报 PDF 到位后转录",
      "needed_inputs": [
        "年报成本构成附注页",
        "套保专项公告"
      ],
      "next_action": "原始 PDF 到位后由 A 转录替换，缺口关闭"
    },
    {
      "description": "B3_procurement_mode：长协/现货采购模式未在现有资料中披露，置 null",
      "needed_inputs": [
        "年报成本构成附注页",
        "套保专项公告"
      ],
      "next_action": "原始 PDF 到位后由 A 转录替换，缺口关闭"
    },
    {
      "description": "C3_futures_ratio：套保公告许可期货/期权/远期组合工具（301358_2025套保公告_2025-03-15.pdf#p1），专项报告仅列「商品」一行，未披露期货名义金额占比，置 null",
      "needed_inputs": [
        "年报成本构成附注页",
        "套保专项公告"
      ],
      "next_action": "原始 PDF 到位后由 A 转录替换，缺口关闭"
    },
    {
      "description": "C1/C2 分子取自证券与衍生品投资专项报告（过渡来源），正式年报附注待入",
      "needed_inputs": [
        "年报成本构成附注页",
        "套保专项公告"
      ],
      "next_action": "原始 PDF 到位后由 A 转录替换，缺口关闭"
    }
  ]
}
```

> 这是 A 的权威首包，不是合成铜案例。`data_gaps` 是 A 明确提供的 4 条缺口，D 会保留并展示，不要为了“看起来完整”删除。
>
> ~~`schema_version = 2.0` 与基座 v1 Schema 的 `const: "1.0"` 仍存在冲突~~ **已裁定（2026-12-06 基座终裁）**：包内信封 `schema_version` 为 Bundle Schema 版本，M1 冻结值 `"1.0"`；本说明书与样例已改为 `1.0`。
>
> ~~`company_id` 正式轨建议改交易所代码~~ **已裁定（2026-12-06）**：正式轨 `company_id` = 交易所代码（如 `301358.SZ`），测试语义由独立字段 `scenario_type: SYNTHETIC_TEST` 承载，不编入主体 ID；测试轨 ID 保留至 M1 验收结束。
>
> 文件：`examples/case-a-v2-authoritative.json`

## 三、D 会用你的哪些字段

| 字段 | D 用来做什么 | 缺了会怎样 |
| --- | --- | --- |
| `company_id` | 建主体、挂关系、数据权限 | 不知道给谁建关系 |
| `company_name` | 主体档案和关系名称 | 档案没有名称 |
| `identity_status` | 确认主体身份 | 主体不确定，不能出企业专属结论 |
| `outcome` | 判断能不能继续 | 非 `SUCCESS`，D 不建关系 |
| `risk_paths` | 写风险管理目标、指定依据 | 档案没有“为什么套” |
| `direction_code` | 判断采购/销售、收汇/付汇 | 方向可能反 |
| `business_link` | 证明主体与业务的关联 | 审计链不完整 |
| `reference_ids` | 追到来源 | 证据链断 |
| `bundle_id` / `generation_id` | 与 B/C 串联、防串数据 | 不知道 B 用的是哪版 A |
| `data_gaps` | 显示缺口 | 缺口不可见 |

---

## 四、必须和 B 对上的五个字段

D 导入时会校验：

```text
A.bundle_id     = B.case_bundle_id
A.task_id       = B.task_id
A.company_id    = B.company_id
A.generation_id = B.generation_id
A.as_of ≡ B.as_of（语义校验：双方均为企业资料基准日口径 YYYY-MM-DD；
          情景/决策时点不得写入 as_of，由 risk_paths 各步 period 承载；
          年精度来源填当年 YYYY-12-31 并在 provenance 注明）
```

任何一条不一致，D 会拒绝建关系。

以当前 B 样例为例，A 应至少对上：

```text
A.bundle_id     = SYN_COMPLETE_CASE_001
A.task_id       = SYN_TASK_001
A.company_id    = HUNAN_YUNENG_SYNTHETIC_TEST_CASE
A.generation_id = SYN_COMPLETE_GENERATION_001
```

---

## 五、字段要求

### 1. `outcome`

只能是：

- `SUCCESS`
- `INSUFFICIENT_DATA`
- `SOURCE_PERMISSION_UNKNOWN`
- `IDENTITY_AMBIGUOUS`

只有 `SUCCESS` 才继续。

### 2. `identity_status`

必须是：

```text
CONFIRMED
```

不能是 `AMBIGUOUS`、`UNCONFIRMED` 或空。

### 3. `risk_paths`

至少一条，每条必须有：

- `risk_path_id`
- `commodity`
- `direction_code`：`INPUT_COST` 或 `OUTPUT_REVENUE`
- `business_link`
- `exposure_direction`
- `transmission`
- `business_impact`

### 4. `reference_ids`

至少一个可追溯来源。

### 5. `data_gaps`

- 用数组，不要用 `null`
- **`SUCCESS` 包至少一条**：无实质缺口时写说明性条目（如"本轮交付未见新增缺口"），**不得写空数组**——"没填缺口"不能被下游误读为"没有缺口"（与基座 contracts.md M1 修订第 3 条一致）

### 6. `as_of`

企业**资料基准日**口径，纯日期：

```text
2025-12-31
```

带时区也能收，但 D 会截成日期。年精度来源填当年年末（`YYYY-12-31`）并在 provenance 注明年精度；情景/决策时点不写入本字段。

---

## 六、交付方式

### 文件

```text
CaseAnalysisBundle.json
```

文件名建议带任务号：

```text
CaseAnalysisBundle_<task_id>_<generation_id>.json
```

### 随包给哈希

请同时给：

- SHA-256
- 文件字节数
- 生成时间
- 对应 `task_id` / `generation_id`

### API（可选）

如果 A 有接口，给：

```text
GET /api/tasks/{task_id}/case-bundle
```

并说明鉴权方式。

### 不要用

- 截图
- PDF
- 报告正文
- 聊天里的 JSON 片段

D 需要可校验的原始 JSON 文件。

---

## 七、D 的验收规则

D 收到 A 包后会检查：

- [ ] `kind = CaseAnalysisBundle`
- [ ] `bundle_id` 非空
- [ ] `task_id` 非空
- [ ] `company_id`、`company_name` 非空
- [ ] `generation_id` 非空
- [ ] `outcome = SUCCESS`
- [ ] `identity_status = CONFIRMED`
- [ ] `risk_paths` 至少一条
- [ ] 每条风险路径有 `direction_code`
- [ ] `reference_ids` 非空
- [ ] `data_gaps` 是数组

与 B 对上：

- [ ] `A.bundle_id = B.case_bundle_id`
- [ ] `A.task_id = B.task_id`
- [ ] `A.company_id = B.company_id`
- [ ] `A.generation_id = B.generation_id`
- [ ] `A.as_of` ≡ `B.as_of`（语义校验：双方均为企业资料基准日口径 YYYY-MM-DD；非逐字同日）

全部通过，D 才会用它建主体和关系档案。

---

## 八、不要做的事

1. **不要给 B 的数量、合约、估值**
   - 这些是 B 的输出。
2. **不要给 C 的报告**
   - 这是 C 的输出。
3. **不要替 D 做会计判断**
   - 不写分录、不写有效性结论、不写储备。
4. **不要用报告摘要代替结构化字段**
   - D 不解析正文。
5. **不要编造 `identity_status`**
   - 没确认就写 `IDENTITY_AMBIGUOUS`。
6. **不要用同一个 `bundle_id` 对应多个代次**
   - 重跑请换 `generation_id` 和 `bundle_id`。

---

## 九、如果 A 的字段和这份不完全一样

可以先给样例，D 写适配器。

但请保证：

- 主体身份能定位
- 风险路径能定位
- 方向能定位
- `bundle_id`、`task_id`、`company_id`、`generation_id` 能对上 B

不要为了“字段好看”删掉这些语义。

---

## 十、请 A 回复

```text
确认结果：可以交付 / 需要调整

1. bundle_id：
2. task_id：
3. company_id：
4. generation_id：
5. as_of：
6. outcome：
7. identity_status：
8. risk_paths 条数：
9. 交付方式：文件 / API
10. 文件 SHA-256（如已生成）：
```

---

## 十一、一句话

**A 只需要给 D 一个 `CaseAnalysisBundle`：主体、身份、风险路径、方向、证据，以及能跟 B 对上的 `bundle_id` / `task_id` / `company_id` / `generation_id`；数量、合约、估值、报告都不要给，那些不是 A 的职责。**
