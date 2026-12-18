# AccountingHandoff 给 C 的确认书

**致：** C（DerivReport Agent）  
**发件：** D（HedgeAccounting Agent）  
**日期：** 2026-12-04  
**主题：** 确认 C 向下游 D 交付 `accounting-handoff.json` 的方式与字段

---

## 一、背景

四个 Agent 组装成一个大 Agent，只有一个前端。数据流为：

```text
A 敞口分析 → B 产品与合约 → C 研究报告 → D 套期会计
```

D 是 C 的下游。D 做账需要 A 和 B 的结构化数据，不能只消费 C 的报告正文。

因此请 C 作为交接网关，向 D 输出一个 `accounting-handoff.json`，其中包含：

- A 的 `CaseAnalysisBundle`
- B 的 `DerivativesBundle`
- C 的 `DerivReportResult`
- 交接元数据

---

## 二、请 C 确认的五项

### 确认 1：C 是否输出 handoff 包

请确认 C 能否在报告生成后输出：

```text
accounting-handoff.json
```

建议结构：

```json
{
  "handoff_version": "1.0",
  "handoff_status": "READY",
  "task_id": "TASK-001",
  "company_id": "CABLE-001",
  "generation_id": "GEN-001",
  "as_of": "2030-01-01",
  "case": { ...A 的 CaseAnalysisBundle... },
  "derivatives": { ...B 的 DerivativesBundle... },
  "report": { ...C 的 DerivReportResult... },
  "handoff_hash": "sha256..."
}
```

- [ ] 可以输出
- [ ] 不能输出，只能给报告

### 确认 2：A/B 是否原样透传

D 需要的是 A/B 原始结构化数据，不是报告里的摘要或二次加工。

请确认 handoff 中的 `case` 和 `derivatives`：

- [ ] 原样透传 A/B 的 `bundle_id`、`generation_id`、`task_id`
- [ ] 保留 A 的 `company_id`、`identity_status`、`outcome`、`risk_paths`
- [ ] 保留 B 的 `exposures`、`proposals`、`contract_terms`、`model_runs`
- [ ] 不四舍五入、不改写数量、不合并 proposal
- [ ] 只做字段裁剪，不做语义改写

如果只能给摘要，请说明哪些字段会被裁剪。

### 确认 3：交接状态怎么表达

请确认当 A/B 不完整时，C 不会生成“看起来完整”的 handoff。

建议状态：

| 状态 | 含义 | D 的处理 |
| --- | --- | --- |
| `READY` | A/B/C 齐备，可交 D | 导入建关系 |
| `PARTIAL` | 只有报告，缺 A/B | 拒绝记账，仅存证据 |
| `BLOCKED` | A/B 有缺口 | 记录缺口，不建关系 |

请确认：

- [ ] 缺 A/B 时返回 `PARTIAL` 或 `BLOCKED`
- [ ] 在 `data_gaps` 中写明缺什么
- [ ] 不用报告正文补造 A/B 字段

### 确认 4：传输方式

请确认 C 与 D 的交付方式：

- [ ] 文件：C 输出 `accounting-handoff.json`，D 读取
- [ ] API：C 提供下载接口，D 拉取
- [ ] 由大 Agent 编排器转交

如果是文件，请同时提供：

- 文件路径
- SHA-256
- 生成时间
- 对应的 `task_id` / `generation_id`

如果是 API，请提供：

- 接口地址
- 鉴权方式
- 幂等键
- 失败重试约定

### 确认 5：多合约、多报告怎么处理

请确认：

- [ ] 一个 `derivatives` 包内保留 `proposals` 数组，不拆成多个 handoff
- [ ] 一个 `task_id` 对应一个 `handoff`
- [ ] 同一任务重跑时用新的 `generation_id`，不覆盖旧包
- [ ] C 的报告版本变化时，`report_bundle_id` 更新，但 A/B 的原始 `bundle_id` 不变

---

## 三、D 对 handoff 的最低字段要求

### A 包必须包含

| 字段 | 用途 |
| --- | --- |
| `bundle_id` | 链路 |
| `task_id` | 任务 |
| `company_id` / `company_name` | 主体 |
| `generation_id` | 代次 |
| `identity_status = CONFIRMED` | 身份 |
| `outcome = SUCCESS` | 结论 |
| `risk_paths` | 风险路径 |
| `reference_ids` | 证据 |

### B 包必须包含

| 字段 | 用途 |
| --- | --- |
| `bundle_id` / `case_bundle_id` | 链路 |
| `generation_id` | 代次 |
| `exposures[].designated_quantity` | 套保数量 |
| `exposures[].locked_quantity` / `open_quantity` / `hedge_existing` | 数量勾稽 |
| `exposures[].hedged_item` | 被套期项目 |
| `proposals[].branch_status = QUANTIFIED` | 只接量化分支 |
| `contract_terms` | 合约 |
| `model_runs[].validation_status = CHECKED` | 估值有效 |
| `results.instrument_fv` / `results.hedged_pv` | 估值 |

### C 报告必须包含

| 字段 | 用途 |
| --- | --- |
| `bundle_id` | 报告编号 |
| `case_bundle_id` | 指向 A |
| `derivatives_bundle_id` | 指向 B |
| `report_status` | 报告状态 |
| `chapters` | 报告正文 |
| `claim_mappings` | 证据映射 |

C 的报告 D 只存为证据，不解析正文做账。

---

## 四、B 的口径已经确认

B 已书面确认：

- 套保数量用 `designated_quantity = 40 吨`
- `notional = 4,000,000 CNY` 是金额，不是数量
- 单合约 `contract_terms` 在包顶层

C 不需要再改 B 的包，只需原样透传。

---

## 五、D 收到 handoff 后怎么处理

1. 校验 `handoff_version`
2. 校验 A/B/C 的 `bundle_id`、`generation_id`、`task_id`、`company_id`
3. 校验 A 的 `SUCCESS` / `CONFIRMED`
4. 校验 B 的数量、合约、分支、估值
5. 保存原始包到 `upstream_bundle`
6. 建待复核关系
7. 返回 `relationId`、`status`、`gaps`
8. 人工审批、测试、凭证、关账

D 返回示例：

```json
{
  "taskId": "TASK-001",
  "relationIds": ["H-CABLE-001-EXP-CABLE-001"],
  "status": "PENDING_REVIEW",
  "gaps": [],
  "nextActions": ["approve", "test", "generate_entries"]
}
```

---

## 六、边界

- C 只负责报告和交接，不负责会计审批
- D 不重新做 A/B 的分析
- D 不解析 C 的报告正文来补数量或估值
- 报告不能替代 A/B 的结构化字段
- 人工审批仍在 D 完成

---

## 七、请 C 回复

```text
确认结果：确认 / 部分确认 / 不确认

1. 是否输出 accounting-handoff.json：
   [ ] 可以
   [ ] 不可以，只能给报告

2. A/B 是否原样透传：
   [ ] 是
   [ ] 否，会裁剪：____

3. 缺失时状态：
   [ ] PARTIAL / BLOCKED
   [ ] 其他：____

4. 传输方式：
   [ ] 文件
   [ ] API
   [ ] 编排器转交

5. 多合约：
   [ ] 保留 proposals 数组
   [ ] 其他：____

补充说明：
```

---

## 八、下一步

1. C 确认上述五项；
2. C 回传一个 `accounting-handoff.json` 样例；
3. D 跑通一条最小链路：

```text
C handoff → D 适配器 → 待复核关系 → 测试 → 凭证
```

4. 再接入唯一前端的编排器。

---

## 九、一句话

**C 不用重做 A/B，只要把 A+B+C 原样打成一个 `accounting-handoff.json`；缺 A/B 就标 `PARTIAL`，不要用报告正文补字段。D 收到后建关系，人工审批仍在 D。**
