# HAA 上游原始包血缘存档修复

## 现象

套期关系 → 血缘与审计 →“上游原始包”一直显示“暂无上游原始包；这条关系是手工创建，或尚未导入
上游数据包”，但关系其实是通过工作台上游数据包导入的，`bundle_link` 中已有 case / derivatives /
report 的 bundle_id。

## 根因

- `server/bundles.py` 的 `import_package()` 只写关系、估值、`bundle_link` 和导入批次，
  没有调用 `upstream_store.record()`；
- 只有 `scripts/load_dataset.py` 在导入前主动存档，工作台通过 `simulation/ledger.py`
  直接调用 `import_package()` 的路径没有存档；
- “血缘与审计”页只读 `upstream_bundle`，因此永远为空；
- 空状态文案把这种情况误称为“手工创建”。

## 修复

- `import_package()` 成功提交前，把 case / derivatives / report 三份原始包写入
  `upstream_bundle`（`upstream_store.record` 幂等，同 bundle_id 不重复）；
- 重复导入时也补齐缺失的原始包存档，不重建关系；
- 血缘页空状态区分“有 bundle_link 但未存档”和“确实手工创建”，避免误导；
- 现有 4 个带 bundle_link 的任务/备份账簿已从本地原 `accounting-input.json`
  按 bundle_id 匹配补录 3 份原始包，并写入一条审计日志，未修改任何会计金额。

## 验证

- 新增 `BundleTests.test_import_archives_upstream_bundles_for_lineage`：导入后
  `upstream_bundle` 为 case / derivatives / report 三条，血缘接口返回 3 条，重复导入计数不变。
- 当前三条湖南裕能账簿和一份期间区间备份均已显示 3 条原始包；默认 demo 无 bundle_link 不受影响。
- HAA 全量测试：**440 条通过，1 条跳过**。
