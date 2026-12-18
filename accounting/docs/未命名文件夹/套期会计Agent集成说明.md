# 套期会计 Agent（D）集成说明

**文档目的：** 给负责把四个 Agent 组装成一个大 Agent 的同学及其 AI 使用。  
**版本：** V1.0　**日期：** 2026-12-05  
**适用角色：** RiskCase（A）、Derivative（B）、DerivReport（C）、HedgeAccounting（D）、Orchestrator（O）

---

## 0. 先读这 6 句

1. **D 是最下游的套期会计 Agent**，不是风险分析 Agent，也不是报告 Agent。
2. D 做账必须拿到 **A 的 `CaseAnalysisBundle` + B 的 `DerivativesBundle`**。
3. C 的 `DerivReportResult` 是**可选证据**，不能替代 A/B 的结构化数据。
4. 大 Agent 只有一个前端；前端只调 **Orchestrator**，不直接调 D。
5. D 不自动审批、不自动测试、不自动生成凭证；这些必须有人工 actor。
6. 本文的 A/B/C/D 按角色名，不按其他文档的字母表；其他文档里的 D 可能是“基座”，不是本文的 D。

---

## 1. D 在大 Agent 里的位置

```text
唯一前端
   │
   ▼
Orchestrator（基座/编排器）
   │
   ├── A RiskCase        → CaseAnalysisBundle
   ├── B Derivative      → DerivativesBundle
   ├── C DerivReport     → DerivReportResult（可选）
   │
   ▼
D HedgeAccounting
   │
   ├── 套期关系
   ├── 有效性测试
   ├── 计量与凭证
   ├── 储备台账
   ├── 披露
   └── 审计证据
```

### D 的边界

| D 做 | D 不做 |
| --- | --- |
| 建套期关系 | 重做敞口分析 |
| 校验数量、合约、估值 | 重新选产品 |
| 有效性测试 | 写研究报告 |
| 生成凭证 | 替代人工审批 |
| 储备结转 | 直接改 A/B/C 的结论 |
| 披露、审计 | 解析 C 的报告正文来补数 |

---

## 2. 角色与交付物

| 角色 | 交付物 | 给谁 | 是否必须 |
| --- | --- | --- | --- |
| A RiskCase | `CaseAnalysisBundle` | D | 必须 |
| B Derivative | `DerivativesBundle` | D | 必须 |
| C DerivReport | `DerivReportResult` | D | 可选 |
| D HedgeAccounting | `HedgeAccountingBundle` / 关系与凭证 | 前端、总账、审计 | — |
| Orchestrator | 任务状态、统一入口 | 前端 | — |

### D 消费的最小组合

```json
{
  "case": { ...A... },
  "derivatives": { ...B... },
  "report": { ...C，可选... }
}
```

D 不要求 A/B/C 分别直连；Orchestrator 可以分别取，也可以合成一个 payload。

---

## 3. 调用顺序

```text
1. 前端创建任务
2. Orchestrator 调 A → CaseAnalysisBundle
3. 校验 A：SUCCESS / CONFIRMED
4. Orchestrator 调 B（带 A 的 bundle_id）→ DerivativesBundle
5. 校验 B：链路、数量、合约、分支、估值
6. Orchestrator 调 C（可选）→ DerivReportResult
7. Orchestrator 调 D：POST import
8. D 返回 relationIds + status + gaps
9. 人工审批 → 测试 → 生成凭证 → 复核
10. 关账 / 披露 / 审计
```

C 不是 D 的阻塞项；C 失败时，D 仍可用 A+B 做账。

---

## 4. D 的输入契约

### 4.1 顶层

```json
{
  "taskId": "TASK-001",
  "case": { ... },
  "derivatives": { ... },
  "report": { ... } | null
}
```

### 4.2 A 必须提供

| 字段 | 要求 |
| --- | --- |
| `bundle_id` | 非空，且等于 B 的 `case_bundle_id` |
| `task_id` | 与 B 相同 |
| `company_id` | 与 B 相同 |
| `company_name` | 非空 |
| `generation_id` | 与 B 相同 |
| `as_of` | 与 B 同一天 |
| `outcome` | `SUCCESS` |
| `identity_status` | `CONFIRMED` |
| `risk_paths` | 至少一条 |
| `reference_ids` | 至少一个来源 |
| `data_gaps` | 数组，空为 `[]` |

A 的完整说明见：

```text
docs/CaseAnalysisBundle给A的说明书.md
```

### 4.3 B 必须提供

| 字段 | 要求 |
| --- | --- |
| `bundle_id` | 非空 |
| `case_bundle_id` | 等于 A 的 `bundle_id` |
| `task_id` / `company_id` / `generation_id` | 与 A 相同 |
| `exposures[].quantity` | 总量 |
| `locked_quantity` / `open_quantity` | 锁价 / 未锁价 |
| `hedge_existing` | 已有对冲 |
| `unreconciled_quantity` | 必须为 0 |
| `available_for_designation` | 可指定上限 |
| `designated_quantity` | **实际指定量，D 用它建关系** |
| `hedged_item` | 类型、科目、到期、套期类型、风险 |
| `proposals[].branch_status` | `QUANTIFIED` |
| `contract_terms` | 合约号、名义、币种、起止、价格、对手方、评级 |
| `model_runs[].validation_status` | `CHECKED` |
| `results.instrument_fv` | 工具估值 |
| `results.hedged_pv` | 项目估值 |

B 的 2.0 包由 D 的适配器转换，详见第 7 节。

### 4.4 C 可选

C 的报告用于：

- 证据
- 审计
- 页面展示

D 不会用 C 的 `report.data` 作为数量或估值来源。

---

## 5. D 的输出契约

### 5.1 导入响应

```json
{
  "taskId": "TASK-001",
  "relationIds": ["H-CABLE-001-EXP-CABLE-001"],
  "status": "PENDING_REVIEW",
  "gaps": [],
  "nextActions": ["approve", "test", "generate_entries"]
}
```

> 当前 `POST /api/bundles/import` 返回的是 `relations[]` 数组；Orchestrator 需要在包装层把它映射成 `relationIds`，不要要求 D 直接返回未实现的字段。

### 5.2 关系查询响应

```json
{
  "relationId": "H-...",
  "hedgeType": "cash_flow",
  "status": "pending",
  "ratio": 1.0,
  "hedgedItem": { ... },
  "instrument": { ... },
  "effectiveness": null,
  "entries": [],
  "documents": [],
  "gaps": []
}
```

### 5.3 最终会计包

D 可导出：

```json
{
  "kind": "HedgeAccountingBundle",
  "case_bundle_id": "...",
  "derivatives_bundle_id": "...",
  "report_bundle_id": "...",
  "relations": [
    {
      "relationId": "...",
      "effectiveness": { ... },
      "measurement": { ... },
      "journals": [ ... ],
      "document": { ... }
    }
  ],
  "status": "READY_FOR_REVIEW"
}
```

---

## 6. Orchestrator 怎么调 D

### 6.1 推荐接口

```text
POST /api/v1/hedge-accounting/import
GET  /api/v1/hedge-accounting/tasks/{taskId}
GET  /api/v1/hedge-accounting/relations/{relationId}
POST /api/v1/hedge-accounting/relations/{relationId}/actions
```

### 6.2 当前实现

D 目前已有：

```text
POST /api/bundles/import
GET  /api/bootstrap
GET  /api/relations
POST /api/relations/{id}/approve
POST /api/relations/{id}/test
POST /api/relations/{id}/entries
POST /api/relations/{id}/entries/review
GET  /api/closing
POST /api/closing/close
```

Orchestrator 可以先直连 `POST /api/bundles/import`，后续再加 `/api/v1` 包装层。

当前响应的映射：

```text
D 返回 relations[].relationId
        ↓
Orchestrator 映射为 relationIds[]
```

### 6.3 请求头

```http
Authorization: Bearer <user-token>
Content-Type: application/json
Idempotency-Key: <taskId>:<generationId>
X-Actor-Id: <真实操作人>
```

**注意：** D 的审计要记录真实操作人，不能所有请求都记成服务账号。

### 6.4 幂等

- 同一个 `taskId + generationId + bundle_id` 只导入一次。
- 重复导入返回已有关系，不重复建。
- 不要用哈希做幂等键。

---

## 7. B 2.0 适配规则

B 的包可能长这样：

```json
{
  "schema_version": "2.0",
  "designated_quantity": 40,
  "contract_terms": {
    "lots": 40,
    "multiplier": 1,
    "notional": 4000000
  }
}
```

D 的适配器规则：

| B 字段 | D 处理 |
| --- | --- |
| `designated_quantity` | 作为套保数量，本例 40 |
| `available_for_designation` | 只作上限，本例 60 |
| `lots × multiplier` | 作为工具数量，本例 40 |
| `contract_terms.notional` | 作为名义金额，本例 4,000,000 |
| `contract_terms` | 挂到对应 proposal |
| `FUTURE` | → `futures` |
| `CASH_FLOW_HEDGE` | → `cash_flow` |
| `COMMODITY` | → `commodity` |
| `FORECAST_TRANSACTION` | → `forecast` |
| `as_of` 时间戳 | 截成日期 |

**关键：**
- 不要用 `4,000,000` 当数量。
- 不要用 `60` 当实际指定量。
- 实际指定量用 `40`。

---

## 8. 前端怎么展示

唯一前端不直接调 D，建议 Orchestrator 返回统一结构：

```json
{
  "taskId": "TASK-001",
  "stages": [
    {"key": "A", "label": "敞口分析", "status": "DONE"},
    {"key": "B", "label": "产品与合约", "status": "DONE"},
    {"key": "C", "label": "研究报告", "status": "OPTIONAL_SKIPPED"},
    {"key": "D", "label": "套期会计", "status": "PENDING_REVIEW"}
  ],
  "result": {
    "relationIds": ["H-..."],
    "status": "PENDING_REVIEW",
    "gaps": []
  }
}
```

前端只需要：

- 显示四步状态
- 显示 D 的关系、测试、凭证
- 提供“审批 / 测试 / 生成凭证 / 复核”按钮
- 按钮动作转给 Orchestrator，再转 D

---

## 9. 人工环节

D 不允许全自动记账。

| 动作 | 角色 | 说明 |
| --- | --- | --- |
| 审批关系 | 复核 | 确认指定、文档、资格 |
| 运行测试 | 会计 | 需要估值 |
| 生成凭证 | 会计 | 需要测试 |
| 复核凭证 | 复核 | 凭证过账前 |
| 上传签字文档 | 会计 | 合同、备忘录 |
| 关账 | 复核 | 总账、披露完成后 |

Orchestrator 只能传“谁来操作”，不能替人审批。

---

## 10. 错误处理

| 情况 | D 的行为 | Orchestrator 应做什么 |
| --- | --- | --- |
| A 非 SUCCESS | 拒绝 | 显示 A 的缺口，不调 B/D |
| 身份未确认 | 拒绝 | 让 A 补身份 |
| A/B 包号不一致 | 拒绝 | 停止，修链路 |
| 数量勾稽不平 | 拒绝 | 让 B 补数量 |
| 没有 QUANTIFIED 分支 | 记缺口 | 让 B 补量化 |
| 缺合约条款 | 记缺口/拒绝 | 让 B 补条款 |
| 缺估值 | 建关系但估值 0 | 让 B 补模型或人工导入估值 |
| 重复导入 | 返回已有关系 | 不要重复建 |
| 数据库不可用 | 5xx | 重试，不要重复提交 |

---

## 11. D 当前状态

| 项 | 状态 |
| --- | --- |
| A/B 分别交付 | 当前方案 |
| B 2.0 适配器 | 已实现，286 条测试通过 |
| A 真实包 | 已收到 2026-12-06 首包：湖南裕能、碳酸锂、as_of 2026-06-22 |
| B 当前包 | as_of 2030-01-01、合成商品，和 A 首包不一致，需 B 对齐后才能端到端导入 |
| C 报告 | 可选，不阻塞 |
| PostgreSQL | 已支持 |
| Docker Compose | 已实测 |
| 链路校验 | 已加 task_id / company_id / as_of 一致性检查 |
| 统一前端 | 由 Orchestrator 接 |

当前 B 适配器代码：

```text
server/upstream/adapter_b_v2.py
```

测试：

```text
tests/test_adapter_b_v2.py
```

---

## 12. 接入检查清单

给组装大 Agent 的 AI：

- [ ] 我知道 D 是 HedgeAccounting，不是基座，也不是 DerivReport
- [ ] 我拿到 A 的 `CaseAnalysisBundle`
- [ ] 我拿到 B 的 `DerivativesBundle`
- [ ] A/B 的 `task_id`、`company_id`、`generation_id`、`as_of` 一致
- [ ] `A.bundle_id = B.case_bundle_id`
- [ ] B 的 `designated_quantity` 有值
- [ ] B 的 `branch_status = QUANTIFIED`
- [ ] B 的 `model_runs` 是 `CHECKED`
- [ ] 我没有把 C 的报告当作数量/估值来源
- [ ] 我知道 D 需要人工审批
- [ ] 我知道前端只调 Orchestrator
- [ ] 我知道重复导入要幂等
- [ ] 我知道所有金额和数量不能被四舍五入改写

---

## 13. 一句话

**D 是大 Agent 的最后一步会计节点：Orchestrator 把 A 的主体与风险路径、B 的数量与合约估值交给 D，D 建关系、做测试、出凭证、做披露；C 的报告可有可无，前端只调 Orchestrator，D 不替任何人做审批。**
