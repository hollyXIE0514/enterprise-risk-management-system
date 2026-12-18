# Derivative 停估与退回验收卡（无企业数据）

> 2026-11-15。供 D 编写 M3 正反矩阵的**字段状态样例**，不是 `CaseAnalysisBundle` 或 `DerivativesBundle` JSON，也不是企业或市场测试数据。正式包样例须由 A/D 提供获准且与冻结契约一致的输入后生成。

| 验收情形 | C 应给的状态与行为 | 需要的定位／补数 | 当前可验证范围 |
| --- | --- | --- | --- |
| RiskCase `outcome != SUCCESS` | 不进入 Derivative 敞口或估值流程 | 上游 `bundle_id`、`gap_code`、`gap_detail` | D 的 v1 检查已有；v2 交接待冻结 |
| 原始业务数量或已锁价数量为 `UNKNOWN` | 对该资料组给 `INPUT_GAP`；不补零，不生成已核定净敞口 | `exposure_input_id`、`risk_path_id`、字段路径与期间 | `exposure_quantity.py` 的无身份纯数量门槛可验证；正式组装待输入 |
| 原始量中部分已锁价 | 先分出未定价业务量，再查库存、可转嫁、自然抵销、已有保护、基差与期限；不得按原始总量套保 | 每条业务腿、定盘及锁价记录、覆盖关系 | 纯数量拆分可验证；净敞口未实现 |
| 期限、价格公式或合同执行状态缺失 | 受影响敞口为 `INPUT_GAP`，产品分支仅定性或 `VALUATION_SUSPENDED` | 原始合同字段和有效期 | v2 契约已列字段；正式核定待输入 |
| 来源或 `internal_calculation` 权限为 `UNKNOWN`／`DENIED` | 不把该字段用于企业适用计算；说明权限缺口 | `source_ref`、`permission_ref`、用途和版本 | 静态门槛部分具备；逐包验证待输入 |
| RiskCase 初步不利方向与已核实合同证据冲突 | `DIRECTION_CONFLICT`、给差异及所需补证，不静默改写方向或发布量化结论 | `risk_path_id`、相反合同证据和需核实字段 | v2 状态已定义；D 的 v1 仅拒包，冲突包语义待对齐 |
| 产品条款、行情或适用模型缺失／路线仍 `PLANNED` | 对该产品分支 `VALUATION_SUSPENDED`；不产生 `CHECKED ModelRun` 或企业价格 | `term_id`、`market_snapshot_id`、缺失路径、路线版本 | 静态目录与 `gates.py` 失败关闭可验证 |
| 行情晚于估值时点或模型与输入哈希不一致 | 拒绝该 `ModelRun`；不得标 `QUANTIFIED` | 使用的快照、报价观察／发布时间及输入哈希 | D 的 v1 规则有对应测试；v2 映射待冻结 |

验收通过标准：每个失败或冲突都能定位上游资料组及字段，未受影响分支可单独保留状态；不得把纯工具的数学值、基座演示样例或宏观情景改写为企业事实。完整的 v2 正反 JSON、真实企业数值、历史回测和合约草案不在此卡中，原因与责任见同目录 `DELIVERY.md`。
