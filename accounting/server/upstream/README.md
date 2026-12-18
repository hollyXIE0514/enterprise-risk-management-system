# B（Derivative）v2.0 适配器

> **仅用于适配器测试：** 当前 `examples/case-a-v2-synthetic.json` + `examples/upstream-b-v2-synthetic.json` 是一组 2030 合成包，不是 A 的权威首包。真实 A 首包是 2026-06-22 的碳酸锂案例，与这份 B 的 `as_of`、`risk_path_id`、商品不一致，D 会拒绝导入。

## 用途

把 B 的 `DerivativesBundle` v2.0 转成 HAA 可导入的 `{case, derivatives, report}` 中的 `derivatives`。

## 用法

```python
import json
from server.upstream.adapter_b_v2 import to_payload

case = json.load(open("examples/case-a-v2-synthetic.json", encoding="utf-8"))
bundle = json.load(open("examples/upstream-b-v2-synthetic.json", encoding="utf-8"))
payload = to_payload(case, bundle)   # report 可选
```

然后：

```python
from server import bundles
result = bundles.import_package(conn, payload, user)
```

## 已处理的字段

| B v2.0 | HAA | 说明 |
| --- | --- | --- |
| `exposures[].quantity` | `quantity.value` | 总量 |
| `locked_quantity` / `open_quantity` / `hedge_existing` | 同名字段 | 数量勾稽 |
| `available_for_designation` | 保留 | 只作上限 |
| `designated_quantity` | 保留 | HAA 优先用它建关系 |
| `hedged_item` | 同名字段 | 枚举转小写 |
| `contract_terms` | `proposals[].contract_terms` | 顶层单合约 |
| `contract_terms.lots × multiplier` | `contract_terms.notional` | 商品工具数量 |
| `contract_terms.notional` | `contract_terms.notional_amount` | 名义金额，不作为数量 |
| `proposals[].branch_status` | 同名字段 | 保留 `QUANTIFIED` |
| `model_runs` | 同名字段 | 保留 `CHECKED` 和估值 |
| `status` | 保留 | B 侧成功状态 |

## 枚举映射

- `FUTURE` → `futures`
- `CASH_FLOW_HEDGE` → `cash_flow`
- `COMMODITY` → `commodity`
- `FORECAST_TRANSACTION` → `forecast`

## 限制

1. B 的 `commodity_id` 只是编号，不是商品名称；适配器先用它填 `commodity_role.value`，展示名称需要 A/C 补。
2. B 的 `adverse_price_direction` 不是采购/销售方向。适配器只在“采购/存货/成本上行”场景推断 `INPUT_COST`，其他情况保留 `UNKNOWN`，需要 A/B 明确方向。
3. `contract_terms.notional_amount = 4,000,000` 保留在合约条款里，但 HAA 的 `instrument.notional` 存的是工具数量 40；审计时看原始包。
4. 端到端导入仍需要 A 的 `CaseAnalysisBundle`，提供 `company_name`、`identity_status`、`outcome`、`risk_paths`。
5. C 的报告可选；不阻塞记账。

## 测试

```bash
python3 -m unittest tests.test_adapter_b_v2
```
