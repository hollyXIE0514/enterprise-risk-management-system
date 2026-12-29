# HAA 预警清单与关系状态一致性

## 问题

关系详情的 `status` 由当前有效性结果动态得出（`active` + 结论“需再平衡” → `warning`）；
工作台“预警清单”原先读取静态 `alert` 表。该表仅在默认 demo 初始化时写入种子预警，上游导入
和 `run_test` 不会自动新增，于是出现“关系状态预警但预警清单为空”。

## 修复

- `service.diagnosis_alerts(relations)` 统一从每条未终止关系的当前 `diagnosis.causes` 生成清单：
  - high → red，medium → amber，low → blue；
  - title = 诊断名称，desc = 诊断明细，action = 建议动作；
  - meta 标注“实时诊断 · 估值日 YYYY-MM-DD”。
- `bootstrap()["alerts"]` 改用实时诊断，不再读静态 `alert` 表。
- 若关系为 `warning` 但诊断没有条目，补一条红色“有效性结论：需再平衡”作为保底。
- `metrics.business_counts()["alerts"]` 改为同一实时诊断清单长度。
- 旧 `alert` 表及 seed 不再影响工作台（历史数据保留，不删表）。
- `server/evaluation.py` E14 的顺序预期按新的实时诊断排序改为第 4 条（索引 3）。

## 当前 Hunan 结果

- 2026-08-12 关系状态 warning：预警清单显示红色“套期比率失衡”，
  以及“抵销比率偏低”“工具临近到期”；
- 2026-07-10 active 关系：也显示三条诊断类预警；
- 两个关系不再出现“状态预警但清单为空”。

## 验证

- `tests/test_alert_consistency.py`：清空 `alert` 表后 `bootstrap` 仍根据诊断给出预警；
  终止关系不贡献过期预警。
- 运行时指标 alert 计数统一；HAA 全量测试 **440 条通过，1 条跳过**。
