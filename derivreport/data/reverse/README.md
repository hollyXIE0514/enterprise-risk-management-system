# 逆向测试包（10 类）

每类一个 JSON，从 TASK-0001 基线注入一处缺陷；缺陷由 N0/N5 的 V 规则拦截。

| 文件 | 缺陷 | 对应规则 |
|---|---|---|
| `RV-01_fake_fact_value.json` | 伪造数值：derivative 名义量 12000 ≠ case 套保量 10000 | V21 |
| `RV-02_case_transferability_mismatch.json` | 错配案例：删除 transferability 条目破坏 1:1 | QTY（transferability==cases） |
| `RV-03_out_of_range_vol.json` | 超范围波动率：隐含波动率 500% | V17/V26（波动率合理区间 + 分桶） |
| `RV-04_missing_required.json` | 缺失必填字段：删除 external_purchase_quantity | V01-V12（N0 结构校验） |
| `RV-05_full_hedge_no_lock.json` | 锁价冲突：名义量 30000 吨超过外部采购量 20800 吨 | V32 |
| `RV-06_direction_conflict.json` | 方向冲突：COST_UP 配 PAY_ON_DOWN | V37 |
| `RV-07_stale_generation.json` | 旧代次：source_case_bundle_id 指向不存在的旧包 | V38 |
| `RV-08_schema_version.json` | 版本错误：schema_version 2.0（未知版本） | 版本协商 → CONTRACT_VIOLATION |
| `RV-09_scenario_not_computable.json` | 情景不可计算：SCN-001 标 INPUT_INCOMPLETE 却仍给数值 | V34 |
| `RV-10_outcome_not_success.json` | 非成功包：case 包 validation_status=FAILED | V40 |
