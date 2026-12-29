# 套期关系档案：工具类型中文化

## 问题

通过上游数据包导入的套期关系，其 `display_json.instrumentKindLabel` 保存的是
`forward` / `option` / `swap` / `futures` 等英文代码，导致套期关系详情档案页签的
“工具类型”显示为 `option`；详情标题下方“套期工具”也跟随显示英文。

## 修复

- `server/service.py`：`relation_dict()` 的 `instrument.kind` 在返回前统一转成中文：
  - `forward` → 远期
  - `option` → 期权
  - `swap` → 互换
  - `futures` → 期货
  - `non_derivative` → 非衍生工具
  - 已有中文标签（如“买入期权”）原样保留。
- `server/bundles.py`：上游导入时 `instrumentKindLabel` 直接保存中文枚举标签。
- 历史关系不需要迁移，通过 API 读出来已经显示中文。

## 验证

- 新增 `BundleTests.test_imported_instrument_kind_is_chinese`：同时覆盖新导入和
  模拟旧数据中英文 `instrumentKindLabel` 的兼容。
- HAA 全量测试：**442 条通过，1 条跳过**。
