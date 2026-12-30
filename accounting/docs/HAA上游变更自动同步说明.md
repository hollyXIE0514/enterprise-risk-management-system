# HAA 上游变更自动同步说明

## 触发

同一 `task_id` 的新数据包到达时：

- 如果 DerivativesBundle 原始包哈希与上次存档完全一致 → 维持幂等返回 `ALREADY_IMPORTED`；
- 否则按 `exposure_id`（必要时按 `contract_id`）匹配已有关系，原地同步，不新建重复关系；
- 比较使用原始包哈希，所以既支持 `generation_id` 变化，也支持同一 generation 内容被更正的情况。

## 自动更新的字段

- 被套期项目指定数量、套期工具名义数量、套期比率；
- 被套期项目到期日、合约到期日、工具类型、对手方、信用评级；
- `contract_terms.components` 重新生成的 `priceSummary`（行权价、障碍价、权利金、方向、欧式/美式等）；
- `valuation.model`（从 components[*].model 重新读取，不再保留旧默认值）；
- 上游模型通过验证时的工具公允价值、被套期项目现值、估值基准日；
- 关系名称、风险、敞口描述、display 金额/单位标签等派生显示值；
- `hedge_relation.version` 加 1，`status` 回待复核，`doc_status=pending`，`doc_complete=0`；
- `bundle_link.generation_id` 及对应 bundle id、原始包存档同步到最新；
- 审计日志“同步上游变更”记录变更字段。

## 安全约束

- 涉及已关账月份（新/旧主估值日）时直接拒绝，不改任何字段；
- 已终止关系不自动重开；
- 合约编号变化不自动替换工具，返回缺口；
- 新包新增的 exposure 不静默新建关系，提示按新数据包单独导入；
- 估值日不变时原地纠正主估值；估值日改变时新建主估值并把旧估值降级为非主，保留历史；
- 上游模型未通过验证时不覆盖原估值金额，只更新模型名称。

## 校验

`tests/test_bundle_autosync.py` 覆盖：

1. 新 generation 更新数量、价格条款、估值模型与估值金额，关系数量不增；
2. 同 generation 内容更正不再被 ALREADY_IMPORTED 吞掉；
3. 已关账期间阻止更新且原值不变；
4. 同 bundle_id 内容变化时原始包哈希和 payload 同步刷新。

另修复：`_tests()` 以 `test_date DESC, id DESC` 排序，在午夜后新测试 ID 以 `00` 开头时可能排在种子测试之后。
现改为 `test_date DESC, rowid DESC`，保证最新插入的测试为 `tests[0]`。

HAA 全量测试 448 条通过、1 条跳过。
