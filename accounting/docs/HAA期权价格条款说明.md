# 套期关系档案：期权价格条款

## 原因

HAA 导入上游数据包时，档案的“价格条款”原只读取 `contract_terms.price`。期货/远期有顶层
`price`，但场外期权的价格是多要素结构：行权价、看涨/看跌、买卖方向、障碍价、权利金、行权
方式等，顶层 `price` 为空，导致档案的“价格条款”显示为空。

## 修复

- 新增 `server/instrument_terms.py`：当 `price` 为空时，从 `contract_terms.components` 汇总
  可读条款；有显式 `price` 时仍原样使用。
- 导入上游包时，把它写入 `display_json.rate`，同时在 `payload.instrument.terms` 保存精简的
  `components` 与 `priceSummary`（不保存 Greeks、波动率等大字段）。
- `relation_dict()` 在旧数据 `rate` 为空时回退到 `priceSummary` / 重新汇总 terms 的 components。
- 示例：`买入看跌 · 行权价 161,740 元/吨 · 向下敲入障碍价 149,740 元/吨 · 权利金 4,742.78 元/吨；权利金合计 237,139.19 元；欧式`。

## 验证

- `test_instrument_terms.py`：显式 price 优先、障碍期权关键条款、空条款。
- `test_bundles.py`：模拟期权数据包导入后价格条款非空、中文工具类型、结构化 fallback。
- HAA 全量测试：**448 条通过，1 条跳过**。
- 当前任务账簿中两条已导入的湖南裕能关系已按原上游 `accounting-input.json` 的期权条款补写了展示文本与精简要素，并写入审计日志；未修改任何金额。
