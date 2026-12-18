# DerivativesBundle 数据确认书

**致：** B（Derivative Agent）  
**发件：** D（HedgeAccounting Agent）  
**日期：** 2026-12-04  
**主题：** 确认 `DerivativesBundle` 的数量口径、合约位置与字段语义

---

## 一、审核对象

| 项 | 内容 |
| --- | --- |
| 文件 | `DerivativesBundle.json` |
| Schema | `2.0` |
| `bundle_id` | `HEDGE_ACCOUNTING_dc9f3d85a2cb91f388a92d912430da4652b36a2ad9a26e88f480266cad88a698` |
| `task_id` | `SYN_TASK_001` |
| `case_bundle_id` | `SYN_COMPLETE_CASE_001` |
| `generation_id` | `SYN_COMPLETE_GENERATION_001` |
| `company_id` | `HUNAN_YUNENG_SYNTHETIC_TEST_CASE` |
| `status` | `SUCCESS` |
| `delivery_scope` | `HEDGE_ACCOUNTING_INTEGRATION` |

---

## 二、审核结论

**核心数据齐全，可以作为 D 的 B 端输入。**

已具备：

- 敞口数量、锁价、未锁价、已有对冲、未解释差额
- 可指定数量、实际指定数量
- 被套期项目类型、科目、到期、套期类型、风险
- 合约号、名义金额、币种、起止、价格、方向、对手方、评级
- 产品建议及 `branch_status = QUANTIFIED`
- 模型估值 `instrument_fv`、`hedged_pv`
- 估值状态 `validation_status = CHECKED`
- `data_gaps = []`

需要确认的是**数量口径**和**字段位置**，不是数据缺失。

---

## 三、请确认的三项核心口径

### 确认 1：套保数量以哪个字段为准

当前数据：

```json
"quantity": 90,
"locked_quantity": 20,
"open_quantity": 70,
"hedge_existing": 10,
"available_for_designation": 60,
"designated_quantity": 40,
"quantity_unit": "tonne"
```

请确认：

- [ ] `available_for_designation = 60` 是“可指定上限”
- [ ] `designated_quantity = 40` 是“本次实际指定数量”
- [ ] D 建套期关系时使用 **40 吨**，不使用 60 吨

如果实际指定数量不是 40，请直接改为正确值，并说明依据。

### 确认 2：`notional` 是金额，不是数量

当前数据：

```json
"lots": 40,
"price": 100000,
"notional": 4000000,
"multiplier": 1,
"currency": "CNY"
```

请确认：

- [ ] `notional = 4,000,000` 是人民币名义金额
- [ ] `lots = 40` 是期货合约数量/手数，对应 40 吨
- [ ] D 的套保数量使用 **40**，不使用 `4,000,000`

如果 `lots` 与实际吨数不是 1:1，请补充换算关系。

### 确认 3：`contract_terms` 在顶层还是每个 proposal 下

当前数据：

```json
{
  "contract_terms": { ... },
  "proposals": [
    { "proposal_id": "...", "contract_id": "SYN_EXECUTED_FUTURE_001" }
  ]
}
```

请确认：

- [ ] 本次只有一个合约，`contract_terms` 放在顶层可以接受
- [ ] 如果以后一个敞口对应多个合约，会把 `contract_terms` 放到每个 `proposal` 下，或增加 `proposal_id → contract_terms` 的对应关系

---

## 四、建议统一、但不影响本次接入的字段

以下不阻塞联调，D 可以先做适配；如果 B 愿意统一，后续会更省事。

| 字段 | 当前值 | 建议 |
| --- | --- | --- |
| `instrument_kind` | `FUTURE` | `futures` |
| `hedge_type` | `CASH_FLOW_HEDGE` | `cash_flow` |
| `risk` | `COMMODITY` | `commodity` |
| `kind`（被套期项目） | `FORECAST_TRANSACTION` | `forecast` |
| `as_of` | `2030-01-01T09:00:00+08:00` | 增加纯日期字段 `2030-01-01` |
| `quantity_unit` | `tonne` | 同时给 `吨`，或固定换算 |
| `status` | `SUCCESS` | 可保留；D 会映射为 B 侧成功状态 |

---

## 五、不需要 B 修改的内容

以下不是 B 的职责，D 不会要求 B 补：

- `company_name`：由 A 的 `CaseAnalysisBundle` 提供
- `identity_status`：由 A 提供
- `outcome`：A 的结论；B 的 `status` 已够用
- `report`：由 C 提供
- A 的风险路径：由 A 提供

D 会通过 `case_bundle_id` 关联 A，通过 `derivatives_bundle_id` 关联 B。

---

## 六、B 确认后 D 的适配方式

B 确认后，D 按以下方式处理：

| B 字段 | D 处理 |
| --- | --- |
| `status = SUCCESS` | 作为 B 侧成功状态 |
| `quantity / locked / open / hedge_existing` | 校验 `locked + open = quantity` |
| `available_for_designation` | 校验，不作为建关系数量 |
| `designated_quantity` | 作为套保数量 |
| `lots` | 商品类工具数量；与 `designated_quantity` 交叉校验 |
| `notional` | 作为名义金额，不作为数量 |
| `contract_terms` | 映射到 proposal 的合约条款 |
| `model_runs.results.instrument_fv/hedged_pv` | 作为主估值 |
| `validation_status = CHECKED` | 允许进入测试 |
| `data_gaps` | 非空时记录缺口 |

D 不会改写 B 的数字，只做字段映射和口径校验。

---

## 七、请 B 回复

请直接在本文件下方或消息中回复：

```text
确认结果：确认 / 部分确认 / 不确认

1. 套保数量：
   [ ] 40 吨
   [ ] 其他：____

2. notional 语义：
   [ ] 金额，不是数量
   [ ] 其他：____

3. contract_terms 位置：
   [ ] 单合约放顶层可以
   [ ] 后续改为每个 proposal 下

补充说明：
```

---

## 八、下一步

1. B 确认上述三项；
2. B 回传修订后的 `DerivativesBundle.json`（如字段有改动）；
3. D 用该文件跑一条最小链路：

```text
B 包 → D 适配器 → 待复核关系 → 测试 → 凭证
```

4. 跑通后，再接入 A 包和 C 报告。

---

## 九、一句话

**B 的数据不用大改；请确认“套保数量是 40 吨、notional 是金额、contract_terms 单合约放顶层可以”，D 就可以开始适配。**
