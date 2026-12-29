# 上游估值模型字段修复

## 问题

Derivative 已在每个期权分腿选择定价模型：

- Hunan 2026-07-10 障碍看跌：`CONDITIONAL_PATH_MONTE_CARLO`
- Hunan 2026-08-12 领口：`BLACK76`

但 HAA 导入上游包时没有写入 `valuation.model`，该列使用数据库默认 `forward_dcf`，
导致档案把不是上游给出的模型显示为事实。这个字段与“有效性评估方法”（美元抵销法/回归/假设衍生品法）
是两类不同信息。

## 修复

- 新增 `server/valuation_models.py`：从 `contract_terms.components[*].model`（兼容
  `valuation_model` / `pricing_model` / 顶层 `model`）提取估值模型并去重，给出中文标签。
- `bundles.import_package()` 创建估值时写入上游模型；没有模型则写空串，不再依赖
  `forward_dcf` 默认值。
- `relation_dict()` 返回 `valuation.model`、`valuation.modelLabel`。
- HAA 档案的“套期工具”区域新增“估值模型（上游）”；有效性页定量测算卡也显示模型，并注明
  “由上游 Derivative 传入”，与“有效性评估方法”分开。
- 当前 4 个含 bundle_link 的湖南裕能账簿的估值模型已按原上游条款回填为
  `CONDITIONAL_PATH_MONTE_CARLO` / `BLACK76`，写审计日志；未改金额。

## 验证

- `tests/test_valuation_models.py`：模型提取去重、空模型明确显示“上游未提供”、未知代码原样保留。
- `tests/test_bundles.py`：期权导入后关系 API 的 model/modelLabel 正确；无 model 的导入为空。
- HAA 全量测试：**439 条通过，1 条跳过**。
